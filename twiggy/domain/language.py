"""Pull hard facts out of a food request in English or Hinglish, without a model.

Limits such as "under 300", "no peanuts" or "30 minutes" are safety- and money-relevant, so they are
parsed here and enforced in code. The model handles everything else. Search uses the same parser, which
keeps free-text queries from any MCP client consistent with Genie.
"""

import difflib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from twiggy.config import ROOT
from twiggy.domain.policy import ALLERGEN_ALIASES, ALLERGY_WORDS, parse_allergens

_ALLERGEN_WORD = (
    "(?:"
    + "|".join(w.replace("_", "[ _-]?") for w in sorted(ALLERGEN_ALIASES, key=len, reverse=True))
    + ")s?"
)
_ALLERGEN_LIST = rf"{_ALLERGEN_WORD}(?:\s*(?:,|/|&|and|or|aur|ya|nor)\s*(?:no\s+)?{_ALLERGEN_WORD})*"
_ALLERGY_TRIGGER = re.compile(
    r"\b(?P<adjective>(?:all?erg(?:ic|ik)|anaphylactic|sensitiv(?:e)?)(?:\s+reactions?)?)\b|"
    r"\b(?P<noun>all?erg(?:y|ies)|intoleran(?:t|ces?)|sensitivit(?:y|ies))\b|"
    r"(?P<hindi>एलर्जी)|\b(?P<list>allergens?)\b"
)
# What must stand between the trigger and a list that follows it: "allergic to", "allergies:", "allergy is".
_ALLERGY_LINK = re.compile(r"\s*(?:(?:to|for|of|from|is|are|hai|with)\b\s*:?|[:\-])")
_ANYTHING = rf"(?:{_ALLERGEN_LIST}|anything|nothing|something|some\s+foods?|many\s+foods?|certain\s+foods?)"
_NO_ALLERGY_SAID = re.compile(
    # "I am not allergic to peanuts", "never allergic to dairy", "not intolerant to anything"
    rf"\b(?:i(?:'m|\s+am|m)?\s+)?(?:not|never|no longer)\s+"
    rf"(?:all?erg(?:ic|ik)|intoleran(?:t)?|sensitiv(?:e)?)(?:\s+to)?\s*"
    rf"(?:any\s+)?{_ANYTHING}?|"
    # "I don't have a peanut allergy", "do not have any allergies"
    rf"\b(?:i\s+)?(?:don'?t|do not|doesn'?t|does not|didn'?t|did not|never)\s+(?:have|has|got|had)\s+"
    rf"(?:(?:any|a|an|food|known|really)\s+){{0,3}}(?:{_ALLERGEN_LIST}\s+)?all?erg\w*"
    rf"(?:\s+(?:to|for)\s+{_ANYTHING})?|"
    # "no peanut allergy", "without allergies", "isn't allergic"
    rf"\b(?:no|not|without|isn'?t|aren'?t|zero)\s+"
    rf"(?:(?:any|a|an|really|known|food|have|got)\s+){{0,3}}"
    rf"(?:{_ALLERGEN_LIST}\s+)?all?erg\w*(?:\s+(?:to|for)\s+{_ANYTHING})?|"
    # "allergy: none", "allergy to nothing", "peanut allergy: none"
    rf"\b(?:{_ALLERGEN_LIST}\s+)?all?erg\w*\s*(?:to\s+{_ALLERGEN_LIST}\s*)?:?\s*(?:to\s+)?"
    rf"(?:nothing|none|nahi+n?)\b",
    re.I,
)
_CLAIMS_ALLERGY = re.compile(
    r"\ball?ergic\b|\bintoleran(?:t|ce)\b|\bsensitivit(?:y|ies)\b|\b(?:celiac|coeliac)\b|"
    r"\bsensitive\s+to\s+(?:something|anything|some\s+foods?|many\s+foods?|certain\s+foods?)\b|"
    r"\b(?:have|has|got|an|a|severe|bad|strong)\s+(?:\w+\s+)?all?erg(?:y|ies)\b|"
    r"\ball?erg(?:y|ies)\s*(?::|to\b|is\b|are\b|hai\b)|एलर्जी"
)
_ALLERGY_TOKEN = re.compile(r"[a-z\u0900-\u097f']+|[\U0001f000-\U0001faff]|[^\s\ufe0f]")
_JOINS = frozenset(("and", "or", "aur", "ya", "nor", "plus", "&", "/", "+", "और", "या"))
_LITTLE = frozenset(
    """all any both the my also either eating some raw kinds kind types type of food foods like products
    product items item severe mild bad strong slight serious se ki ka bhi mujhe muje से की मुझे भी to""".split()  # noqa: SIM905
)
_NOT_A_FOOD = frozenset(
    """certain many few several lots stuff things avoid keep careful but because super highly extremely badly
    spicy hot oily about which what these those there here since spice spices heat light cold noise sound
    smell odour odor weather sun temperature texture""".split()  # noqa: SIM905
)
_AVOID = [
    re.compile(p, re.I)
    for p in (
        rf"\b(?:no|without|avoid(?:ing)?|skip|bina|minus|except)\s+(?:any\s+)?"
        rf"(?:(?:eating|consuming|having|taking)\s+)?({_ALLERGEN_LIST})\b",
        rf"\b(?:don'?t|dont|do not|does not|doesn'?t|did not|didn'?t|can'?t|cant|cannot|can not|"
        rf"couldn'?t|could not|won'?t|will not|would not|never)\s+"
        rf"(?:eat|have|has|had|take|consume|touch|use|do)\s+({_ALLERGEN_LIST})\b",
        rf"\b(?:stay|keep|steer)\s+away\s+from\s+({_ALLERGEN_LIST})\b",
        rf"\b({_ALLERGEN_WORD})[ -]?(?:free|less)\b",
        rf"\b({_ALLERGEN_LIST})\s+(?:ke\s+bina|nahi+n?|mat|na\s+ho)\b",
        # Statements of what the food does to the person, which are just as clear as "allergic to".
        rf"\b({_ALLERGEN_LIST})\s+(?:is|are)\s+(?:dangerous|harmful|bad|unsafe|deadly|fatal|poisonous|"
        rf"not\s+safe)\s+(?:for|to)\s+me\b",
        rf"\b({_ALLERGEN_LIST})\s+(?:makes?|gives?|causes?)\s+me\s+"
        rf"(?:sick|ill|unwell|hives|a\s+rash|a\s+reaction|an\s+allergic\s+reaction|diarrh(?:ea|oea)|"
        rf"vomit(?:ing)?|throw\s+up|stomach\s+(?:ache|upset)|breathing\s+(?:trouble|problems?)|swelling|"
        rf"itch(?:y|ing))\b",
        rf"\b(?:i\s+)?(?:react|reacts|get\s+sick|get\s+ill|become\s+ill|break\s+out)\s+"
        rf"(?:badly\s+|poorly\s+|strongly\s+)?(?:to|from|with|after\s+eating|after)\s+({_ALLERGEN_LIST})\b",
        rf"\b(?:i\s+)?(?:get|have)\s+(?:a\s+)?(?:bad\s+|allergic\s+)?reaction\s+"
        rf"(?:to|from|after\s+eating|after)\s+({_ALLERGEN_LIST})\b",
    )
]
_CELIAC = re.compile(r"\b(?:celiac|coeliac)(?:\s+disease)?\b", re.I)

