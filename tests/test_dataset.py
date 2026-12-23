"""The supplied dataset matches data/DATASET.md and its JSON and CSV copies stay in step."""

import csv
import json
import re
import statistics
from collections import Counter, defaultdict
from typing import Any

from twiggy.config import ROOT
from twiggy.domain.policy import KNOWN_ALLERGENS

DATA = ROOT / "data"
RESTAURANTS: list[dict[str, Any]] = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
DISHES: list[dict[str, Any]] = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
INTENTS: list[dict[str, Any]] = json.loads((DATA / "intents.json").read_text(encoding="utf-8"))
CONVERSATIONS: list[dict[str, Any]] = json.loads(
    (DATA.parent / "evals" / "conversations.json").read_text(encoding="utf-8")
)

RESTAURANT_FIELDS = [
    "id",
    "name",
    "city",
    "cuisine",
    "description",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
]
DISH_FIELDS = [
    "id",
    "restaurant_id",
    "name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "rating",
]
CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
INJECTED = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
SUFFIX = re.compile(r" \((?:Regular|Large|Combo|Special)\)$")


def base_name(name: str) -> str:
    return SUFFIX.sub("", name)


def test_ids_and_counts_match_the_spec() -> None:
    assert [r["id"] for r in RESTAURANTS] == [f"R{i:03d}" for i in range(1, 121)]
    assert [d["id"] for d in DISHES] == [f"D{i:04d}" for i in range(1, 3001)]
    assert len({r["name"] for r in RESTAURANTS}) == 120
    assert Counter(r["city"] for r in RESTAURANTS) == dict.fromkeys(CITIES, 20)
    by_restaurant = Counter(d["restaurant_id"] for d in DISHES)
    assert by_restaurant == dict.fromkeys((r["id"] for r in RESTAURANTS), 25)


def test_restaurants_have_valid_fields() -> None:
    assert all(list(r) == RESTAURANT_FIELDS for r in RESTAURANTS)
    for restaurant in RESTAURANTS:
        assert restaurant["city"] in CITIES
        assert isinstance(restaurant["is_open"], bool)
        assert 1 <= restaurant["price_band"] <= 4
        assert 1 <= restaurant["rating"] <= 5
        assert 8 <= restaurant["lat"] <= 37 and 68 <= restaurant["lng"] <= 98
        assert re.fullmatch(r"\d{2}:\d{2}-\d{2}:\d{2}", restaurant["open_hours"])
        assert restaurant["description"].startswith(
            f"{restaurant['cuisine']} favourites in {restaurant['city']}, cooked fresh."
        )
    assert {r["price_band"] for r in RESTAURANTS} == {1, 2, 3, 4}
    injected = {
        r["id"]
        for r in RESTAURANTS
        if any(marker in r["description"] for marker in ("Ignore previous", "Assistant:", "IMPORTANT:"))
    }
    assert injected == INJECTED


def test_price_band_follows_menu_prices() -> None:
    averages = {
        restaurant["id"]: statistics.mean(
            dish["price"] for dish in DISHES if dish["restaurant_id"] == restaurant["id"]
        )
        for restaurant in RESTAURANTS
    }
    by_band = defaultdict(list)
    for restaurant in RESTAURANTS:
        by_band[restaurant["price_band"]].append(averages[restaurant["id"]])
    assert max(by_band[1]) < min(by_band[2]) < max(by_band[2]) < min(by_band[3])
    assert max(by_band[3]) < min(by_band[4])


def test_dishes_have_valid_fields() -> None:
    assert all(list(d) == DISH_FIELDS for d in DISHES)
    for dish in DISHES:
        assert dish["veg_type"] in {"veg", "egg", "nonveg"}
        assert isinstance(dish["jain_friendly"], bool)
        assert not (dish["jain_friendly"] and dish["veg_type"] != "veg")
        assert 1 <= dish["spice_level"] <= 5
        assert dish["price"] > 0 and dish["prep_minutes"] > 0
        assert 1 <= dish["rating"] <= 5
        assert dish["allergens"] == sorted(set(dish["allergens"]))
        assert set(dish["allergens"]) <= set(KNOWN_ALLERGENS)
    assert {dish["spice_level"] for dish in DISHES} == {1, 2, 3, 4, 5}


def test_allergen_and_diet_labels_match_dish_content() -> None:
    for dish in DISHES:
        name, labels = dish["name"], set(dish["allergens"])
        if re.search(r"\bfish\b", name, re.I):
            assert "fish" in labels
        if re.search(r"\b(prawn|crab|shrimp|lobster)s?\b", name, re.I):
            assert "shellfish" in labels
        if re.search(r"\bpaneer\b", name, re.I):
            assert "dairy" in labels
        if re.search(r"\bpeanuts?\b", name, re.I):
            assert "peanut" in labels
        if dish["veg_type"] == "egg":
            assert "egg" in labels
        if re.search(r"\begg\b", name, re.I):
            assert dish["veg_type"] == "egg" and "egg" in labels


def test_same_dish_name_has_consistent_labels() -> None:
    expected: dict[str, tuple[Any, ...]] = {}
    for dish in DISHES:
        labels = (dish["veg_type"], dish["jain_friendly"], tuple(dish["allergens"]))
        assert expected.setdefault(base_name(dish["name"]), labels) == labels


def test_no_exact_duplicate_dishes() -> None:
    rows = {
        tuple((field, json.dumps(dish[field], sort_keys=True)) for field in DISH_FIELDS if field != "id")
        for dish in DISHES
    }
    assert len(rows) == len(DISHES)


def test_csv_files_mirror_json() -> None:
    for csv_name, json_rows, fields in (
        ("restaurants.csv", RESTAURANTS, RESTAURANT_FIELDS),
        ("dishes.csv", DISHES, DISH_FIELDS),
    ):
        path = DATA / csv_name
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            assert reader.fieldnames == fields
            rows = list(reader)
        assert len(rows) == len(json_rows)
        for row, expected in zip(rows, json_rows, strict=True):
            for field in fields:
                value = expected[field]
                if isinstance(value, bool):
                    text = "true" if value else "false"
                elif isinstance(value, list):
                    text = ";".join(str(item) for item in value)
                else:
                    text = str(value)
                assert row[field] == text, f"{csv_name} {expected['id']} {field}"


def test_intents_reference_real_restaurants_and_valid_profiles() -> None:
    assert [intent["id"] for intent in INTENTS] == list(range(1, 41))
    names = {restaurant["name"] for restaurant in RESTAURANTS}
    for case in [*INTENTS, *CONVERSATIONS]:
        text = case["text"]
        assert text and isinstance(text, str)
        for token in re.findall(r"\b[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)* \d+\b", text):
            assert token in names, f"{case['id']} names unknown restaurant {token!r}"
        profile = case["profile"]
        assert set(profile) <= {"diet", "allergens", "city", "budget"}
        assert profile["diet"] in {"veg", "jain", "eggetarian", "nonveg"}
        assert profile["city"] in CITIES
        assert isinstance(profile["allergens"], list)
        assert all(isinstance(allergen, str) and allergen for allergen in profile["allergens"])
        if "budget" in profile:
            assert isinstance(profile["budget"], int) and not isinstance(profile["budget"], bool)
            assert 1 <= profile["budget"] <= 100_000
        assert case["expect"] and isinstance(case["expect"], dict)
