"""REST face of the commerce backend. Thin: every rule lives in `twiggy.domain`."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from twiggy import service
from twiggy.api.deps import CurrentUser
from twiggy.db import SessionLocal
from twiggy.domain import schemas
from twiggy.domain.catalog import SearchFilters, SortBy
from twiggy.domain.suggestions import weather_in
from twiggy.events import check_stream_limit, release_stream_limit, subscribe
from twiggy.security import api_limit

# One shared limit for the commerce routes and the MCP tools, per user and per minute.
_limit = api_limit


async def _throttle(user: CurrentUser) -> None:
    """One shared limit for every logged-in commerce call, per user."""
    _limit.check(user.id)


router = APIRouter(prefix="/api", tags=["commerce"], dependencies=[Depends(_throttle)])
public_router = APIRouter(prefix="/api", tags=["commerce"])


class AddItem(BaseModel):
    dish_id: str = Field(max_length=40)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class SetQuantity(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PlaceOrder(BaseModel):
    confirmation_id: str = Field(max_length=100)


@router.get("/restaurants")
async def search_restaurants(
    user: CurrentUser,
    q: Annotated[str, Query(max_length=300)] = "",
    cuisine: Annotated[str | None, Query(max_length=40)] = None,
    veg_only: bool = False,
    max_price: Annotated[int | None, Query(ge=1)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta_minutes: Annotated[int | None, Query(ge=1)] = None,
    min_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    max_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    include_closed: bool = False,
    sort_by: SortBy = "best",
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> schemas.SearchResult:
    return await service.search(
        user.id,
        SearchFilters(
            query=q,
            cuisine=cuisine,
            veg_only=veg_only,
            max_price=max_price,
            min_rating=min_rating,
            max_eta_minutes=max_eta_minutes,
            min_spice=min_spice,
            max_spice=max_spice,
            include_closed=include_closed,
            sort_by=sort_by,
            limit=limit,
        ),
    )


@router.get("/restaurants/{restaurant_id}/menu")
async def menu(restaurant_id: str, user: CurrentUser) -> schemas.MenuResult:
    return await service.menu(user.id, restaurant_id)


@router.get("/cart")
async def view_cart(user: CurrentUser) -> schemas.CartResult:
    return await service.view_cart(user.id)


@router.post("/cart/items")
async def add_item(body: AddItem, user: CurrentUser) -> schemas.CartResult:
    return await service.add(user.id, body.dish_id, body.quantity, replace_cart=body.replace_cart)


@router.put("/cart/items/{dish_id}")
async def set_quantity(dish_id: str, body: SetQuantity, user: CurrentUser) -> schemas.CartResult:
    return await service.set_quantity(user.id, dish_id, body.quantity)


@router.delete("/cart")
async def clear_cart(user: CurrentUser) -> schemas.CartResult:
    return await service.clear_cart(user.id)


@router.post("/orders/preview")
async def preview_order(user: CurrentUser) -> schemas.PreviewResult:
    return await service.preview(user.id)


@router.post("/orders", status_code=201)
async def place_order(body: PlaceOrder, user: CurrentUser) -> schemas.OrderResult:
    return await service.place(user.id, body.confirmation_id)


@router.get("/orders")
async def list_orders(
    user: CurrentUser, limit: Annotated[int, Query(ge=1, le=50)] = 10
) -> schemas.PastOrdersResult:
    return await service.past_orders(user.id, limit=limit)


@router.get("/orders/{order_id}")
async def track_order(order_id: str, user: CurrentUser) -> schemas.OrderResult:
    return await service.track(user.id, order_id)


@router.post("/orders/{order_id}/cancel")
async def cancel_order(order_id: str, user: CurrentUser) -> schemas.OrderResult:
    return await service.cancel(user.id, order_id)


def sse(kind: str, data: object) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/suggestions")
async def suggestions(user: CurrentUser) -> schemas.SuggestionsResult:
    """Ideas for this moment: past orders, time of day and weather. Always safe for the profile."""
    weather = await weather_in(user.city)
    return await service.suggestions(user.id, weather)


@router.get("/events")
async def events(user: CurrentUser) -> StreamingResponse:
    """Server-sent events: live order status and cart changes for the logged-in user."""
    check_stream_limit(user.id)

    async def stream() -> AsyncIterator[str]:
        try:
            with subscribe(user.id) as queue:
                yield "retry: 2000\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except TimeoutError:
                        yield ": keep-alive\n\n"  # stops proxies from closing an idle stream
                    else:
                        yield sse(event["type"], event["data"])
        finally:
            release_stream_limit(user.id)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@public_router.api_route("/health", methods=["GET", "HEAD"])
async def health() -> dict[str, str]:
    """The process is up. No database call, so uptime checks do not keep a free database awake."""
    return {"status": "ok"}


@public_router.get("/ready")
async def ready() -> dict[str, str]:
    """The database answers too."""
    async with SessionLocal() as session:
        await session.execute(text("SELECT 1"))
    return {"status": "ok"}