# "without paneer": a dislike, not an allergy, so it only filters search results.
_EXCLUDE = re.compile(r"\b(?:no|without|bina|not|except|anything but)\s+([a-z]{4,})\b", re.I)

_CURRENCY = r"(?:rs\.?|inr|₹|rupees?|rupaye|bucks)"
_NOT_MONEY = r"(?!\s*(?:-\s*)?(?:min|mins|minutes?|hrs?|hours?|km|kms|stars?|people|persons?|log|%)\b)(?!\d)"
_PRICE = [
    re.compile(
        rf"\b(?:under|below|less than|within|up ?to|max(?:imum)?(?: of)?|at most|not more than|no more than|"
        rf"budget(?:\s+(?:is|of|to|hai))*)\s*{_CURRENCY}?\s*(\d{{2,6}}){_NOT_MONEY}\s*{_CURRENCY}?",
        re.I,
    ),
    re.compile(
        rf"{_CURRENCY}?\s*(\d{{2,6}})\s*{_CURRENCY}?\s*"
        r"(?:ke andar|se kam|tak|ke neeche|or less|max|budget)\b",
        re.I,
    ),
]
_PER_PERSON = re.compile(r"\b(?:per (?:person|head|dish|plate|item)|each|apiece)\b", re.I)
_MINUTES = re.compile(
    r"\b(?:(?:in|within|under|below|less than)\s+)?(\d{1,3})\s*-?\s*"
    r"(?:mins?|minutes?)\b(?:\s+(?:mein|me|ke andar))?",
    re.I,
)
_HALF_HOUR = re.compile(r"\b(?:half an hour|half hour|aadhe? ghant[ae])\b(?:\s+(?:mein|me))?", re.I)
_ONE_HOUR = re.compile(r"\b(?:an hour|1 hour|one hour|ek ghant[ae])\b", re.I)

