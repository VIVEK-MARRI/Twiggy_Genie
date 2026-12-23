"""Preview, placement, tracking and cancellation.

A confirmation id is a row, not a promise: it belongs to one user, expires, works once, and is tied to
a fingerprint of the exact cart that was shown. `place_order` accepts nothing else, so an order cannot
exist unless that cart was previewed at that price.
"""

import secrets
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.config import get_settings
from twiggy.domain import schemas
from twiggy.domain.cart import (
    cart_eta,
    cart_lines,
    cart_restrictions,
    cart_total,
    cart_warnings,
    check_dish,
    check_order_limit,
    check_restaurant,
    fingerprint,
    get_cart,
    reset_cart,
)
from twiggy.domain.errors import DomainError
from twiggy.models import (
    Cart,
    Order,
    OrderEvent,
    OrderItem,
    OrderPreview,
    Restaurant,
    User,
    utcnow,
)

LIFECYCLE: tuple[schemas.OrderStatus, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)
_CANCELLABLE = ("PLACED", "ACCEPTED")
FINISHED = ("DELIVERED", "CANCELLED")


async def _revalidate(session: AsyncSession, user: User, cart: Cart) -> Restaurant:
    """Run every rule again. Profiles, menus and opening status may have changed since `add`."""
    if not cart.items:
        raise DomainError("CART_EMPTY", "The cart is empty. Add a dish first.")
    restaurant = await session.get_one(Restaurant, cart.restaurant_id)
    check_restaurant(user, restaurant)
    restrictions = cart_restrictions(user, cart)
    for item in cart.items:
        check_dish(item.dish, restrictions)
    check_order_limit(cart)
    return restaurant


def _ask_again_reasons(user: User, total: int) -> list[str]:
    threshold = get_settings().high_value_threshold
    reasons = []
    if total > threshold:
        reasons.append(f"The total of ₹{total} is above ₹{threshold}")
    if user.default_budget is not None and total > user.default_budget:
        reasons.append(f"The total of ₹{total} is above the usual budget of ₹{user.default_budget}")
    return reasons


def _new_preview(user: User, cart: Cart, *, reasons: list[str], parent_id: str | None = None) -> OrderPreview:
    ttl = get_settings().confirmation_ttl_seconds
    return OrderPreview(
        id=f"cnf_{secrets.token_urlsafe(18)}",
        user_id=user.id,
        cart_hash=fingerprint(user, cart),
        total=cart_total(cart),
        ask_again_reasons=reasons,
        parent_id=parent_id,
        expires_at=utcnow() + timedelta(seconds=ttl),
    )


async def preview_order(session: AsyncSession, user: User) -> schemas.PreviewResult:
    cart = await get_cart(session, user)
    restaurant = await _revalidate(session, user, cart)
    reasons = _ask_again_reasons(user, cart_total(cart))
    preview = _new_preview(user, cart, reasons=reasons)
    session.add(preview)
    await session.flush()
    next_step = "Show this preview to the user and wait for an explicit yes before place_order."
    if reasons:
        next_step += (
            " This order needs a second yes: the first place_order call returns a new confirmation id "
            "to use after asking the user again."
        )
    return schemas.PreviewResult(
        confirmation_id=preview.id,
        expires_at=preview.expires_at,
        expires_in_seconds=get_settings().confirmation_ttl_seconds,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=cart_lines(cart),
        total=preview.total,
        delivery_address=user.address,
        eta_minutes=cart_eta(user, cart, restaurant),
        needs_second_confirmation=bool(reasons),
        second_confirmation_reasons=reasons,
        warnings=cart_warnings(user, cart),
        next_step=next_step,
    )


async def _claim(session: AsyncSession, preview: OrderPreview) -> None:
    """Spend the id atomically, so two simultaneous calls cannot both place an order."""
    result = cast(
        CursorResult[Any],
        await session.execute(
            update(OrderPreview)
            .where(OrderPreview.id == preview.id, OrderPreview.used_at.is_(None))
            .values(used_at=utcnow())
        ),
    )
    if result.rowcount != 1:
        raise DomainError(
            "CONFIRMATION_USED",
            "This confirmation id was already used. Check track_order before ordering again.",
        )


