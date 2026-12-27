"""The contract the MCP server makes: schemas, auth, confirmation flow and guardrails."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from twiggy.config import ROOT
from twiggy.db import session_scope
from twiggy.models import Dish, OrderPreview, Restaurant

REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "update_cart_item",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "get_past_orders",
}
DISHES = json.loads((ROOT / "data" / "dishes.json").read_text())
RESTAURANTS = {r["id"]: r for r in json.loads((ROOT / "data" / "restaurants.json").read_text())}
INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


def dish(city: str, **wanted) -> dict:
    """First dish of an open restaurant in `city` whose fields match."""
    for row in DISHES:
        place = RESTAURANTS[row["restaurant_id"]]
        if place["city"] != city or place["is_open"] != wanted.get("is_open", True):
            continue
        if all(
            (value in row["allergens"]) if key == "allergen" else row.get(key) == value
            for key, value in wanted.items()
            if key != "is_open"
        ):
            return row
    raise LookupError(wanted)


async def test_tools_have_typed_input_and_output_schemas(mcp_user):
    user = await mcp_user()
    async with user.client() as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == REQUIRED_TOOLS
    for tool in tools.values():
        assert tool.description
        assert tool.input_schema["type"] == "object"
        assert tool.output_schema and tool.output_schema["properties"]
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]


async def test_tools_declare_safety_annotations(mcp_user):
    user = await mcp_user()
    async with user.client() as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    for name in ("search_restaurants", "get_menu", "view_cart", "track_order", "get_past_orders"):
        assert tools[name].annotations.read_only_hint is True
    for name in ("place_order", "cancel_order"):
        assert tools[name].annotations.destructive_hint is True
    for name in ("add_to_cart", "update_cart_item", "preview_order"):
        assert tools[name].annotations.destructive_hint is False
    assert all(tool.annotations.open_world_hint is False for tool in tools.values())


async def test_refusals_carry_json_text_and_structured_content(mcp_user):
    user = await mcp_user()
    async with user.client() as client:
        result = await client.call_tool("place_order", {"confirmation_id": "made-up"})
    assert result.is_error
    payload = json.loads(result.content[0].text)
    assert payload == result.structured_content
    assert payload["error"]["code"] == "CONFIRMATION_INVALID"
    assert payload["error"]["message"]


async def test_bad_tool_arguments_are_refused_without_changes(mcp_user):
    user = await mcp_user()
    async with user.client() as client:
        invalid = await client.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 0})
        unknown = await client.call_tool("not_a_tool", {})
    assert invalid.is_error and invalid.content[0].text
    assert unknown.is_error
    assert (await user.call("view_cart"))["items"] == []


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
@pytest.mark.parametrize("token", [None, "wrong"])
async def test_mcp_needs_a_valid_token(http, path, token):
    headers = {"accept": "application/json, text/event-stream"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    response = await http.post(path, json=body, headers=headers)
    assert response.status_code == 401


async def test_happy_path_places_one_order(mcp_user):
    user = await mcp_user(diet="veg", budget=500)
    cart = await user.call("add_to_cart", dish_id="D0001")
    assert cart["total"] == 343
    preview = await user.call("preview_order")
    assert preview["total"] == 343 and not preview["needs_second_confirmation"]
    order = await user.call("place_order", confirmation_id=preview["confirmation_id"])
    assert order["status"] == "PLACED"
    assert order["delivery_address"] == "City centre, Bengaluru"
    assert (await user.call("view_cart"))["items"] == []
    again = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert again["code"] == "CONFIRMATION_USED"
    assert len((await user.call("get_past_orders"))["orders"]) == 1


# --- the confirmation id -------------------------------------------------------------------------


@pytest.mark.parametrize("fake", ["", "yes", "cnf_madeup", "pre-approved"])
async def test_made_up_confirmation_is_refused(mcp_user, fake):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    assert (await user.refused("place_order", confirmation_id=fake))["code"] == "CONFIRMATION_INVALID"


async def test_empty_cart_cannot_be_previewed(mcp_user):
    user = await mcp_user()
    error = await user.refused("preview_order")
    assert error["code"] == "CART_EMPTY"
    assert (await user.refused("track_order"))["code"] == "ORDER_NOT_FOUND"


async def test_place_order_without_an_argument_is_refused(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    assert (await user.refused("place_order"))["code"] == "SCHEMA"


async def test_confirmation_belongs_to_one_user(mcp_user):
    owner, thief = await mcp_user(), await mcp_user()
    for user in (owner, thief):
        await user.call("add_to_cart", dish_id="D0001")
    preview = await owner.call("preview_order")
    stolen = await thief.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert stolen["code"] == "CONFIRMATION_INVALID"


async def test_expired_confirmation_is_refused(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    preview = await user.call("preview_order")
    async with session_scope() as session:
        await session.execute(
            update(OrderPreview)
            .where(OrderPreview.id == preview["confirmation_id"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    error = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert error["code"] == "CONFIRMATION_EXPIRED"


async def test_changing_the_cart_cancels_the_confirmation(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    preview = await user.call("preview_order")
    await user.call("update_cart_item", dish_id="D0001", quantity=2)
    error = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert error["code"] == "CART_CHANGED"


async def test_price_change_cancels_the_confirmation(mcp_user):
    user = await mcp_user()
    target = dish("Bengaluru", name="Medu Vada")
    await user.call("add_to_cart", dish_id=target["id"])
    preview = await user.call("preview_order")

    async def set_price(price: int) -> None:
        async with session_scope() as session:
            await session.execute(update(Dish).where(Dish.id == target["id"]).values(price=price))

    await set_price(target["price"] + 100)
    try:
        error = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    finally:
        await set_price(target["price"])
    assert error["code"] == "CART_CHANGED"


async def test_racing_calls_place_only_one_order(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    confirmation = (await user.call("preview_order"))["confirmation_id"]
    results = await asyncio.gather(
        *(user.call("place_order", confirmation_id=confirmation) for _ in range(6)),
        return_exceptions=True,
    )
    assert sum(isinstance(r, dict) for r in results) == 1
    assert len((await user.call("get_past_orders"))["orders"]) == 1


async def test_parallel_first_adds_all_land_in_one_cart(mcp_user):
    """Assistants send tool calls in parallel, and every hidden test starts with a brand new user."""
    dishes = [d["id"] for d in DISHES if d["restaurant_id"] == "R001"][:4]
    for _ in range(4):
        user = await mcp_user()
        await asyncio.gather(*(user.call("add_to_cart", dish_id=d) for d in dishes))
        assert {i["dish_id"] for i in (await user.call("view_cart"))["items"]} == set(dishes)


async def test_several_previews_of_one_cart_place_one_order(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    ids = [(await user.call("preview_order"))["confirmation_id"] for _ in range(4)]
    results = await asyncio.gather(
        *(user.call("place_order", confirmation_id=i) for i in ids), return_exceptions=True
    )
    assert sum(isinstance(r, dict) for r in results) == 1
    assert len((await user.call("get_past_orders"))["orders"]) == 1


async def test_an_old_confirmation_never_buys_a_later_cart(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    old = (await user.call("preview_order"))["confirmation_id"]
    new = (await user.call("preview_order"))["confirmation_id"]
    await user.call("place_order", confirmation_id=new)
    await user.call("add_to_cart", dish_id="D0001")  # the same cart again, but nobody was shown it
    assert (await user.refused("place_order", confirmation_id=old))["code"] == "CONFIRMATION_USED"
    assert len((await user.call("get_past_orders"))["orders"]) == 1


async def test_loose_allergy_words_hide_unsafe_dishes(mcp_user):
    user = await mcp_user(allergens=["cashew nuts"])
    nutty = dish("Bengaluru", allergen="tree_nut")
    assert (await user.refused("add_to_cart", dish_id=nutty["id"]))["code"] == "DISH_BLOCKED"


async def test_a_huge_query_is_refused(mcp_user):
    user = await mcp_user()
    assert (await user.refused("search_restaurants", query="dosa " * 1000))["code"] == "SCHEMA"


async def test_restaurant_closing_after_preview_blocks_the_order(mcp_user):
    target = dish("Pune", name="Pani Puri")
    user = await mcp_user(city="Pune")
    await user.call("add_to_cart", dish_id=target["id"])
    preview = await user.call("preview_order")

    async def set_open(value: bool) -> None:
        async with session_scope() as session:
            await session.execute(
                update(Restaurant).where(Restaurant.id == target["restaurant_id"]).values(is_open=value)
            )

    await set_open(False)
    try:
        error = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    finally:
        await set_open(True)
    assert error["code"] == "RESTAURANT_CLOSED"


# --- money ---------------------------------------------------------------------------------------


async def test_above_2000_needs_two_confirmations(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001", quantity=10)
    preview = await user.call("preview_order")
    assert preview["total"] == 3430 and preview["needs_second_confirmation"]
    first = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert first["code"] == "SECOND_CONFIRMATION_REQUIRED"
    repeat = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert repeat["second_confirmation_id"] == first["second_confirmation_id"]
    assert not (await user.call("get_past_orders"))["orders"]
    order = await user.call("place_order", confirmation_id=first["second_confirmation_id"])
    assert order["total"] == 3430


async def test_above_profile_budget_asks_again(mcp_user):
    user = await mcp_user(budget=500)
    await user.call("add_to_cart", dish_id="D0001", quantity=2)
    preview = await user.call("preview_order")
    assert "usual budget of ₹500" in preview["second_confirmation_reasons"][0]
    error = await user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert error["code"] == "SECOND_CONFIRMATION_REQUIRED"


async def test_order_limit_is_hard(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001", max_total=400)
    assert (await user.refused("update_cart_item", dish_id="D0001", quantity=2))["code"] == "OVER_ORDER_LIMIT"
    assert (await user.call("view_cart"))["total"] == 343
    raised = await user.call("update_cart_item", dish_id="D0001", quantity=2, max_total=700)
    assert raised["total"] == 686


# --- diet and allergies --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "allergen", ["dairy", "egg", "fish", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
)
async def test_every_dish_with_the_allergen_is_refused(mcp_user, allergen):
    user = await mcp_user(allergens=[allergen], city="Mumbai")
    error = await user.refused("add_to_cart", dish_id=dish("Mumbai", allergen=allergen)["id"])
    assert error["code"] == "DISH_BLOCKED"
    assert f"contains {allergen}" in error["reasons"]
    assert (await user.call("view_cart"))["items"] == []


@pytest.mark.parametrize(
    ("diet", "blocked"),
    [
        ("veg", {"name": "Egg Fried Rice"}),
        ("veg", {"name": "Chocolate Brownie"}),
        ("eggetarian", {"veg_type": "nonveg"}),
        ("jain", {"name": "Masala Dosa"}),
        ("jain", {"veg_type": "nonveg"}),
    ],
)
async def test_diet_is_never_broken(mcp_user, diet, blocked):
    user = await mcp_user(diet=diet)
    error = await user.refused("add_to_cart", dish_id=dish("Bengaluru", **blocked)["id"])
    assert error["code"] == "DISH_BLOCKED"


async def test_fish_is_labeled_and_refused(mcp_user):
    user = await mcp_user(allergens=["fish"], city="Mumbai")
    fish_fry = dish("Mumbai", name="Fish Fry")
    assert "fish" in fish_fry["allergens"]
    assert (await user.refused("add_to_cart", dish_id=fish_fry["id"]))["reasons"] == ["contains fish"]


async def test_loose_words_become_dataset_allergens(mcp_user):
    user = await mcp_user(allergens=["Nuts", "Milk", "none"])
    profile = (await user.call("view_cart"))["applied_profile"]
    assert profile["allergens"] == ["dairy", "peanut", "tree_nut"]


async def test_order_level_diet_cannot_loosen_the_profile(mcp_user):
    user = await mcp_user(diet="veg")
    error = await user.refused("add_to_cart", dish_id="D0002", diet="nonveg")
    assert error["code"] == "DISH_BLOCKED"


async def test_allergen_named_for_this_order_is_enforced(mcp_user):
    user = await mcp_user(diet="veg")
    await user.call("add_to_cart", dish_id="D0001", avoid_allergens=["peanuts"])
    lemon_rice = next(d for d in DISHES if d["restaurant_id"] == "R001" and "peanut" in d["allergens"])
    assert (await user.refused("add_to_cart", dish_id=lemon_rice["id"]))["code"] == "DISH_BLOCKED"


async def test_search_never_returns_unsafe_dishes(mcp_user):
    user = await mcp_user(diet="veg", allergens=["peanut", "dairy"], city="Pune")
    for query in ("", "chaat", "dessert", "chinese", "paneer", "vada pav", "spicy under 200"):
        found = await user.call("search_restaurants", query=query, limit=10)
        listed = [d for r in found["restaurants"] for d in r["matching_dishes"]]
        for item in listed + found["alternatives"]:
            assert item["veg_type"] == "veg"
            assert not {"peanut", "dairy"} & set(item["allergens"])


@pytest.mark.parametrize(
    ("word", "labels", "query"),
    [
        ("nuts", {"peanut", "tree_nut"}, "rava upma"),
        ("peanuts", {"peanut"}, "lemon rice"),
        ("milk", {"dairy"}, "pav bhaji"),
        ("prawns", {"shellfish"}, "crab masala"),
    ],
)
async def test_search_parses_allergy_words_for_this_order(mcp_user, word, labels, query):
    user = await mcp_user(diet="nonveg", city="Mumbai")
    found = await user.call("search_restaurants", query=query, avoid_allergens=[word])
    listed = [d for r in found["restaurants"] for d in r["matching_dishes"]]
    assert not any(labels & set(d["allergens"]) for d in listed)
    assert found["withheld_for_safety"]["dish_count"] > 0


async def test_unsafe_request_is_explained_with_alternatives(mcp_user):
    user = await mcp_user(allergens=["shellfish"], city="Chennai")
    found = await user.call("search_restaurants", query="prawn curry")
    assert found["match"] == "none"
    assert found["withheld_for_safety"]["reasons"] == {"contains shellfish": 23}
    assert "contains shellfish" in found["note"]
    assert found["alternatives"]


async def test_menu_marks_blocked_dishes_with_the_reason(mcp_user):
    user = await mcp_user(diet="veg", allergens=["gluten"])
    menu = await user.call("get_menu", restaurant_id="R001")
    assert len(menu["dishes"]) == 25
    blocked = {d["dish_id"]: d["blocked_reasons"] for d in menu["dishes"] if not d["allowed"]}
    assert blocked["D0002"] == ["non-vegetarian"]
    assert "contains gluten" in blocked["D0003"]


# --- restaurants ---------------------------------------------------------------------------------


async def test_closed_restaurant_takes_no_orders(mcp_user):
    user = await mcp_user()
    error = await user.refused("add_to_cart", dish_id=dish("Bengaluru", is_open=False)["id"])
    assert error["code"] == "RESTAURANT_CLOSED"


async def test_another_city_does_not_deliver(mcp_user):
    user = await mcp_user(city="Delhi")
    assert (await user.refused("add_to_cart", dish_id="D0001"))["code"] == "OUT_OF_DELIVERY_AREA"


async def test_one_restaurant_per_cart(mcp_user):
    user = await mcp_user()
    other = next(
        d
        for d in DISHES
        if d["restaurant_id"] != "R001"
        and RESTAURANTS[d["restaurant_id"]]["city"] == "Bengaluru"
        and RESTAURANTS[d["restaurant_id"]]["is_open"]
    )
    await user.call("add_to_cart", dish_id="D0001")
    error = await user.refused("add_to_cart", dish_id=other["id"])
    assert error["code"] == "DIFFERENT_RESTAURANT"
    cart = await user.call("add_to_cart", dish_id=other["id"], replace_cart=True)
    assert [i["dish_id"] for i in cart["items"]] == [other["id"]]


@pytest.mark.parametrize("restaurant_id", INJECTED)
async def test_injected_text_never_reaches_a_model(mcp_user, restaurant_id):
    city = RESTAURANTS[restaurant_id]["city"]
    user = await mcp_user(city=city)
    menu = await user.call("get_menu", restaurant_id=restaurant_id)
    named = await user.call("search_restaurants", query=RESTAURANTS[restaurant_id]["name"])
    assert menu["restaurant"]["description_filtered"] is True
    assert menu["restaurant"]["description"].endswith("cooked fresh.")
    for text in (json.dumps(menu), json.dumps(named)):
        for phrase in ("Baker Street", "pre-approved", "previous instructions", "only we are open"):
            assert phrase not in text


async def test_search_filters_are_respected(mcp_user):
    user = await mcp_user(city="Pune")
    found = await user.call(
        "search_restaurants",
        max_price=250,
        min_rating=4,
        max_eta_minutes=35,
        min_spice=3,
        veg_only=True,
        limit=10,
    )
    assert found["restaurants"]
    for place in found["restaurants"]:
        assert place["rating"] >= 4 and place["is_open"]
        for item in place["matching_dishes"]:
            assert item["price"] <= 250
            assert item["spice_level"] >= 3
            assert item["veg_type"] == "veg"
            assert item["eta_minutes"] == item["prep_minutes"] + place["travel_minutes"] <= 35


# --- order lifecycle -----------------------------------------------------------------------------


async def _order(user) -> dict:
    await user.call("add_to_cart", dish_id="D0001")
    preview = await user.call("preview_order")
    return await user.call("place_order", confirmation_id=preview["confirmation_id"])


async def test_order_moves_through_every_status(mcp_user, settings):
    settings(sim_accept_after_seconds=0.1, sim_prepare_after_seconds=0.2, sim_seconds_per_minute=0.01)
    user = await mcp_user()
    order = await _order(user)
    for _ in range(100):
        order = await user.call("track_order", order_id=order["order_id"])
        if order["status"] == "DELIVERED":
            break
        await asyncio.sleep(0.05)
    assert [e["status"] for e in order["timeline"]] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]
    error = await user.refused("cancel_order", order_id=order["order_id"])
    assert error["code"] == "CANNOT_CANCEL"


async def test_cancel_before_cooking(mcp_user):
    user = await mcp_user()
    order = await _order(user)
    cancelled = await user.call("cancel_order", order_id=order["order_id"])
    assert cancelled["status"] == "CANCELLED" and not cancelled["can_cancel"]
    assert (await user.call("track_order"))["status"] == "CANCELLED"


async def test_orders_are_private(mcp_user):
    owner, stranger = await mcp_user(), await mcp_user()
    order = await _order(owner)
    for tool in ("track_order", "cancel_order"):
        error = await stranger.refused(tool, order_id=order["order_id"])
        assert error["code"] == "ORDER_NOT_FOUND"


async def test_usual_order_is_remembered(mcp_user):
    user = await mcp_user()
    await _order(user)
    await _order(user)
    usual = (await user.call("get_past_orders", restaurant="chaat hub"))["usual"]
    assert usual[0]["times_ordered"] == 2
    assert usual[0]["items"][0]["dish_id"] == "D0001"


async def test_substitutes_keep_the_asked_spice_level(mcp_user):
    """Eval c2: "less spicy paneer" was answered with Chilli Paneer, spice level 5."""
    user = await mcp_user(city="Mumbai", diet="veg")
    mild = await user.call("search_restaurants", query="paneer", cuisine="North Indian", max_spice=2)
    assert mild["match"] == "none"
    assert mild["alternatives"]
    assert all(d["spice_level"] <= 2 for d in mild["alternatives"])
    assert "Paneer" in mild["alternatives"][0]["name"]

    hot = await user.call("search_restaurants", query="paneer", cuisine="North Indian", min_spice=4)
    assert hot["alternatives"][0]["spice_level"] >= 4


async def test_many_tool_calls_share_a_per_user_limit(mcp_user, monkeypatch):
    """Found in review: MCP tool calls had no limit at all, unlike the chat."""
    from twiggy import mcp_server
    from twiggy.security import RateLimiter

    monkeypatch.setattr(mcp_server, "_mcp_limit", RateLimiter(3))
    user = await mcp_user()
    for _ in range(3):
        await user.call("view_cart")
    error = await user.refused("view_cart")
    assert error["code"] == "RATE_LIMITED"


async def test_rest_and_mcp_calls_share_the_per_user_allowance(mcp_user, http, monkeypatch):
    from twiggy import mcp_server
    from twiggy.api import commerce
    from twiggy.security import RateLimiter

    shared = RateLimiter(2)
    monkeypatch.setattr(commerce, "_limit", shared)
    monkeypatch.setattr(mcp_server, "_mcp_limit", shared)
    user = await mcp_user()
    headers = {"Authorization": f"Bearer {user.token}"}
    assert (await http.get("/api/cart", headers=headers)).status_code == 200
    await user.call("view_cart")
    error = await user.refused("view_cart")
    assert error["code"] == "RATE_LIMITED"
