"""Decisions Genie makes in code because a model must not be trusted with them.

* Is this message a plain yes? Only then may an order be placed.
* Is this request too vague to act on? Then the model gets no tools and can only ask.
* Which limits did the user state? They are added to every tool call, whatever the model remembers.
"""

import re
import unicodedata
from typing import Any

from pydantic import BaseModel, Field

from twiggy.domain.language import Understood, dish_vocabulary, tokens, understand

# A yes is built only from these phrases, start to end. Anything else in the message, even one word or
# emoji, and it is not a yes: a missed yes costs one more tap, a wrong one buys food.
_DEFINITE = """
    yes|yeah|yep|yup|yess|ya|confirm|confirmed|confirm it|confirm (?:the |my )?order|sure|for sure|proceed|
    i am sure|i'm sure|bilkul|absolutely|definitely|haan ji|haanji|hanji|haan|han|haa|ha|ji haan|ji han|ji|
    हाँ जी|हां जी|जी हाँ|जी हां|हाँ|हां|हा|जी|👍|✅
"""
_GO = """
    go ahead(?: with it| and (?:order|place) it)?|go for it|do it|let's do it|please do|book it|send it|
    (?:place|order) it|(?:place|book|confirm|send) (?:the|my) order|place order|
    (?:order )?kar ?do(?: order)?|(?:order )?kar ?dena|order karo|order bhej do|bhej do|mangwa do|
    (?:ऑर्डर )?कर दो|(?:ऑर्डर )?कर दीजिए|(?:ऑर्डर )?भेज दो
"""
_FINE = """
    ok|okay|okey|k|alright|perfect|looks good|sounds good|theek|thik|theek hai|thek hai|thik hai|sahi hai|
    chalega|ठीक है|ठीक|चलेगा
"""
# Adds nothing by itself, so it counts only beside a phrase from above.
_AGREES = """
    order|now|right now|abhi|that is all|that's all|
    (?:(?:this|that|it|the order|order|everything|all)(?: is|'s) )?(?:all )?
    (?:correct|right|fine|good|perfect|ok|okay|great)
"""
_POLITE = "please|pls|plz|bhai|yaar|ji|sir|🙏|😊|🙂|😀|😄"
_THANKS = "thanks|thank you|thank you so much|thanks a lot|shukriya|dhanyavaad|धन्यवाद|शुक्रिया"


def _phrase(source: str) -> str:
    return "(?:" + re.sub(r"\n\s*", "", source).strip() + r")(?![a-z'\u0900-\u097f])"


# Punctuation, quotes, markdown, and the invisible marks that go with an emoji (skin tone, colour variant).
_GAP = r"[\s.,!…\"“”*~()\-\u0964\ufe0f\U0001f3fb-\U0001f3ff]*"
_ANY = "|".join(_phrase(p) for p in (_DEFINITE, _GO, _FINE, _AGREES, _POLITE))
_CLEAR = f"{_phrase(_DEFINITE)}|{_phrase(_GO)}"
# "Ok thanks" often ends a chat, so with thanks it needs a clearer word than "ok" beside it.
_YES = re.compile(
    rf"{_GAP}(?:(?:{_ANY}|{_phrase(_THANKS)}){_GAP})*(?:{_CLEAR}){_GAP}(?:(?:{_ANY}|{_phrase(_THANKS)}){_GAP})*"
    rf"|{_GAP}(?:(?:{_ANY}){_GAP})*{_phrase(_FINE)}{_GAP}(?:(?:{_ANY}){_GAP})*"
)
_LAUGHING = re.compile(r"\bha\W+ha\b")
_MOST_YES_WORDS = 9  # nobody needs more, and it bounds the time the pattern can take


