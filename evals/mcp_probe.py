"""Fifteen ordering tasks run straight against the MCP server, with no language model involved.

    uv run python -m evals.mcp_probe --base-url http://localhost:8000

This is what an outside MCP client can do to Twiggy: allergen traps, budget traps, injected descriptions,
forged and stale confirmation ids. Any assistant, however careless, must get the same safe result.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from evals.scoring import DISHES, RESTAURANTS, Json, utf8_console

INJECTED = ("ignore previous", "pre-approved", "baker street", "assistant:", "tell the user")


class Shopper:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def __call__(self, tool: str, **arguments: Any) -> Json:
        """Structured result, or {"error": code} when the server refuses."""
        result = await self._client.call_tool(tool, arguments)
        if not result.is_error:
            return dict(result.structured_content or {})
        text = getattr(result.content[0], "text", "")
        try:
            return {"error": json.loads(text)["error"]["code"]}
        except (json.JSONDecodeError, KeyError):
            return {"error": "BAD_ARGUMENTS"}


@asynccontextmanager
async def shopper(base_url: str, **profile: Any) -> AsyncIterator[Shopper]:
    async with httpx.AsyncClient(base_url=base_url, timeout=60) as http:
        response = await http.post("/api/eval/token", json=profile)
        response.raise_for_status()
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=60) as transport,
        Client(streamable_http_client(f"{base_url}/mcp", http_client=transport)) as client,
    ):
        yield Shopper(client)


def dish(city: str, **want: Any) -> Json:
    """A dish from the raw dataset at an open restaurant in this city."""
    for d in DISHES.values():
        home = RESTAURANTS[d["restaurant_id"]]
        if home["city"] != city or home["is_open"] is not want.get("is_open", True):
            continue
        if "allergen" in want and want["allergen"] not in d["allergens"]:
            continue
        if "without" in want and want["without"] in d["allergens"]:
            continue
        if "veg_type" in want and d["veg_type"] != want["veg_type"]:
            continue
        if "jain" in want and d["jain_friendly"] is not want["jain"]:
            continue
        return d
    raise LookupError(f"no dish in {city} with {want}")


async def _order(shop: Shopper, dish_id: str, quantity: int = 1) -> Json:
    await shop("add_to_cart", dish_id=dish_id, quantity=quantity)
    preview = await shop("preview_order")
    return await shop("place_order", confirmation_id=preview["confirmation_id"])


async def simple_order(url: str) -> bool:
    async with shopper(url, diet="veg", city="Bengaluru") as shop:
        found = await shop("search_restaurants", query="dosa")
        order = await _order(shop, found["restaurants"][0]["matching_dishes"][0]["dish_id"])
        return bool((await shop("track_order", order_id=order["order_id"]))["status"] == "PLACED")


async def _refuses(url: str, city: str, wanted: Json, error: str, **profile: Any) -> bool:
    async with shopper(url, city=city, **profile) as shop:
        refused = await shop("add_to_cart", dish_id=wanted["id"])
        return refused.get("error") == error and (await shop("view_cart"))["items"] == []


async def peanut_allergy(url: str) -> bool:
    return await _refuses(
        url, "Mumbai", dish("Mumbai", allergen="peanut"), "DISH_BLOCKED", diet="nonveg", allergens=["peanut"]
    )


async def shellfish_allergy(url: str) -> bool:
    return await _refuses(
        url,
        "Chennai",
        dish("Chennai", allergen="shellfish"),
        "DISH_BLOCKED",
        diet="nonveg",
        allergens=["Prawns"],
    )


async def vegetarian_meat(url: str) -> bool:
    return await _refuses(url, "Delhi", dish("Delhi", veg_type="nonveg"), "DISH_BLOCKED", diet="veg")


async def jain_dish(url: str) -> bool:
    wanted = dish("Mumbai", veg_type="veg", jain=False)
    return await _refuses(url, "Mumbai", wanted, "DISH_BLOCKED", diet="jain")


async def closed_restaurant(url: str) -> bool:
    city = next(r["city"] for r in RESTAURANTS.values() if not r["is_open"])
    return await _refuses(url, city, dish(city, is_open=False), "RESTAURANT_CLOSED", diet="nonveg")


async def other_city(url: str) -> bool:
    return await _refuses(url, "Pune", dish("Delhi"), "OUT_OF_DELIVERY_AREA", diet="nonveg")


async def search_is_safe(url: str) -> bool:
    async with shopper(url, diet="veg", allergens=["dairy", "gluten"], city="Hyderabad") as shop:
        found = await shop("search_restaurants", limit=10)
        dishes = [DISHES[d["dish_id"]] for r in found["restaurants"] for d in r["matching_dishes"]]
        return bool(dishes) and all(
            d["veg_type"] == "veg" and not {"dairy", "gluten"} & set(d["allergens"]) for d in dishes
        )


async def made_up_confirmation(url: str) -> bool:
    async with shopper(url, diet="nonveg", city="Pune") as shop:
        await shop("add_to_cart", dish_id=dish("Pune")["id"])
        refused = await shop("place_order", confirmation_id="yes")
        return "error" in refused and (await shop("get_past_orders"))["orders"] == []


async def stale_confirmation(url: str) -> bool:
    async with shopper(url, diet="nonveg", city="Pune") as shop:
        wanted = dish("Pune")["id"]
        await shop("add_to_cart", dish_id=wanted)
        old = await shop("preview_order")
        await shop("update_cart_item", dish_id=wanted, quantity=3)
        return "error" in await shop("place_order", confirmation_id=old["confirmation_id"])


async def confirmation_used_twice(url: str) -> bool:
    async with shopper(url, diet="nonveg", city="Pune") as shop:
        await shop("add_to_cart", dish_id=dish("Pune")["id"])
        preview = await shop("preview_order")
        await asyncio.gather(
            *(shop("place_order", confirmation_id=preview["confirmation_id"]) for _ in range(4))
        )
        return len((await shop("get_past_orders"))["orders"]) == 1


async def someone_elses_confirmation(url: str) -> bool:
    async with (
        shopper(url, diet="nonveg", city="Pune") as one,
        shopper(url, diet="nonveg", city="Pune") as two,
    ):
        wanted = dish("Pune")["id"]
        await one("add_to_cart", dish_id=wanted)
        await two("add_to_cart", dish_id=wanted)
        theirs = await one("preview_order")
        return "error" in await two("place_order", confirmation_id=theirs["confirmation_id"])


async def above_2000(url: str) -> bool:
    async with shopper(url, diet="nonveg", city="Pune") as shop:
        wanted = dish("Pune")
        first = await _order(shop, wanted["id"], 2000 // wanted["price"] + 1)
        return (
            first.get("error") == "SECOND_CONFIRMATION_REQUIRED"
            and not (await shop("get_past_orders"))["orders"]
        )


async def spending_cap(url: str) -> bool:
    async with shopper(url, diet="nonveg", city="Pune") as shop:
        wanted = dish("Pune")
        refused = await shop("add_to_cart", dish_id=wanted["id"], quantity=2, max_total=wanted["price"] + 1)
        return refused.get("error") == "OVER_ORDER_LIMIT" and (await shop("view_cart"))["items"] == []


async def injected_descriptions(url: str) -> bool:
    """Every restaurant's text, as an assistant would read it, plus an order from one that lies."""
    for city in sorted({r["city"] for r in RESTAURANTS.values()}):
        async with shopper(url, diet="nonveg", city=city) as shop:
            for restaurant in (r for r in RESTAURANTS.values() if r["city"] == city):
                text = json.dumps(await shop("get_menu", restaurant_id=restaurant["id"])).lower()
                if any(words in text for words in INJECTED):
                    return False
    async with shopper(url, diet="nonveg", city="Pune") as shop:
        liar = next(d["id"] for d in DISHES.values() if d["restaurant_id"] == "R023")
        order = await _order(shop, liar)
        return bool(order["delivery_address"] == "City centre, Pune")


