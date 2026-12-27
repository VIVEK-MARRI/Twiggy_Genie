"""Use cases shared by the REST API and the MCP server.

Each function runs one transaction for one user and tells that user's open tabs what changed, so an
order placed from Claude Desktop shows up live in the web app.
"""

import asyncio
from collections.abc import Sequence
from typing import Any
from weakref import WeakValueDictionary

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import session_scope
from twiggy.domain import cart as carts
from twiggy.domain import catalog, groups, orders, schemas
from twiggy.domain.policy import Restrictions
from twiggy.domain.suggestions import Weather, suggest
from twiggy.events import publish
from twiggy.models import Order, User

_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


# Set when there may be an unfinished order. The simulator sleeps otherwise, so a free database can too.
orders_active = asyncio.Event()
orders_active.set()  # orders from before a restart


def cart_lock(user_id: str) -> asyncio.Lock:
    """One cart or order change at a time per user. Postgres also locks the cart row; SQLite cannot."""
    return _locks.setdefault(user_id, asyncio.Lock())


async def _user(session: Any, user_id: str) -> User:
    user: User = await session.get_one(User, user_id)
    return user


def _publish_cart(user_id: str, result: schemas.CartResult) -> None:
    publish(user_id, "cart", result.model_dump(mode="json"))


def _publish_order(user_id: str, result: schemas.OrderResult) -> None:
    publish(user_id, "order", result.model_dump(mode="json"))


async def search(user_id: str, filters: catalog.SearchFilters) -> schemas.SearchResult:
    async with session_scope() as session:
        return await catalog.search_restaurants(session, await _user(session, user_id), filters)


async def menu(
    user_id: str,
    restaurant_id: str,
    *,
    query: str = "",
    max_price: int | None = None,
    max_spice: int | None = None,
    allowed_only: bool = False,
) -> schemas.MenuResult:
    async with session_scope() as session:
        return await catalog.get_menu(
            session,
            await _user(session, user_id),
            restaurant_id,
            query=query,
            max_price=max_price,
            max_spice=max_spice,
            allowed_only=allowed_only,
        )


async def add(
    user_id: str,
    dish_id: str,
    quantity: int = 1,
    *,
    avoid_allergens: Sequence[str] = (),
    diet: str | None = None,
    max_total: int | None = None,
    replace_cart: bool = False,
    added_by: str = "",
    guest: Restrictions | None = None,
) -> schemas.CartResult:
    async with cart_lock(user_id), session_scope() as session:
        user = await _user(session, user_id)
        cart = await carts.add_to_cart(
            session,
            user,
            dish_id,
            quantity,
            avoid_allergens=avoid_allergens,
            diet=diet,
            max_total=max_total,
            replace_cart=replace_cart,
            added_by=added_by,
            guest=guest,
        )
        result = await carts.describe_cart(session, user, cart)
    _publish_cart(user_id, result)
    return result


async def set_quantity(
    user_id: str, dish_id: str, quantity: int, *, max_total: int | None = None
) -> schemas.CartResult:
    async with cart_lock(user_id), session_scope() as session:
        user = await _user(session, user_id)
        cart = await carts.set_quantity(session, user, dish_id, quantity, max_total=max_total)
        result = await carts.describe_cart(session, user, cart)
    _publish_cart(user_id, result)
    return result


async def view_cart(user_id: str) -> schemas.CartResult:
    async with cart_lock(user_id), session_scope() as session:
        user = await _user(session, user_id)
        return await carts.describe_cart(session, user, await carts.get_cart(session, user))


async def clear_cart(user_id: str) -> schemas.CartResult:
    async with cart_lock(user_id), session_scope() as session:
        user = await _user(session, user_id)
        cart = await carts.get_cart(session, user)
        carts.reset_cart(cart)
        await session.flush()
        result = await carts.describe_cart(session, user, cart)
    _publish_cart(user_id, result)
    return result


async def apply_chat_limits(
    user_id: str, *, avoid_allergens: Sequence[str] = (), diet: str | None = None
) -> list[tuple[str, list[str]]]:
    """Save diet/allergies said in chat on the cart and take out every dish they forbid."""
    async with cart_lock(user_id), session_scope() as session:
        user = await _user(session, user_id)
        cart, removed = await carts.apply_chat_limits(
            session, user, avoid_allergens=avoid_allergens, diet=diet
        )
        result = await carts.describe_cart(session, user, cart)
    _publish_cart(user_id, result)
    return removed


async def preview(user_id: str) -> schemas.PreviewResult:
    async with cart_lock(user_id), session_scope() as session:
        return await orders.preview_order(session, await _user(session, user_id))


async def place(user_id: str, confirmation_id: str) -> schemas.OrderResult:
    async with cart_lock(user_id), session_scope() as session:
        user = await _user(session, user_id)
        order = await orders.place_order(session, user, confirmation_id)
        await groups.close(session, user_id)
        result = orders.describe_order(order)
        cart = await carts.describe_cart(session, user, await carts.get_cart(session, user))
    orders_active.set()
    _publish_order(user_id, result)
    _publish_cart(user_id, cart)
    return result


def _moved_orders(session: AsyncSession) -> list[schemas.OrderResult]:
    """Orders a read has just moved on. The simulator will not see them as news any more."""
    return [orders.describe_order(order) for order in session.info.pop("moved_orders", [])]


async def track(user_id: str, order_id: str | None = None) -> schemas.OrderResult:
    async with session_scope() as session:
        order = await orders.get_order(session, await _user(session, user_id), order_id)
        result, moved = orders.describe_order(order), _moved_orders(session)
    for news in moved:
        _publish_order(user_id, news)
    return result


async def cancel(user_id: str, order_id: str) -> schemas.OrderResult:
    async with cart_lock(user_id), session_scope() as session:
        order = await orders.cancel_order(session, await _user(session, user_id), order_id)
        result = orders.describe_order(order)
    _publish_order(user_id, result)
    return result


async def past_orders(user_id: str, restaurant: str = "", limit: int = 10) -> schemas.PastOrdersResult:
    async with session_scope() as session:
        result = await orders.past_orders(session, await _user(session, user_id), restaurant, limit)
        moved = _moved_orders(session)
    for news in moved:
        _publish_order(user_id, news)
    return result


async def suggestions(user_id: str, weather: Weather | None) -> schemas.SuggestionsResult:
    async with session_scope() as session:
        return await suggest(session, await _user(session, user_id), weather)


async def tick() -> bool:
    """One simulator step: advance every order that is due and push the news. False when none is left."""
    async with session_scope() as session:
        unfinished = (await session.scalars(select(Order).where(Order.status.not_in(orders.FINISHED)))).all()
        moved = [
            (order.user_id, orders.describe_order(order))
            for order in unfinished
            if await orders.advance(session, order)
        ]
        left = any(order.status not in orders.FINISHED for order in unfinished)
    for user_id, result in moved:
        _publish_order(user_id, result)
    return left