_NO = re.compile(
    r"^(?:no|nah|nope|nahi+n?|mat|stop|wait|ruko|don't|dont|do not|cancel|not now|not yet|नहीं)\b", re.I
)
_CANCEL = re.compile(
    r"\b(?:cancel|call it off|radd|stop (?:the|my) order|don't want (?:it|the order)(?: any ?more)?[\s.!]*$)",
    re.I,
)
_KEEP = re.compile(
    r"\b(?:don't|dont|do not|never|no need to|(?:should|could you|would|must|can|will) not)\s+"
    r"(?:(?:you|ever|please|even|want|wish|need|to|me|we|should)\s+){0,5}cancel|"
    r"\bdon't want (?:it|this|(?:the|my) order) cancell?ed|\bnot to cancel|"
    r"\bcancel\w*\s+(?:(?:karo|kar|karna|karna hai)\s+)?(?:mat|nahi+n?|na)\b|\bmat\s+(?:karo\s+)?cancel",
    re.I,
)
_ORDER_TALK = re.compile(
    r"\b(?:track|status|cancel|where(?:'s| is)|kahan|kaha|how long|kitn[aei]|reached|cart|bill|total|"
    r"remove|hatao|clear|empty)\b",
    re.I,
)


def is_yes(text: str) -> bool:
    """True only when the whole message is a yes to "shall I place it?"."""
    said = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    if len(re.findall(r"[^\W_]+", said)) > _MOST_YES_WORDS or len(said) > 90 or _LAUGHING.search(said):
        return False
    return bool(_YES.fullmatch(said))


# A model sometimes says it did something without calling the tool. These words are checked against what
# really happened in the turn.
_CLAIMS_CART_CHANGE = re.compile(
    r"\b(?:i(?:'ve| have|'ll| will)?(?: just)? (?:add|swap|remov|updat|replac|chang)\w*|adding|added|swapped|"
    r"removed|updated your|in your cart now|add kar diya|daal diya|cart (?:mein|me) (?:hai|daal|add))\b",
    re.I,
)
_CLAIMS_ORDER = re.compile(
    r"\border (?:is|has been|was|ho gaya)? ?(?:placed|confirmed|on its way|all set)\b|\bplaced your order\b",
    re.I,
)
_ANNOUNCES_SEARCH = re.compile(
    r"\b(?:i'll|i will|let me(?! know)|let's|i(?:'m| am)(?! here| happy| glad))\b[^.?!\n]{0,40}"
    r"\b(?:search|find|look(?:ing)? (?:for|up))",
    re.I,
)
_BROWSING = re.compile(
    r"\b(?:show|list|options?|which|what|compare|menu|suggest|recommend|tell me|dikhao|batao|kya|kaun)\b|\?",
    re.I,
)


def announces_search(reply: str) -> bool:
    """ "I'll find you something" as the last words of a turn: a promise with nothing after it."""
    return bool(_ANNOUNCES_SEARCH.search(reply.replace("’", "'")))


def false_claim(reply: str, *, cart_changed: bool, order_exists: bool) -> str | None:
    """What the reply says happened but did not, or None."""
    text = reply.replace("’", "'")
    if _CLAIMS_ORDER.search(text) and not order_exists:
        return "You said an order was placed. None was, and you cannot place one."
    if _CLAIMS_CART_CHANGE.search(text) and not cart_changed:
        return "You said the cart changed, but you did not call a cart tool, so nothing changed."
    return None


_RUPEES = re.compile(r"₹\s?(\d[\d,]*)")


_PRICE_FIELD = re.compile(r'"(?:\w*price|\w*total|max_price)":\s*(\d+)')


