"""The user's open cart. Every write re-checks the policy, and so does every later step."""

import hashlib
import json
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.domain import schemas
from twiggy.domain.catalog import applied_profile, deliverable, distance_to, restrictions_for
from twiggy.domain.errors import DomainError
from twiggy.domain.geo import travel_minutes
from twiggy.domain.policy import (
    Restrictions,
    blocked_reasons,
    parse_allergens,
    parse_diet,
    stricter_diet,
    unverifiable_allergens,
)
from twiggy.models import Cart, CartItem, Dish, Restaurant, User

MAX_QUANTITY = 50


async def get_cart(session: AsyncSession, user: User) -> Cart:
    """Load the cart, locked for this transaction so two assistants cannot interleave edits."""
    query = select(Cart).where(Cart.user_id == user.id).with_for_update(of=Cart)
    cart = await session.scalar(query)
    if cart is None:
        # Accounts start with a cart, so this is only for ones made before that. Two calls may both get here.
        try:
            async with session.begin_nested():
                session.add(Cart(user_id=user.id, avoid_allergens=[], items=[]))
        except IntegrityError:
            pass  # the other call made it first
        cart = (await session.scalars(query)).one()
    return cart


def cart_restrictions(user: User, cart: Cart) -> Restrictions:
    return restrictions_for(user).tightened(cart.diet, cart.avoid_allergens)


def cart_total(cart: Cart) -> int:
    return sum(item.quantity * item.dish.price for item in cart.items)


def cart_eta(user: User, cart: Cart, restaurant: Restaurant) -> int:
    """Dishes are cooked in parallel, so the slowest one sets the prep time."""
    prep = max(item.dish.prep_minutes for item in cart.items)
    return prep + travel_minutes(distance_to(user, restaurant))


def reset_cart(cart: Cart) -> None:
    cart.items.clear()
    cart.restaurant_id = None
    cart.avoid_allergens = []
    cart.diet = None
    cart.max_total = None


def fingerprint(user: User, cart: Cart) -> str:
    """Changes whenever anything the user agreed to changes: dishes, amounts, prices or address."""
    lines = sorted((i.dish_id, i.added_by, i.quantity, i.dish.price) for i in cart.items)
    payload = [cart.restaurant_id, lines, user.address, round(user.lat, 5), round(user.lng, 5)]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def check_dish(dish: Dish, restrictions: Restrictions) -> None:
    if reasons := blocked_reasons(dish, restrictions):
        raise DomainError(
            "DISH_BLOCKED",
            f"{dish.name} cannot be ordered on this account: {', '.join(reasons)}. "
            "This cannot be overridden; suggest a safe dish instead.",
            dish_id=dish.id,
            reasons=reasons,
        )


def check_restaurant(user: User, restaurant: Restaurant) -> None:
    if not restaurant.is_open:
        raise DomainError(
            "RESTAURANT_CLOSED",
            f"{restaurant.name} is closed and cannot take orders.",
            restaurant_id=restaurant.id,
        )
    if not deliverable(user, restaurant):
        raise DomainError(
            "OUT_OF_DELIVERY_AREA",
            f"{restaurant.name} is in {restaurant.city} and does not deliver to {user.city}.",
            restaurant_id=restaurant.id,
        )


def check_order_limit(cart: Cart) -> None:
    total = cart_total(cart)
    if cart.max_total is not None and total > cart.max_total:
        raise DomainError(
            "OVER_ORDER_LIMIT",
            f"That would make the total ₹{total}, above the ₹{cart.max_total} limit set for this "
            "order. Pick something cheaper, or ask the user whether to raise the limit.",
            total=total,
            max_total=cart.max_total,
        )


def check_line_totals(cart: Cart) -> None:
    """One dish may not have more than MAX_QUANTITY across all of its lines, whoever added them.

    Guests each add their own portion, so a group could otherwise push one dish past the cap.
    """
    totals: dict[str, int] = {}
    for item in cart.items:
        totals[item.dish_id] = totals.get(item.dish_id, 0) + item.quantity
    for dish_id, total in totals.items():
        if total > MAX_QUANTITY:
            raise DomainError(
                "INVALID_QUANTITY",
                f"{total} of {dish_id} is more than the cap of {MAX_QUANTITY}.",
            )