_NONVEG = re.compile(r"\bnon[ -]?veg(?:etarian)?s?\b", re.I)
# "I don't eat nonveg", "no nonveg", "nonveg nahi": the user wants vegetarian food, not meat.
_NONVEG_NO = re.compile(
    r"\b(?:no|without|avoid(?:ing)?|skip|never|not|bina|except|minus)\s+"
    r"(?:(?:eat|have|take|want|consume|order|do|touch|use|any|a)\s+){0,2}non[ -]?veg(?:etarian)?s?\b|"
    r"\b(?:don'?t|dont|do not|does not|doesn'?t|did not|didn'?t|can'?t|cant|cannot|can not|"
    r"couldn'?t|could not|won'?t|will not|would not)\s+"
    r"(?:(?:eat|have|take|want|consume|order|do|touch|use)\s+)?non[ -]?veg(?:etarian)?s?\b|"
    r"\bnon[ -]?veg(?:etarian)?s?\s+(?:nahi+n?|mat|na\s+ho|not|no|band)\b",
    re.I,
)
_VEGAN = re.compile(r"\bvegan\b", re.I)
_JAIN = re.compile(
    r"\bjain\b|\b(?:no|without|bina)\s+(?:onions?|pyaa?z)\b(?:\s*(?:,|and|or|aur|no|&)*\s*(?:garlic|lehsun))?",
    re.I,
)
_EGGETARIAN = re.compile(r"\beggetarian\b", re.I)
_VEG = re.compile(r"\b(?:pure\s+)?veg(?:etarian|gie)?\b|\bshakahari\b", re.I)

_MILD = re.compile(
    r"\b(?:(?:less|not|non|no|low|without)[ -](?:(?:too|very|so|much)\s+)?(?:spicy|spice)|mild(?:er)?|"
    r"kam (?:teekha|tikha|mirch\w*)|(?:teekha|tikha) (?:nahi+n?|mat|kam)|light(?:er)?|halka)\b",
    re.I,
)
_VERY_SPICY = re.compile(r"\b(?:(?:very|extra|super|really) spicy|(?:bahut|zyada) (?:teekha|tikha))\b", re.I)
_SPICY = re.compile(r"\b(?:spicy|spicier|teekha|tikha|masaledar|fiery|chatpata)\b", re.I)

_CUISINES = [
    (re.compile(p, re.I), name)
    for p, name in (
        (r"\bsouth[ -]?indian\b", "South Indian"),
        (r"\b(?:north[ -]?indian|punjabi|mughlai)\b", "North Indian"),
        (r"\b(?:indo[ -]?)?chinese\b", "Chinese"),
        (
            r"\bstreet[ -]?food\b|(?<!sprouts )(?<!sprout )\bchaat\b|\bsnacks?\b|\bnashta\b",
            "Street Food",
        ),
        (r"\b(?:desserts?|sweets?(?: dish)?|mithai|meetha|sweet tooth)\b", "Desserts"),
        (r"\b(?:healthy|health food|diet food)\b", "Healthy"),
        (r"\b(?:sea[ -]?food|coastal food)\b", "Seafood"),
    )
]

