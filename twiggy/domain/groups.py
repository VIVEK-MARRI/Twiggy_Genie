"""Group orders: friends add their own dishes to the host's cart through a shared link.

A dish must be safe for the guest and also fit the host's profile, because it is ordered on the host's
account. Only the host can see the address, change other portions or place the order.
"""

import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.domain import cart as carts
from twiggy.domain import schemas
from twiggy.domain.catalog import get_menu
from twiggy.domain.errors import DomainError
from twiggy.domain.policy import Restrictions, blocked_reasons, parse_diet
from twiggy.models import GroupGuest, GroupOrder, Restaurant, User, utcnow
from twiggy.security import hash_token

LIFETIME = timedelta(hours=3)
MAX_GUESTS = 20
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no characters that look alike


async def start(session: AsyncSession, host: User, restaurant_id: str | None) -> GroupOrder:
    """Open a group for a restaurant, or return the one already open for it."""
    cart = await carts.get_cart(session, host)
    if cart.items:
        if restaurant_id and restaurant_id != cart.restaurant_id:
            raise DomainError(
                "DIFFERENT_RESTAURANT", "Your cart holds dishes from another restaurant. Clear it first."
            )
        restaurant_id = cart.restaurant_id
    if not restaurant_id:
        raise DomainError("PICK_RESTAURANT", "Add a dish or pick a restaurant before inviting friends.")
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise DomainError("RESTAURANT_NOT_FOUND", "No such restaurant", status=404)
    carts.check_restaurant(host, restaurant)
    current = await session.scalar(
        select(GroupOrder).where(GroupOrder.host_id == host.id, GroupOrder.expires_at > utcnow())
    )
    if current and current.restaurant_id == restaurant_id:
        return current
    await close(session, host.id)
    group = GroupOrder(
        code="".join(secrets.choice(_ALPHABET) for _ in range(10)),
        host_id=host.id,
        restaurant_id=restaurant_id,
        expires_at=utcnow() + LIFETIME,
    )
    session.add(group)
    await session.flush()
    return group


async def close(session: AsyncSession, host_id: str) -> None:
    """Stop accepting dishes. Called when the host orders or starts another group."""
    mine = select(GroupOrder.code).where(GroupOrder.host_id == host_id)
    await session.execute(delete(GroupGuest).where(GroupGuest.group_code.in_(mine)))
    await session.execute(delete(GroupOrder).where(GroupOrder.host_id == host_id))


async def find(session: AsyncSession, code: str) -> GroupOrder:
    group = await session.get(GroupOrder, code.strip().lower())
    if group is None or group.expires_at <= utcnow():
        raise DomainError("GROUP_CLOSED", "This group order has ended.", status=404)
    return group


async def join(session: AsyncSession, code: str, name: str, diet: str, allergens: list[str]) -> str:
    """Add a guest and return their token. It is shown once and stored only as a hash."""
    group = await find(session, code)
    guests = (await session.scalars(select(GroupGuest).where(GroupGuest.group_code == group.code))).all()
    if len(guests) >= MAX_GUESTS:
        raise DomainError("GROUP_FULL", f"This group already has {MAX_GUESTS} guests.")
    token = f"gst_{secrets.token_urlsafe(24)}"
    session.add(
        GroupGuest(
            group_code=group.code,
            name=name,
            diet=parse_diet(diet),
            allergens=allergens,
            token_hash=hash_token(token),
        )
    )
    try:
        await session.flush()
    except IntegrityError as error:
        raise DomainError(
            "NAME_TAKEN", f"Someone called {name} already joined. Pick another name."
        ) from error
    return token


async def guest_for(session: AsyncSession, code: str, token: str) -> tuple[GroupOrder, GroupGuest, User]:
    group = await find(session, code)
    guest = await session.scalar(
        select(GroupGuest).where(
            GroupGuest.group_code == group.code, GroupGuest.token_hash == hash_token(token)
        )
    )
    if guest is None:
        raise DomainError("NOT_A_GUEST", "Join this group order first.", status=401)
    return group, guest, await session.get_one(User, group.host_id)


def restrictions(guest: GroupGuest) -> Restrictions:
    return Restrictions(diet=parse_diet(guest.diet), allergens=frozenset(guest.allergens))


async def describe(session: AsyncSession, group: GroupOrder) -> schemas.GroupInfo:
    host = await session.get_one(User, group.host_id)
    restaurant = await session.get_one(Restaurant, group.restaurant_id)
    names = await session.scalars(
        select(GroupGuest.name).where(GroupGuest.group_code == group.code).order_by(GroupGuest.id)
    )
    return schemas.GroupInfo(
        code=group.code,
        host_name=host.name.split()[0],
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        city=restaurant.city,
        expires_at=group.expires_at,
        guests=list(names),
    )


async def view(session: AsyncSession, group: GroupOrder, guest: GroupGuest, host: User) -> schemas.GroupView:
    menu = await get_menu(session, host, group.restaurant_id)
    mine = restrictions(guest)
    for dish in menu.dishes:
        extra = [r for r in blocked_reasons(dish, mine) if r not in dish.blocked_reasons]
        dish.blocked_reasons += extra
        dish.allowed = not dish.blocked_reasons
    cart = await carts.get_cart(session, host)
    return schemas.GroupView(
        group=await describe(session, group),
        you=guest.name,
        dishes=menu.dishes,
        cart=carts.cart_lines(cart),
        total=carts.cart_total(cart),
    )


async def set_item(
    session: AsyncSession, group: GroupOrder, guest: GroupGuest, host: User, dish_id: str, quantity: int
) -> None:
    dish_id = dish_id.strip().upper()
    menu = await get_menu(session, host, group.restaurant_id)
    if dish_id not in {d.dish_id for d in menu.dishes}:
        raise DomainError("DISH_NOT_FOUND", "That dish is not on this restaurant's menu.", status=404)
    await carts.set_guest_quantity(
        session, host, dish_id, quantity, name=guest.name, guest=restrictions(guest)
    )
