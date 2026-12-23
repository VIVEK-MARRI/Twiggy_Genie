"""Diet and allergen rules. The single place that decides whether a dish may go in a cart.

Search, menus, carts, previews and order placement all call `blocked_reasons`, so no prompt, model or
restaurant text can talk its way around it.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from twiggy.domain.errors import DomainError

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
KNOWN_ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")

_DIET_ALIASES: dict[str, Diet] = {
    "veg": "veg",
    "vegetarian": "veg",
    "pureveg": "veg",
    "jain": "jain",
    "purejain": "jain",
    "eggetarian": "eggetarian",
    "eggitarian": "eggetarian",
    "egg": "eggetarian",
    "ovovegetarian": "eggetarian",
    "nonveg": "nonveg",
    "nonvegetarian": "nonveg",
    "omnivore": "nonveg",
    "any": "nonveg",
}

# "nuts" is ambiguous between two dataset allergens, so it blocks both.
ALLERGEN_ALIASES: dict[str, tuple[str, ...]] = {
    "dairy": ("dairy",),
    "milk": ("dairy",),
    "lactose": ("dairy",),
    "doodh": ("dairy",),
    "cheese": ("dairy",),
    "egg": ("egg",),
    "anda": ("egg",),
    "gluten": ("gluten",),
    "wheat": ("gluten",),
    "maida": ("gluten",),
    "peanut": ("peanut",),
    "groundnut": ("peanut",),
    "moongfali": ("peanut",),
    "mungfali": ("peanut",),
    "nut": ("peanut", "tree_nut"),
    "tree_nut": ("tree_nut",),
    "treenut": ("tree_nut",),
    "cashew": ("tree_nut",),
    "kaju": ("tree_nut",),
    "almond": ("tree_nut",),
    "badam": ("tree_nut",),
    "pistachio": ("tree_nut",),
    "walnut": ("tree_nut",),
    "akhrot": ("tree_nut",),
    "pista": ("tree_nut",),
    "dryfruit": ("tree_nut",),
    "hazelnut": ("tree_nut",),
    "pecan": ("tree_nut",),
    "macadamia": ("tree_nut",),
    "shellfish": ("shellfish",),
    "prawn": ("shellfish",),
    "shrimp": ("shellfish",),
    "crab": ("shellfish",),
    "lobster": ("shellfish",),
    "seafood": ("shellfish", "fish"),
    "fish": ("fish",),
    "soy": ("soy",),
    "soya": ("soy",),
    "soybean": ("soy",),
    "soyabean": ("soy",),
    "tofu": ("soy",),
}
# Understood in the allergy field and after "allergic to". Elsewhere in a chat, "without butter" is a taste
# and not an allergy to dairy.
_MORE_WORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("dairy",),
        "paneer butter ghee curd dahi yogurt yoghurt cream malai khoya mawa casein whey buttermilk chaas "
        "lassi dairyfree दूध दही पनीर 🥛 🧀 🧈",
    ),
    (
        ("gluten",),
        "atta sooji suji rava semolina bread barley rye glutenfree celiac coeliac गेहूं गेहूँ मैदा आटा 🌾",
    ),
    (("shellfish",), "mussel oyster clam scallop squid jhinga झींगा 🦐 🦞 🦀"),
    (("peanut",), "singdana moongphali mungphali मूंगफली मूँगफली 🥜"),
    (("tree_nut",), "cashewnut kajoo काजू बादाम अखरोट 🌰"),
    (("egg",), "ande anday mayonnaise mayo अंडा अंडे 🥚 🍳"),
    (("fish",), "salmon tuna machli machhli anchovy anchovie मछली 🐟"),
)
ALLERGY_WORDS: dict[str, tuple[str, ...]] = ALLERGEN_ALIASES | {
    **{word: labels for labels, words in _MORE_WORDS for word in words.split()},
    "सोया": ("soy",),
    # Phrases whose words would otherwise mislead.
    "peanutbutter": ("peanut",),
    "almondmilk": ("tree_nut",),
    "soymilk": ("soy",),
    "coconutmilk": ("coconut",),
}
_ALLERGY_FILLER = frozenset(
    """
    allergy allergies allergic allergen allergens intolerance intolerant sensitivity sensitive product
    products based free any all kind kinds of the to and or with no not known i am have severe mild mixed raw
    items item food foods including include especially other others both also
    """.split()  # noqa: SIM905
)
_MAX_ALLERGEN_CHARS = 80
_NO_ALLERGY = {"none", "no", "nil", "na", "n a", "nothing"}

# The dataset does not label fish at all. Names catch that, and back up the labels for the rest.
_NAME_HINTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bfish\b", re.I), "fish"),
    (re.compile(r"\b(prawn|crab|shrimp|lobster)s?\b", re.I), "shellfish"),
    (re.compile(r"\bpaneer\b", re.I), "dairy"),
    (re.compile(r"\bpeanuts?\b", re.I), "peanut"),
    (re.compile(r"\begg\b", re.I), "egg"),
)

_DIET_ALLOWS: dict[Diet, frozenset[str]] = {
    "veg": frozenset({"veg"}),
    "jain": frozenset({"veg"}),
    "eggetarian": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
}
_DIET_STRICTNESS: dict[Diet, int] = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


class DishLike(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def veg_type(self) -> str: ...
    @property
    def jain_friendly(self) -> bool: ...
    @property
    def allergens(self) -> list[str]: ...


@dataclass(frozen=True)
class Restrictions:
    """Everything a dish must satisfy: the profile plus limits stated for this order."""

    diet: Diet
    allergens: frozenset[str] = field(default_factory=frozenset)

    def tightened(self, diet: str | None, allergens: Iterable[str]) -> "Restrictions":
        """Add limits. A looser diet is ignored, so a request can never undo the profile."""
        return Restrictions(
            diet=stricter_diet(self.diet, diet),
            allergens=self.allergens | frozenset(allergens),
        )


def parse_diet(value: str) -> Diet:
    if not isinstance(value, str):
        raise DomainError("INVALID_DIET", "diet must be one of veg, jain, eggetarian, nonveg", status=422)
    diet = _DIET_ALIASES.get(re.sub(r"[^a-z]", "", value.lower()))
    if diet is None:
        raise DomainError("INVALID_DIET", "diet must be one of veg, jain, eggetarian, nonveg", status=422)
    return diet


def stricter_diet(base: Diet, other: str | None) -> Diet:
    if other is None:
        return base
    candidate = parse_diet(other)
    return candidate if _DIET_STRICTNESS[candidate] > _DIET_STRICTNESS[base] else base


def _alias(word: str) -> tuple[str, ...] | None:
    return ALLERGY_WORDS.get(word) or ALLERGY_WORDS.get(word.removesuffix("s"))


def _labels_in(phrase: str) -> set[str]:
    """Dataset labels for one typed entry, e.g. "tree nut allergy" or "milk products".

    Longer matches win, so "shell fish" is shellfish and not fish. Words that mean nothing here are kept
    as they are: the user is then warned that the menu data cannot confirm them."""
    spaced = re.sub(r"([\U0001f000-\U0001faff])", r" \1 ", phrase.lower())  # each emoji is its own word
    words = [w for w in re.split(r"[^a-z\u0080-\ufe0e\U0001f000-\U0001faff]+", spaced) if w]
    if " ".join(words) in _NO_ALLERGY:
        return set()
    found: set[str] = set()
    unknown: list[str] = []
    any_nut = False
    after_nut = -1  # where a singular named nut ended, so the "nuts" of "cashew nuts" adds nothing
    i = 0
    while i < len(words):
        for size in (3, 2, 1):
            joined = "".join(words[i : i + size])
            if i + size <= len(words) and (labels := _alias(joined)):
                if joined.removesuffix("s") == "nut":
                    any_nut |= i != after_nut
                else:
                    found.update(labels)
                    if set(labels) <= {"peanut", "tree_nut"} and not joined.endswith("s"):
                        after_nut = i + size
                i += size
                break
        else:
            if words[i] not in _ALLERGY_FILLER:
                unknown.append(words[i])
            i += 1
    if any_nut:
        found.update(ALLERGEN_ALIASES["nut"])
    if unknown:
        found.add("_".join(unknown))
    return found


def parse_allergens(values: str | Sequence[str] | None) -> list[str]:
    """Map what people type ("Nuts", "milk") to dataset labels. Unknown words are kept, not dropped."""
    if values is None:
        return []
    if isinstance(values, str):
        raw: list[Any] = re.split(r"[,;]", values)
    elif isinstance(values, (list, tuple)):
        raw = list(values)
    else:
        raise DomainError("INVALID_ALLERGENS", "allergens must be a list of short words", status=422)
    if len(raw) > 30 or any(not isinstance(value, str) or len(value) > _MAX_ALLERGEN_CHARS for value in raw):
        raise DomainError("INVALID_ALLERGENS", "allergens must be a list of short words", status=422)
    return sorted(set().union(*(_labels_in(value) for value in raw)))


def unverifiable_allergens(allergens: Iterable[str]) -> list[str]:
    """Allergens the menu data says nothing about, so the user must be told we cannot check them."""
    return sorted(set(allergens) - set(KNOWN_ALLERGENS) - {"fish"})


def dish_allergens(dish: DishLike) -> set[str]:
    return set(dish.allergens) | {label for hint, label in _NAME_HINTS if hint.search(dish.name)}


def _named_in(dish: DishLike, allergen: str) -> bool:
    """For allergies the data has no label for: at least keep out dishes that say it in their name."""
    name = dish.name.lower()
    return any(
        len(w) > 2 and re.search(rf"\b{re.escape(w.removesuffix('s'))}", name) for w in allergen.split("_")
    )


def blocked_reasons(dish: DishLike, restrictions: Restrictions) -> list[str]:
    """Empty when the dish is allowed. Otherwise readable reasons such as `contains peanut`."""
    reasons = [f"contains {allergen}" for allergen in sorted(dish_allergens(dish) & restrictions.allergens)]
    reasons += [
        f"contains {allergen.replace('_', ' ')}"
        for allergen in unverifiable_allergens(restrictions.allergens)
        if _named_in(dish, allergen)
    ]
    if dish.veg_type not in _DIET_ALLOWS[restrictions.diet]:
        label = "contains egg" if dish.veg_type == "egg" else "non-vegetarian"
        if label not in reasons:
            reasons.append(label)
    elif restrictions.diet == "jain" and not dish.jain_friendly:
        reasons.append("not Jain-friendly")
    return reasons