_SYNONYMS = {
    "chowmein": "noodle",
    "chow": "noodle",
    "murgh": "chicken",
    "murg": "chicken",
    "gosht": "mutton",
    "lamb": "mutton",
    "jhinga": "prawn",
    "shrimp": "prawn",
    "machli": "fish",
    "chawal": "rice",
    "anda": "egg",
    "golgappa": "puri",
    "puchka": "puri",
    "biriyani": "biryani",
    "briyani": "biryani",
    "biriani": "biryani",
    "dosai": "dosa",
    "chole": "chole",
    "chana": "chole",
}
_STOPWORDS = frozenset(
    """
    a an the and or of for to from in on at by with my me i we us our am is are was be been it its this
    that these those some something anything everything food foods meal meals dish dishes item items
    order orders ordering get give want wants need needs like would could can please pls plz kindly hi
    hello hey find show search look looking bring send have having eat eating hungry nice good great
    best tasty delicious yummy top rated rating highly popular quick fast now today tonight asap arrive
    arrives arriving arrival deliver delivered delivery reach lunch dinner breakfast brunch supper
    evening morning night late office team party friends family home two one three four five six seven
    eight nine ten couple people person persons just only also then than more much very really too so
    any all other another different new restaurant restaurants place places near nearby me whatever they
    recommend recommended their suggest suggestion option options allergic allergy allergies free
    without no not dont don do does did make add put cart swap replace change instead remove portion
    portions plate plates serving servings under below less within max maximum budget rupees rs inr
    minutes minute mins min hour let lets go ahead ok okay yes yeah sure thanks thank you your know what
    which who when where how will should i'm im ive i'd id one's mujhe muje mera meri mere hum humein
    kuch kuchh khana khaana khane chahiye chaiye karo kar kardo do dena dedo de mangwa mangwao mangao
    order bhai yaar aur ya bhi hai hain ho ka ki ke ko se mein me par wala wali wale accha acha badhiya
    jaldi abhi aaj koi ek tak andar bina nahi nahin mat liye vegetarian veg type style kind stuff
    something's tasting prefer preferably cheap cheapest cheaper affordable sasta saste closest similar
    match alternative whatever's fine nothing else bye goodbye namaste bhook bhookh lagi laga khilao khilado
    khila choose pick decide surprise first second third last same usual again reorder repeat change moved
    that's too expensive costly mehnga mahanga sounds perfect but sensitive sensitivity
    """.split()  # noqa: SIM905
)
# "Whatever is cheap" or "you pick" still tells us what to do, so it is not a vague request.
_DELEGATES = re.compile(
    r"\b(?:cheap\w*|sasta|saste|best rated|top rated|highest rated|popular|surprise me|"
    r"you (?:pick|choose|decide)|"
    r"up to you|anything is fine|anything works|usual|again|reorder|repeat|last (?:order|time))\b",
    re.I,
)


@dataclass
class Understood:
    max_price: int | None = None
    price_is_per_person: bool = False
    max_minutes: int | None = None
    avoid_allergens: list[str] = field(default_factory=list)
    unclear_allergy: bool = False  # an allergy was mentioned, but not which one
    diet: str | None = None
    wants_nonveg: bool = False
    min_spice: int | None = None
    max_spice: int | None = None
    cuisine: str | None = None
    terms: list[str] = field(default_factory=list)  # dish or restaurant words left over
    exclude: list[str] = field(default_factory=list)  # words the dish name must not contain
    delegates: bool = False

    @property
    def is_vague(self) -> bool:
        """True when nothing in the text says what to look for."""
        return not (
            self.max_price
            or self.max_minutes
            or self.avoid_allergens
            or self.diet
            or self.wants_nonveg
            or self.min_spice
            or self.max_spice
            or self.cuisine
            or self.terms
            or self.exclude
            or self.delegates
        )


_COUNTS = {
    **{w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)},  # noqa: SIM905
    **{"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "couple": 2},
}
_COUNT = rf"(\d{{1,2}}|{'|'.join(_COUNTS)})"
_FOR_PEOPLE = re.compile(
    rf"\bfor\s+(?:a\s+)?{_COUNT}\b(?!\s*(?:-\s*)?(?:min|mins|minutes?|hrs?|hours?|km|days?|rs|rupees?|bucks|%))|"
    rf"\b{_COUNT}\s+(?:people|persons?|logo?n?)\b"
)
_OF_THOSE = re.compile(
    rf"\b{_COUNT}\s+(?:of\s+(?:the|those|these|them|that|it)|plates?|portions?|servings?)\b"
)
_BEFORE_WORD = re.compile(rf"(?:([a-z']+)\s+)?\b{_COUNT}\s*x?\s+([a-z]+)")
_MAKE_IT = re.compile(
    rf"\bmake\s+(?:it|that|them)\s+{_COUNT}\b(?!\s*(?:%|rs|rupees?|min|mins|minutes?))|"
    rf"\b{_COUNT}\s+kar\s*(?:do|dena|de)\b"
)
_MOST_AT_ONCE = 50


def _number(match: re.Match[str]) -> int:
    word = next(g for g in match.groups() if g)
    return int(word) if word.isdigit() else _COUNTS[word]


def new_quantity(text: str) -> int | None:
    """The number in "make it two" or "teen kar do", which replaces the amount already in the cart."""
    match = _MAKE_IT.search(text.lower())
    return _number(match) if match else None