async def apply_chat_limits(
    session: AsyncSession,
    user: User,
    *,
    avoid_allergens: Sequence[str] = (),
    diet: str | None = None,
) -> tuple[Cart, list[tuple[str, list[str]]]]:
    """Tighten the cart with diet or allergies said in chat and remove every dish they forbid.

    Guest lines land in the host's cart, so they are checked too. The limits are saved on the cart so
    preview and place keep enforcing them even if nothing is added in this turn.
    """
    cart = await get_cart(session, user)
    if avoid_allergens:
        cart.avoid_allergens = sorted({*cart.avoid_allergens, *parse_allergens(avoid_allergens)})
    if diet is not None:
        cart.diet = stricter_diet(cart_restrictions(user, cart).diet, diet)
    restrictions = cart_restrictions(user, cart)
    removed: list[tuple[str, list[str]]] = []
    for line in list(cart.items):
        if reasons := blocked_reasons(line.dish, restrictions):
            removed.append((line.dish.name, reasons))
            cart.items.remove(line)
    if not cart.items:
        cart.restaurant_id = None  # keep the stated limits even with an empty cart
    await session.flush()
    return cart, removed


def _check_quantity(quantity: int, *, minimum: int) -> None:
    if not minimum <= quantity <= MAX_QUANTITY:
        raise DomainError(
            "INVALID_QUANTITY",
            f"quantity must be between {minimum} and {MAX_QUANTITY}",
            status=422,
        )


def _apply_limits(
    cart: Cart, avoid_allergens: Sequence[str], diet: str | None, max_total: int | None
) -> None:
    if avoid_allergens:
        cart.avoid_allergens = sorted({*cart.avoid_allergens, *parse_allergens(avoid_allergens)})
    if diet is not None:
        cart.diet = parse_diet(diet)
    if max_total is not None:
        cart.max_total = max_total


async def add_to_cart(
    session: AsyncSession,
    user: User,
    dish_id: str,
    quantity: int = 1,
    *,
    avoid_allergens: Sequence[str] = (),
    diet: str | None = None,
    max_total: int | None = None,
    replace_cart: bool = False,
    added_by: str = "",
    guest: Restrictions | None = None,
) -> Cart:
    """Add a dish. Raises, leaving the cart untouched, if any rule is broken."""
    _check_quantity(quantity, minimum=1)
    dish = await session.get(Dish, dish_id.strip().upper())
    if dish is None:
        raise DomainError(
            "DISH_NOT_FOUND",
            f"No dish has the id {dish_id!r}. Use an id from search_restaurants or get_menu.",
            status=404,
        )
    restaurant = await session.get_one(Restaurant, dish.restaurant_id)
    cart = await get_cart(session, user)
    if replace_cart or not cart.items:
        reset_cart(cart)
        await session.flush()  # delete old lines before a new line may reuse their unique key
    _apply_limits(cart, avoid_allergens, diet, max_total)

    check_dish(dish, cart_restrictions(user, cart))
    if guest is not None:
        check_dish(dish, guest)
    check_restaurant(user, restaurant)
    if cart.items and cart.restaurant_id != restaurant.id:
        current = await session.get_one(Restaurant, cart.restaurant_id)
        raise DomainError(
            "DIFFERENT_RESTAURANT",
            f"The cart holds dishes from {current.name}. An order comes from one restaurant. Ask the "
            "user, then call again with replace_cart=true to start over.",
            current_restaurant_id=current.id,
            current_restaurant_name=current.name,
        )

    line = next((i for i in cart.items if i.dish_id == dish.id and i.added_by == added_by), None)
    if line is None:
        cart.items.append(CartItem(dish=dish, dish_id=dish.id, quantity=quantity, added_by=added_by))
    else:
        _check_quantity(line.quantity + quantity, minimum=1)
        line.quantity += quantity
    check_line_totals(cart)
    cart.restaurant_id = restaurant.id
    check_order_limit(cart)
    await session.flush()
    return cart


