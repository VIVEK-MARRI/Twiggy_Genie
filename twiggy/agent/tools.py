"""Genie's side of the MCP connection. It is an ordinary client: same endpoint, token and tools."""

import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from twiggy.config import get_settings

# The model never sees place_order. Code calls it, and only after a plain yes from the user.
HIDDEN_FROM_MODEL = frozenset({"place_order"})
_tool_schemas: list[dict[str, Any]] = []


@dataclass
class ToolResult:
    ok: bool
    data: dict[str, Any]  # structured output, or the error object
    milliseconds: int

    @property
    def error_code(self) -> str | None:
        return None if self.ok else str(self.data.get("code", "ERROR"))


class TwiggyTools:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        result = await self._client.call_tool(name, arguments)
        elapsed = round((time.perf_counter() - started) * 1000)
        if not result.is_error:
            return ToolResult(True, result.structured_content or {}, elapsed)
        text = "".join(getattr(block, "text", "") for block in result.content)
        try:
            error = json.loads(text)["error"]
        except (json.JSONDecodeError, KeyError, TypeError):
            error = {"code": "BAD_ARGUMENTS", "message": text[:400]}
        return ToolResult(False, error, elapsed)

    async def schemas(self) -> list[dict[str, Any]]:
        """MCP tool list in OpenAI function format. Tools are fixed, so one fetch is enough."""
        if not _tool_schemas:
            listed = await self._client.list_tools()
            _tool_schemas.extend(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description or "",
                        "parameters": _plain(tool.input_schema),
                    },
                }
                for tool in listed.tools
                if tool.name not in HIDDEN_FROM_MODEL
            )
        return _tool_schemas


def _plain(schema: Any) -> Any:
    """Drop titles and `anyOf: [X, null]`, which several providers reject or misread."""
    if isinstance(schema, list):
        return [_plain(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    options = [s for s in schema.get("anyOf", []) if s.get("type") != "null"]
    if len(options) == 1:
        schema = {k: v for k, v in schema.items() if k not in ("anyOf", "default")} | options[0]
    return {
        k: ({name: _plain(s) for name, s in v.items()} if k == "properties" else _plain(v))
        for k, v in schema.items()
        if k not in ("title", "$schema")
    }


@asynccontextmanager
async def connect(token: str) -> AsyncIterator[TwiggyTools]:
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=30) as http,
        Client(streamable_http_client(get_settings().mcp_endpoint, http_client=http)) as client,
    ):
        yield TwiggyTools(client)


_DISH_FIELDS = ("dish_id", "name", "price", "veg_type", "spice_level", "rating", "eta_minutes", "allergens")


def _dish(dish: dict[str, Any], *, with_restaurant: bool = False) -> dict[str, Any]:
    fields = _DISH_FIELDS + (("restaurant_id", "restaurant_name") if with_restaurant else ())
    return {f: dish[f] for f in fields if dish.get(f) not in (None, [])}


def for_model(name: str, result: ToolResult) -> str:
    """The parts of a result the model needs, to keep prompts short. The web app gets everything."""
    data = result.data
    if not result.ok:
        return json.dumps({"error": data}, ensure_ascii=False)
    if name == "search_restaurants":
        data = {
            "match": data["match"],
            "note": data["note"],
            "restaurants": [
                {
                    "restaurant_id": r["restaurant_id"],
                    "name": r["name"],
                    "cuisine": r["cuisine"],
                    "rating": r["rating"],
                    "is_open": r["is_open"],
                    "dishes": [_dish(d) for d in r["matching_dishes"]],
                }
                for r in data["restaurants"]
            ],
            "alternatives": [_dish(d, with_restaurant=True) for d in data["alternatives"]],
            "similar_restaurant_names": data["similar_restaurant_names"],
        }
    elif name == "get_menu":
        data = {
            "restaurant": {k: data["restaurant"][k] for k in ("restaurant_id", "name", "is_open")},
            "dishes": [_dish(d) for d in data["dishes"]],
        }
    elif name in ("view_cart", "add_to_cart", "update_cart_item"):
        data = {k: v for k, v in data.items() if k != "applied_profile"}
    elif name == "preview_order":
        # The confirmation id stays out of the prompt: the model has no use for it.
        data = {k: v for k, v in data.items() if k not in ("confirmation_id", "next_step", "expires_at")}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