def asked_quantity(text: str) -> int | None:
    """How many the user asked for, when the message gives one clear number. "2 dosas and 1 idli" does not."""
    lowered = text.lower()
    found = {_number(m) for p in (_FOR_PEOPLE, _OF_THOSE) for m in p.finditer(lowered)}
    for before, count, after in _BEFORE_WORD.findall(lowered):
        # "Dosa Junction 7" is a name, and in "bhej do dosa" the "do" is a verb.
        named = count.isdigit() and singular(before) in restaurant_vocabulary()
        verb = count == "do" and before in (
            "kar",
            "de",
            "bhej",
            "dila",
            "mangwa",
            "add",
            "please",
            "what",
            "you",
        )
        pointing = count == "one" and before in ("first", "second", "third", "last", "that", "this", "which")
        if not (named or verb or pointing) and _canonical(after) in dish_vocabulary():
            found.add(int(count) if count.isdigit() else _COUNTS[count])
    quantity = found.pop() if len(found) == 1 else None
    return quantity if quantity and quantity <= _MOST_AT_ONCE else None


def names_food(words: Understood) -> bool:
    """The message says what to look for, clearly enough that a search is the right next step."""
    known = dish_vocabulary() | restaurant_vocabulary()
    return bool(
        words.cuisine
        or words.min_spice
        or words.max_spice
        or words.max_price
        or words.delegates
        or any(term in known for term in words.terms)
    )


def singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def tokens(text: str) -> list[str]:
    return [singular(w) for w in re.findall(r"[a-z]+|\d+", text.lower())]


@lru_cache
def dish_vocabulary() -> frozenset[str]:
    dishes = json.loads((ROOT / "data" / "dishes.json").read_text())
    return frozenset(t for dish in dishes for t in tokens(dish["name"]) if not t.isdigit())


@lru_cache
def restaurant_vocabulary() -> frozenset[str]:
    restaurants = json.loads((ROOT / "data" / "restaurants.json").read_text())
    return frozenset(t for r in restaurants for t in tokens(r["name"]) if not t.isdigit())


def _canonical(word: str) -> str:
    word = singular(_SYNONYMS.get(word, word))
    word = _SYNONYMS.get(word, word)
    vocabulary = dish_vocabulary() | restaurant_vocabulary()
    if word in vocabulary or len(word) < 5:
        return word
    close = difflib.get_close_matches(word, vocabulary, n=1, cutoff=0.82)
    return close[0] if close else word


@lru_cache
def _dish_names() -> tuple[frozenset[str], ...]:
    dishes = json.loads((ROOT / "data" / "dishes.json").read_text())
    return tuple({frozenset(tokens(dish["name"])) for dish in dishes})


def is_one_dish(terms: list[str]) -> bool:
    """Two or more words that belong together in the name of a dish, such as "masala dosa"."""
    return len(terms) > 1 and any(set(terms) <= name for name in _dish_names())


def _starts_a_dish(words: list[str]) -> bool:
    """ "paneer butter masala" in "allergic to peanuts, paneer butter masala please" is the order."""
    run: list[str] = []
    for word in words[:5]:
        if not word.isalpha() or word in _STOPWORDS or word in _JOINS:
            break
        run.append(singular(word))
    return is_one_dish(run)


def _allergy_word(words: list[str]) -> str | None:
    """The one typed word as an allergy word, forgiving a small typo such as "penut"."""
    word = "".join(words)
    if word in ALLERGY_WORDS or word.removesuffix("s") in ALLERGY_WORDS:
        return word
    if len(words) > 1 or len(word) < 5:
        return None
    close = difflib.get_close_matches(word.removesuffix("s"), ALLERGY_WORDS, n=1, cutoff=0.88)
    return close[0] if close else None


def _allergy_list(words: list[str], *, backwards: bool) -> tuple[list[str], int]:
    """The foods listed next to "allergic to" or "allergy", and how many words the list takes up.

    A food this does not know is kept when it stands right beside the trigger or an "and"."""
    found: list[str] = []
    expects = True  # a food must come here, so an unknown word is one
    after_comma = False
    i = used = 0
    while i < len(words):
        for size in (3, 2, 1):
            part = words[i : i + size]
            if len(part) < size or not (label := _allergy_word(part[::-1] if backwards else part)):
                continue
            if after_comma and not backwards and _starts_a_dish(words[i:]):
                return found, used
            found.append(label)
            i += size
            used = i
            expects = after_comma = False
            break
        else:
            word = words[i]
            if word in _JOINS:
                expects, after_comma = True, False
            elif word == "," and not expects:
                after_comma = True
            elif word not in _LITTLE or (backwards and word in ("my", "the", "any")):
                a_food = word.isalpha() and len(word) > 2 and word not in _STOPWORDS | _NOT_A_FOOD
                if word in ("seed", "seeds") and found and not backwards:
                    pass
                elif a_food and (expects or (after_comma and word not in dish_vocabulary())):
                    found.append(word)
                    expects = after_comma = False
                else:
                    break
                used = i + 1
            i += 1
    return found, used