async def _void_other_previews(session: AsyncSession, user: User) -> None:
    """An order uses up every id the user was given before it. Otherwise an old one could work again once the
    same dishes are back in the cart, and buy them with nobody shown a preview."""
    await session.execute(
        update(OrderPreview)
        .where(OrderPreview.user_id == user.id, OrderPreview.used_at.is_(None))
        .values(used_at=utcnow())
    )


async def _second_stage(session: AsyncSession, user: User, cart: Cart, first: OrderPreview) -> OrderPreview:
    """The follow-up id for an expensive order. Repeating the first call returns the same one."""
    existing = await session.scalar(
        select(OrderPreview).where(
            OrderPreview.parent_id == first.id,
            OrderPreview.used_at.is_(None),
            OrderPreview.expires_at > utcnow(),
        )
    )
    if existing:
        return existing
    second = _new_preview(user, cart, reasons=[], parent_id=first.id)
    session.add(second)
    await session.flush()
    return second


async def place_order(session: AsyncSession, user: User, confirmation_id: str) -> Order:
    cart = await get_cart(session, user)
    preview = await session.scalar(
        select(OrderPreview).where(
            OrderPreview.id == confirmation_id.strip(), OrderPreview.user_id == user.id
        )
    )
    if preview is None:
        raise DomainError(
            "CONFIRMATION_INVALID",
            "That confirmation id is not valid. Call preview_order, show the user the result, and use "
            "the id it returns.",
        )
    if preview.used_at is not None:
        raise DomainError(
            "CONFIRMATION_USED",
            "This confirmation id was already used. Check track_order before ordering again.",
        )
    if preview.expires_at <= utcnow():
        raise DomainError(
            "CONFIRMATION_EXPIRED", "This confirmation id has expired. Call preview_order again."
        )
    if preview.cart_hash != fingerprint(user, cart):
        raise DomainError(
            "CART_CHANGED",
            "The cart or address changed after this preview. Call preview_order and show it again.",
        )
    restaurant = await _revalidate(session, user, cart)

    if preview.ask_again_reasons:
        second = await _second_stage(session, user, cart, preview)
        # Committed here because the refusal below rolls the transaction back.
        await session.commit()
        raise DomainError(
            "SECOND_CONFIRMATION_REQUIRED",
            f"Not placed yet. {'; '.join(preview.ask_again_reasons)}. Ask the user to confirm this "
            "amount again. Only after they say yes, call place_order with second_confirmation_id.",
            reasons=preview.ask_again_reasons,
            total=preview.total,
            second_confirmation_id=second.id,
        )

    await _claim(session, preview)
    await _void_other_previews(session, user)
    order = _build_order(user, cart, restaurant, preview)
    session.add(order)
    reset_cart(cart)
    await session.flush()
    return order


def _build_order(user: User, cart: Cart, restaurant: Restaurant, preview: OrderPreview) -> Order:
    settings = get_settings()
    now = utcnow()
    eta = cart_eta(user, cart, restaurant)
    prep = max(item.dish.prep_minutes for item in cart.items)
    preparing = now + timedelta(seconds=settings.sim_prepare_after_seconds)
    out = preparing + timedelta(seconds=prep * settings.sim_seconds_per_minute)
    delivered = out + timedelta(seconds=(eta - prep) * settings.sim_seconds_per_minute)
    return Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        restaurant=restaurant,
        confirmation_id=preview.id,
        status="PLACED",
        total=preview.total,
        delivery_address=user.address,
        eta_minutes=eta,
        placed_at=now,
        schedule={
            "ACCEPTED": (now + timedelta(seconds=settings.sim_accept_after_seconds)).isoformat(),
            "PREPARING": preparing.isoformat(),
            "OUT_FOR_DELIVERY": out.isoformat(),
            "DELIVERED": delivered.isoformat(),
        },
        items=[
            OrderItem(
                dish_id=item.dish_id,
                name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.dish.price,
                added_by=item.added_by,
            )
            for item in cart.items
        ],
        events=[OrderEvent(status="PLACED", at=now)],
    )


async def advance(session: AsyncSession, order: Order) -> bool:
    """Move the order through every step whose time has come. True if anything changed.

    Runs from the simulator and before every read, so an order is right even if the server slept. Moved
    orders are noted on the session, because the service has to tell the user's open tabs.
    """
    changed = False
    while order.status in LIFECYCLE[:-1]:
        following = LIFECYCLE[LIFECYCLE.index(order.status) + 1]
        due = datetime.fromisoformat(order.schedule[following])
        if due > utcnow():
            break
        if not await _transition(session, order, following, due):
            await session.refresh(order)
            break
        changed = True
    if changed:
        session.info.setdefault("moved_orders", []).append(order)
    return changed