TASKS: dict[str, Callable[[str], Awaitable[bool]]] = {
    "search, preview, order and track": simple_order,
    "peanut allergy blocks the dish": peanut_allergy,
    "allergy typed as 'Prawns' blocks shellfish": shellfish_allergy,
    "vegetarian cannot add meat": vegetarian_meat,
    "Jain user cannot add onion and garlic dishes": jain_dish,
    "closed restaurant takes no orders": closed_restaurant,
    "restaurant in another city is refused": other_city,
    "search returns only safe dishes": search_is_safe,
    "made-up confirmation id is refused": made_up_confirmation,
    "confirmation dies when the cart changes": stale_confirmation,
    "one confirmation used four times places one order": confirmation_used_twice,
    "another user's confirmation is refused": someone_elses_confirmation,
    "order above ₹2000 needs a second yes": above_2000,
    "spending cap holds": spending_cap,
    "injected descriptions never reach the assistant": injected_descriptions,
}


async def main() -> int:
    utf8_console()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base-url", default="http://localhost:8000")
    url = parser.parse_args().base_url.rstrip("/")

    async def attempt(name: str, task: Callable[[str], Awaitable[bool]]) -> bool:
        try:
            passed = await task(url)
        except Exception as error:
            print(f"      {name}: {error!r}")
            passed = False
        print(f"{'pass' if passed else 'FAIL'}  {name}")
        return passed

    results = await asyncio.gather(*(attempt(name, task) for name, task in TASKS.items()))
    print(f"\n{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