def _said_allergies(text: str) -> tuple[set[str], str, bool]:
    """Allergies stated in the text, the text without them, and whether one was mentioned but not named.

    Nothing about an allergy may be dropped silently: an unknown food is kept as a label, so dishes with it
    in the name are refused and the user is told that the menus cannot confirm the rest."""
    text = _NO_ALLERGY_SAID.sub(" ", text)
    claimed = bool(_CLAIMS_ALLERGY.search(text))
    avoid: set[str] = set()
    kept = text
    for trigger in _ALLERGY_TRIGGER.finditer(text):
        start, end = trigger.span()
        before = list(_ALLERGY_TOKEN.finditer(text[:start]))
        found: list[str] = []
        # "peanut allergy", "peanut se allergic", but never "I am allergic".
        said_se = bool(before) and before[-1].group() in ("se", "से")
        if not trigger["list"]:
            found, used = _allergy_list([t.group() for t in reversed(before)], backwards=True)
            if trigger["adjective"] and not said_se and not all(_allergy_word([f]) for f in found):
                found, used = [], 0  # the "deathly" of "deathly allergic" is not a food
            start = before[-used].start() if used else start
        if not found and (link := _ALLERGY_LINK.match(text, end)):
            after = list(_ALLERGY_TOKEN.finditer(text, link.end()))
            found, used = _allergy_list([t.group() for t in after], backwards=False)
            end = after[used - 1].end() if used else end
        if found:
            avoid.update(parse_allergens(found))
            kept = kept.replace(text[start:end], " ", 1)
    return avoid, kept, claimed and not avoid


def understand(text: str) -> Understood:
    out = Understood(delegates=bool(_DELEGATES.search(text)))
    rest = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower().replace("’", "'"))

    def take(pattern: re.Pattern[str]) -> re.Match[str] | None:
        nonlocal rest
        match = pattern.search(rest)
        if match:
            rest = pattern.sub(" ", rest)
        return match

    if match := take(_MINUTES):
        out.max_minutes = int(match.group(1))
    elif take(_HALF_HOUR):
        out.max_minutes = 30
    elif take(_ONE_HOUR):
        out.max_minutes = 60

    for pattern in _PRICE:
        if out.max_price is None and (match := take(pattern)):
            out.max_price = int(match.group(1))
    out.price_is_per_person = out.max_price is not None and bool(take(_PER_PERSON))

    if take(_JAIN):
        out.diet = "jain"
    avoid, rest, out.unclear_allergy = _said_allergies(rest)
    if take(_CELIAC):
        avoid.add("gluten")
    for pattern in _AVOID:
        for match in pattern.finditer(rest):
            words = re.findall(_ALLERGEN_WORD, match.group(1), re.I)
            avoid.update(parse_allergens(words))
        rest = pattern.sub(" ", rest)
    if take(_NONVEG_NO):
        out.diet = out.diet or "veg"
    elif take(_NONVEG):
        out.wants_nonveg = True
    if take(_VEGAN):
        out.diet = out.diet or "veg"
        avoid.update(("dairy", "egg"))
    if take(_EGGETARIAN):
        out.diet = out.diet or "eggetarian"
    if take(_VEG):
        out.diet = out.diet or "veg"
    out.avoid_allergens = sorted(avoid)
    out.unclear_allergy &= not avoid  # "no peanuts please, I'm allergic" did name it

    if take(_MILD):
        out.max_spice = 2
    elif take(_VERY_SPICY):
        out.min_spice = 4
    elif take(_SPICY):
        out.min_spice = 3

    for pattern, cuisine in _CUISINES:
        if take(pattern) and out.cuisine is None:
            out.cuisine = cuisine

    for match in _EXCLUDE.finditer(rest):
        if (term := _canonical(match.group(1))) in dish_vocabulary():
            out.exclude.append(term)
            rest = rest.replace(match.group(0), " ")

    seen: list[str] = []
    for word in re.findall(r"[a-z']+", rest):
        if word in _STOPWORDS or len(word) < 3:
            continue
        term = _canonical(word)
        if term not in _STOPWORDS and term not in seen:
            seen.append(term)
    out.terms = seen
    return out