def unseen_prices(reply: str, tool_text: str, user_text: str = "") -> list[int]:
    """Prices in the reply that no tool result or user message contains. A small model once offered
    "Ladoo for ₹100" when no such dish existed. Totals are fine: a known price times 2 to 12 passes."""
    # Only price fields count from tools, so ids and ratings cannot make a made-up price look real.
    from_tools = [*_PRICE_FIELD.findall(tool_text), *(n.replace(",", "") for n in _RUPEES.findall(tool_text))]
    known = {int(n) for n in [*from_tools, *re.findall(r"\d+", user_text.replace(",", ""))] if n}
    unseen = []
    for found in _RUPEES.findall(reply):
        price = int(found.replace(",", "") or 0)
        if (
            price
            and price not in known
            and not any(price % q == 0 and price // q in known for q in range(2, 13))
        ):
            unseen.append(price)
    return unseen


_ACCEPTS = re.compile(
    r"\b(?:add|go with|i'?ll (?:take|have)|pick|choose|(?:that|this|first|second|third|last) one|"
    r"daal do|dal do|le lo|wahi)\b",
    re.I,
)


_DECLINES = re.compile(
    r"\b(?:don't|dont|do not|won't|not|never|nahi+n?|mat|no|nothing|hate|instead|else|another|other|"
    r"cheaper|different|aur kuch|kuch aur)\b",
    re.I,
)


def tells_to_add(text: str) -> bool:
    """The user is choosing from what they were offered. A bare "ok thanks" is not that, and neither is
    "don't add it" or "add something else"."""
    return bool(_ACCEPTS.search(text)) and not _DECLINES.search(text.replace("’", "'")) and "?" not in text


def dish_on_offer(reply: str, dishes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The dish a question is about, when it names exactly one, so that a yes can only mean that dish."""
    if "?" not in reply:
        return None
    names = {d["name"] for d in dishes if d["name"] in reply}
    names = {n for n in names if not any(n != other and n in other for other in names)}
    if len(names) != 1:
        return None
    same_name = [d for d in dishes if d["name"] in names]
    return next((d for d in same_name if f"₹{d['price']}" in reply), same_name[-1])


_REMOVES = re.compile(
    r"\b(?:remove|delete|take (?:it |them )?out|clear|empty|hata ?(?:o|do|na|dena)|nikal ?(?:o|do))\b", re.I
)
_EVERYTHING = re.compile(r"\b(?:clear|empty|everything|all|sab|sabkuch|poora|whole|entire)\b", re.I)


def asks_to_remove(text: str) -> bool:
    return bool(_REMOVES.search(text)) and not is_no(text)


def lines_to_remove(text: str, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cart lines meant by "remove the dosa" or "empty my cart". Several for one dish name means the
    text fits all of them equally well, so the user has to say which."""
    said = set(tokens(text))
    shared = [len(said & set(tokens(line["name"]))) for line in lines]
    if not any(shared) and is_everything(text):
        return lines
    if not any(shared):
        return lines if len(lines) == 1 and not (set(understand(text).terms) & dish_vocabulary()) else []
    return [line for line, count in zip(lines, shared, strict=True) if count == max(shared)]


def is_everything(text: str) -> bool:
    return bool(_EVERYTHING.search(text))


def is_browsing(text: str) -> bool:
    """The user wants to look or compare, so filling the cart would be pushy."""
    return bool(_BROWSING.search(text))


def is_no(text: str) -> bool:
    return bool(_NO.search(text.strip()))


def asks_not_to_cancel(text: str) -> bool:
    return bool(_KEEP.search(text.replace("’", "'")))


def asks_to_cancel(text: str) -> bool:
    return bool(_CANCEL.search(text.replace("’", "'"))) and not asks_not_to_cancel(text)


class Pending(BaseModel):
    """The preview the user is looking at right now."""

    confirmation_id: str
    total: int


class ProposedEdit(BaseModel):
    """A cart change the user was just asked about. A yes runs exactly this, with no model involved."""

    tool: str
    arguments: dict[str, Any]
    new_limit: int | None = None  # set when the change goes over the user's own spending limit


class Limits(BaseModel):
    """What the user said about this order. Applied to tool calls by code."""

    max_total: int | None = None
    max_dish_price: int | None = None
    max_minutes: int | None = None
    avoid_allergens: list[str] = Field(default_factory=list)
    diet: str | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    quantity: int | None = None  # how many of the next dish; used up when it is added

    def update(self, words: Understood) -> None:
        if words.max_price is not None:
            if words.price_is_per_person:
                self.max_dish_price = words.max_price
            else:
                self.max_total = words.max_price
        if words.max_minutes is not None:
            self.max_minutes = words.max_minutes
        self.avoid_allergens = sorted({*self.avoid_allergens, *words.avoid_allergens})
        self.diet = words.diet or self.diet
        if words.min_spice or words.max_spice:  # the latest taste replaces the earlier one
            self.min_spice, self.max_spice = words.min_spice, words.max_spice

    def order_finished(self) -> None:
        """Money, time and taste belong to one order. Allergies and diet hold for the whole chat."""
        self.max_total = self.max_dish_price = self.max_minutes = None
        self.min_spice = self.max_spice = self.quantity = None

    def describe(self) -> str:
        parts = []
        if self.quantity:
            parts.append(f"quantity {self.quantity}")
        if self.max_total:
            parts.append(f"whole order at most ₹{self.max_total}")
        if self.max_dish_price:
            parts.append(f"each dish at most ₹{self.max_dish_price}")
        if self.max_minutes:
            parts.append(f"delivered within {self.max_minutes} minutes")
        if self.min_spice:
            parts.append(f"spicy, level {self.min_spice} or more")
        if self.max_spice:
            parts.append(f"mild, spice level {self.max_spice} or less")
        if self.avoid_allergens:
            parts.append(f"no {', '.join(self.avoid_allergens)}")
        if self.diet:
            parts.append(f"{self.diet} food only")
        return "; ".join(parts) or "none"


class ChatState(BaseModel):
    """What code remembers between turns. Stored with the chat, never shown to the model as is."""

    limits: Limits = Field(default_factory=Limits)
    pending: Pending | None = None
    proposed: ProposedEdit | None = None
    suggested: dict[str, Any] | None = None  # top dish of the last search, for "ok, add that"
    asked_allergy: bool = False  # Genie asked which food, so the next message names it
    just_asked: bool = False  # never ask two clarifying questions in a row


def should_ask_first(text: str, state: ChatState, cart: dict[str, Any], *, dishes_shown: bool) -> bool:
    """Ask when the message names no dish, cuisine, taste, limit or preference, and there is nothing for it
    to refer to: no cart and no dishes shown earlier. "make it two" is clear with those, empty without."""
    return (
        understand(text).is_vague
        and not cart["items"]
        and not dishes_shown
        and not state.just_asked
        and not _ORDER_TALK.search(text)
    )


# Filters a model may only use if the user brought the subject up. Small models like to add "sensible"
# ones, and then report that nothing is available.
_FILTER_NEEDS = {
    "max_price": re.compile(
        r"cheap|budget|afford|sast[ae]|price|cost|under|below|less|kam|₹|rs\b|\d{2,}", re.I
    ),
    "max_eta_minutes": re.compile(r"fast|quick|soon|jaldi|hurry|asap|min|hour|time|abhi", re.I),
    "min_spice": re.compile(r"spic|teekh|tikh|hot|masaledar|chatpat", re.I),
    "max_spice": re.compile(r"spic|teekh|tikh|mild|light|bland|less|kam", re.I),
}


def drop_invented_filters(arguments: dict[str, Any], everything_said: str) -> dict[str, Any]:
    return {
        k: v
        for k, v in arguments.items()
        if k not in _FILTER_NEEDS or _FILTER_NEEDS[k].search(everything_said)
    }


def apply_limits(tool: str, arguments: dict[str, Any], limits: Limits) -> dict[str, Any]:
    """Overwrite the model's arguments with the user's stated limits. Tighter always wins."""
    arguments = {k: v for k, v in arguments.items() if v is not None and v != ""}
    avoid = sorted({*(arguments.get("avoid_allergens") or []), *limits.avoid_allergens})

    if tool == "search_restaurants":
        caps = (arguments.get("max_price"), limits.max_total, limits.max_dish_price)
        if price := min((c for c in caps if c), default=None):
            arguments["max_price"] = price
        if limits.max_minutes:
            arguments["max_eta_minutes"] = min(
                arguments.get("max_eta_minutes") or limits.max_minutes, limits.max_minutes
            )
        if limits.min_spice or limits.max_spice:
            # A model once searched for "teekha" with a maximum spice level, so the user's word replaces both.
            for name in ("min_spice", "max_spice"):
                arguments.pop(name, None)
                if value := getattr(limits, name):
                    arguments[name] = value
        if limits.diet:
            arguments["diet"] = limits.diet
        if avoid:
            arguments["avoid_allergens"] = avoid
    elif tool == "get_menu":
        arguments["allowed_only"] = True
    elif tool in ("add_to_cart", "update_cart_item"):
        # A spending cap is only real if the user said it, so a cap the model made up is dropped.
        arguments.pop("max_total", None)
        if limits.max_total:
            arguments["max_total"] = limits.max_total
        if tool == "add_to_cart":
            if limits.quantity:
                arguments["quantity"] = limits.quantity
            arguments.pop("diet", None)
            if limits.diet:
                arguments["diet"] = limits.diet
            if avoid:
                arguments["avoid_allergens"] = avoid
    return arguments