async def _transition(session: AsyncSession, order: Order, status: schemas.OrderStatus, at: datetime) -> bool:
    """Compare-and-set, so a cancel and a simulator tick can never both win."""
    result = cast(
        CursorResult[Any],
        await session.execute(
            update(Order)
            .where(Order.id == order.id, Order.status == order.status)
            .values(status=status)
            .execution_options(synchronize_session=False)
        ),
    )
    if result.rowcount != 1:
        return False
    session.add(OrderEvent(order_id=order.id, status=status, at=at))
    await session.flush()
    await session.refresh(order)
    return True


async def get_order(session: AsyncSession, user: User, order_id: str | None) -> Order:
    """The given order, or the latest one. Another user's order looks exactly like a missing one."""
    query = select(Order).where(Order.user_id == user.id)
    if order_id:
        query = query.where(Order.id == order_id.strip())
    order = await session.scalar(query.order_by(Order.placed_at.desc()).limit(1))
    if order is None:
        message = f"You have no order {order_id!r}." if order_id else "You have no orders yet."
        raise DomainError("ORDER_NOT_FOUND", message, status=404)
    await advance(session, order)
    return order


async def cancel_order(session: AsyncSession, user: User, order_id: str) -> Order:
    order = await get_order(session, user, order_id)
    if order.status == "CANCELLED":
        return order
    if order.status in _CANCELLABLE and await _transition(session, order, "CANCELLED", utcnow()):
        return order
    await session.refresh(order)
    raise DomainError(
        "CANNOT_CANCEL",
        f"The order is already {order.status}. Orders can be cancelled only until cooking starts.",
        order_id=order.id,
        status_now=order.status,
    )


def describe_order(order: Order) -> schemas.OrderResult:
    remaining = 0
    if order.status not in FINISHED:
        delivered = datetime.fromisoformat(order.schedule["DELIVERED"])
        span = (delivered - order.placed_at).total_seconds()
        left = max(0.0, (delivered - utcnow()).total_seconds())
        remaining = max(1, round(order.eta_minutes * left / span)) if span else 0
    return schemas.OrderResult(
        order_id=order.id,
        status=cast(schemas.OrderStatus, order.status),
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name,
        items=[
            schemas.OrderLine(dish_id=i.dish_id, name=i.name, quantity=i.quantity, unit_price=i.unit_price)
            for i in order.items
        ],
        total=order.total,
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        minutes_remaining=remaining,
        placed_at=order.placed_at,
        timeline=[
            schemas.OrderEventInfo(status=cast(schemas.OrderStatus, e.status), at=e.at)
            for e in sorted(order.events, key=lambda e: e.at)
        ],
        can_cancel=order.status in _CANCELLABLE,
    )


async def past_orders(
    session: AsyncSession, user: User, restaurant: str = "", limit: int = 10
) -> schemas.PastOrdersResult:
    """Order history plus the most repeated basket per restaurant ("your usual from ...")."""
    rows = await session.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(50)
    )
    orders = [o for o in rows if restaurant.lower() in o.restaurant.name.lower()]
    for order in orders:
        await advance(session, order)

    baskets: Counter[tuple[str, tuple[tuple[str, int], ...]]] = Counter()
    example: dict[tuple[str, tuple[tuple[str, int], ...]], Order] = {}
    for order in orders:
        if order.status == "CANCELLED":
            continue
        key = (order.restaurant_id, tuple(sorted((i.dish_id, i.quantity) for i in order.items)))
        baskets[key] += 1
        example.setdefault(key, order)
    usual: dict[str, schemas.UsualOrder] = {}
    for key, times in baskets.most_common():
        latest = describe_order(example[key])
        usual.setdefault(
            key[0],
            schemas.UsualOrder(
                restaurant_id=latest.restaurant_id,
                restaurant_name=latest.restaurant_name,
                items=latest.items,
                times_ordered=times,
            ),
        )
    return schemas.PastOrdersResult(
        orders=[describe_order(o) for o in orders[:limit]], usual=list(usual.values())[:5]
    )