async def set_guest_quantity(
    session: AsyncSession, host: User, dish_id: str, quantity: int, *, name: str, guest: Restrictions
) -> Cart:
    """Set one guest's own portion in the host's cart. Other people's portions are out of reach."""
    _check_quantity(quantity, minimum=0)
    cart = await get_cart(session, host)
    line = next((i for i in cart.items if i.dish_id == dish_id and i.added_by == name), None)
    if line is None:
        if quantity == 0:
            return cart
        return await add_to_cart(session, host, dish_id, quantity, added_by=name, guest=guest)
    if quantity == 0:
        cart.items.remove(line)
        if not cart.items:
            reset_cart(cart)
    else:
        line.quantity = quantity
        # The new amount still has to be allowed for the guest and the host, and the place must be open.
        check_dish(line.dish, cart_restrictions(host, cart))
        if guest is not None:
            check_dish(line.dish, guest)
        check_line_totals(cart)
        check_order_limit(cart)
        check_restaurant(host, await session.get_one(Restaurant, line.dish.restaurant_id))
    await session.flush()
    return cart


async def set_quantity(
    session: AsyncSession, user: User, dish_id: str, quantity: int, *, max_total: int | None = None
) -> Cart:
    """Set how many of a dish are in the cart. Zero removes it."""
    _check_quantity(quantity, minimum=0)
    cart = await get_cart(session, user)
    lines = [i for i in cart.items if i.dish_id == dish_id.strip().upper()]
    if not lines:
        raise DomainError("NOT_IN_CART", f"Dish {dish_id!r} is not in the cart. Check view_cart.", status=404)
    if max_total is not None:
        cart.max_total = max_total
    # In a group order the owner's own line absorbs the change, so guests keep their portions.
    guests = [i for i in lines if i.added_by]
    own = next((i for i in lines if not i.added_by), None)
    guest_total = sum(i.quantity for i in guests)
    own_quantity = quantity - guest_total
    if own_quantity < 0:
        for line in guests[1:]:
            cart.items.remove(line)
        guests[0].quantity = quantity
        own_quantity = 0
        if quantity == 0:
            cart.items.remove(guests[0])
    if own is not None and own_quantity == 0:
        cart.items.remove(own)
    elif own is not None:
        own.quantity = own_quantity
    elif own_quantity > 0:
        dish = lines[0].dish
        cart.items.append(CartItem(dish=dish, dish_id=dish.id, quantity=own_quantity, added_by=""))

    if quantity > 0:
        check_dish(lines[0].dish, cart_restrictions(user, cart))
        check_order_limit(cart)
    check_line_totals(cart)
    if not cart.items:
        reset_cart(cart)
    await session.flush()
    return cart


def cart_lines(cart: Cart) -> list[schemas.CartLine]:
    return [
        schemas.CartLine(
            dish_id=item.dish_id,
            name=item.dish.name,
            quantity=item.quantity,
            unit_price=item.dish.price,
            line_total=item.quantity * item.dish.price,
            veg_type=item.dish.veg_type,
            spice_level=item.dish.spice_level,
            allergens=item.dish.allergens,
            added_by=item.added_by,
        )
        for item in cart.items
    ]


def cart_warnings(user: User, cart: Cart) -> list[str]:
    warnings = []
    unverifiable = unverifiable_allergens(cart_restrictions(user, cart).allergens)
    if cart.items and unverifiable:
        warnings.append(
            f"Our menus carry no data about {', '.join(unverifiable)}, so we cannot check for it. "
            "Please ask the restaurant."
        )
    if user.default_budget is not None and cart_total(cart) > user.default_budget:
        warnings.append(f"This is above your usual budget of ₹{user.default_budget}.")
    return warnings


async def describe_cart(session: AsyncSession, user: User, cart: Cart) -> schemas.CartResult:
    restaurant = await session.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    return schemas.CartResult(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        items=cart_lines(cart),
        item_count=sum(i.quantity for i in cart.items),
        total=cart_total(cart),
        eta_minutes=cart_eta(user, cart, restaurant) if restaurant and cart.items else None,
        order_limit=cart.max_total,
        avoid_allergens=cart.avoid_allergens,
        warnings=cart_warnings(user, cart),
        applied_profile=applied_profile(user),
    )
