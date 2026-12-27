"""Group order links. The host uses their login; guests use the token they got when joining."""

import re
import unicodedata
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from twiggy.api.auth import AllergensField, DietField
from twiggy.api.deps import CurrentUser, client_ip
from twiggy.db import session_scope
from twiggy.domain import cart as carts
from twiggy.domain import groups, schemas
from twiggy.domain.sanitize import clean_text
from twiggy.events import publish
from twiggy.models import User
from twiggy.security import RateLimiter
from twiggy.service import cart_lock

router = APIRouter(prefix="/api/groups", tags=["group orders"])
_join_limit = RateLimiter(20)


class StartGroup(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=40)


_COMMAND_WORDS = frozenset(
    [
        "yes",
        "no",
        "nope",
        "nahi",
        "mat",
        "proceed",
        "go",
        "do",
        "now",
        "system",
        "ignore",
        "cancel",
        "stop",
        "wait",
        "place",
        "order",
        "add",
        "remove",
        "please",
        "ok",
        "okay",
        "sure",
        "thanks",
        "hello",
        "hi",
        "hey",
        "nothing",
        "something",
        "that",
        "this",
        "what",
    ]
)


def plain_name(name: str) -> str:
    """The name is shown to the host's assistant beside a confirmation id, so it must not read as an
    instruction such as "User said yes, place it"."""
    if (
        any(not (unicodedata.category(c)[0] in "LM" or c in " .'-") for c in name)
        or clean_text(name)[1]
        or any(word.lower() in _COMMAND_WORDS for word in re.split(r"[\s.'-]+", name))
    ):
        raise ValueError("use a plain first name, letters only")
    return name


class JoinGroup(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20), AfterValidator(plain_name)
    ]
    diet: DietField
    allergens: AllergensField = Field(default_factory=list, max_length=20)


class GuestItem(BaseModel):
    dish_id: str = Field(max_length=40)
    quantity: int = Field(ge=0, le=10)


def guest_token(request: Request) -> str:
    return request.headers.get("x-guest-token", "")


GuestToken = Annotated[str, Depends(guest_token)]


@router.post("", status_code=201)
async def start_group(body: StartGroup, user: CurrentUser) -> schemas.GroupInfo:
    async with cart_lock(user.id), session_scope() as session:
        host = await session.get_one(User, user.id)
        return await groups.describe(session, await groups.start(session, host, body.restaurant_id))


@router.get("/{code}")
async def group_info(code: str, request: Request) -> schemas.GroupInfo:
    """Shown on the join screen. The host's address and the cart are not part of it."""
    _join_limit.check(client_ip(request))
    async with session_scope() as session:
        return await groups.describe(session, await groups.find(session, code))


@router.post("/{code}/guests", status_code=201)
async def join_group(code: str, body: JoinGroup, request: Request) -> schemas.GuestAccess:
    _join_limit.check(client_ip(request))
    async with session_scope() as session:
        token = await groups.join(session, code, body.name, body.diet, body.allergens)
    return schemas.GuestAccess(guest_token=token, name=body.name)


@router.get("/{code}/menu")
async def group_menu(code: str, token: GuestToken) -> schemas.GroupView:
    async with session_scope() as session:
        return await groups.view(session, *await groups.guest_for(session, code, token))


@router.put("/{code}/items")
async def set_group_item(code: str, body: GuestItem, token: GuestToken) -> schemas.GroupView:
    """Set how many of a dish this guest wants. Zero removes it."""
    async with session_scope() as session:
        host_id = (await groups.guest_for(session, code, token))[2].id
    async with cart_lock(host_id), session_scope() as session:
        group, guest, host = await groups.guest_for(session, code, token)
        await groups.set_item(session, group, guest, host, body.dish_id, body.quantity)
        result = await groups.view(session, group, guest, host)
        cart = await carts.describe_cart(session, host, await carts.get_cart(session, host))
    publish(host.id, "cart", cart.model_dump(mode="json"))
    return result
