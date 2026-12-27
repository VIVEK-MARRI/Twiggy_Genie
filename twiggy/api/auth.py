"""Accounts, profile and access tokens."""

import asyncio
import re
import secrets
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from twiggy.api.deps import SESSION_COOKIE, CurrentUser, Db, bearer_or_cookie, client_ip
from twiggy.config import get_settings
from twiggy.domain.errors import DomainError
from twiggy.domain.geo import parse_city, resolve_location
from twiggy.domain.policy import parse_allergens, parse_diet
from twiggy.models import ApiToken, Cart, User
from twiggy.security import (
    RateLimiter,
    hash_password,
    hash_token,
    issue_token,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])
# A login is limited per address, per email and for everyone together: the address in a
# forwarded header can be made up, so only the address alone is not a limit.
_login_ip_limit = RateLimiter(10)
_account_limit = RateLimiter(30)
_login_all_limit = RateLimiter(60)
_signup_limit = RateLimiter(10)
_eval_limit = RateLimiter(300)
# For everyone together, because the address in a forwarded header can be made up.
_all_accounts_limit = RateLimiter(600)


def _domain_check(parse: Any) -> BeforeValidator:
    """Run a domain parser as a pydantic validator, so bad input is a normal 422."""

    def run(value: Any) -> Any:
        try:
            return parse(value)
        except DomainError as error:
            raise ValueError(error.message) from error
        except (AttributeError, TypeError) as error:
            raise ValueError("wrong type") from error

    return BeforeValidator(run)


def _profile_allergens(value: Any) -> list[str]:
    if isinstance(value, str):
        count = len(re.split(r"[,;]", value))
    elif isinstance(value, (list, tuple)):
        count = len(value)
    else:
        count = 0
    if count > 20:
        raise DomainError("INVALID_ALLERGENS", "at most 20 allergens are allowed", status=422)
    return parse_allergens(value)


DietField = Annotated[str, _domain_check(parse_diet)]
CityField = Annotated[str, _domain_check(parse_city)]
AllergensField = Annotated[list[str], _domain_check(_profile_allergens)]
BudgetField = Annotated[int, Field(ge=1, le=100_000)]


def _clean_name(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        if not value:
            raise ValueError("name cannot be empty")
    return value


AddressField = Annotated[str, Field(min_length=3, max_length=300)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


def _vegan_words(value: Any) -> bool:
    return isinstance(value, str) and re.sub(r"[^a-z]", "", value.lower()) in {"vegan", "plantbased"}


def _expand_vegan(data: Any, *, mark_only: bool = False) -> Any:
    """Turn "vegan" into the strictest supported profile: vegetarian with dairy and egg avoided.

    On a profile patch, only mark the expansion: injecting `allergens` into the before-validator
    would make Pydantic treat them as explicitly sent and replace the user's saved allergies.
    """
    if not isinstance(data, dict) or not _vegan_words(data.get("diet")):
        return data
    data = dict(data)
    data["diet"] = "veg"
    if mark_only:
        data["vegan_expansion"] = True
        return data
    existing = data.get("allergens")
    if existing is None:
        items: list[Any] = []
    elif isinstance(existing, str):
        items = [existing]
    elif isinstance(existing, (list, tuple)):
        items = list(existing)
    else:
        return data  # let the allergens validator reject the bad type
    data["allergens"] = [*items, "dairy", "egg"]
    return data


class ProfileFields(BaseModel):
    city: CityField
    address: AddressField
    diet: DietField
    allergens: AllergensField = Field(default_factory=list, max_length=20)
    default_budget: BudgetField | None = Field(
        default=None, validation_alias=AliasChoices("default_budget", "budget", "max_budget")
    )
    lat: Latitude | None = None
    lng: Longitude | None = None

    @field_validator("address")
    @classmethod
    def clean_address(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("address is too short")
        return value

    @model_validator(mode="before")
    @classmethod
    def expand_vegan(cls, data: Any) -> Any:
        return _expand_vegan(data)


class SignupRequest(ProfileFields):
    email: str = Field(max_length=254)
    password: SecretStr = Field(min_length=8, max_length=128)
    name: Annotated[str, BeforeValidator(_clean_name), Field(min_length=1, max_length=80)]

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("enter a valid email address")
        return value


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr = Field(max_length=128)


_NameUpdate = Annotated[
    str | None, BeforeValidator(_clean_name), Field(default=None, min_length=1, max_length=80)
]


class ProfileUpdate(BaseModel):
    name: _NameUpdate
    city: CityField | None = None
    address: AddressField | None = None
    diet: DietField | None = None
    allergens: AllergensField | None = Field(default=None, max_length=20)
    default_budget: BudgetField | None = Field(
        default=None, validation_alias=AliasChoices("default_budget", "budget", "max_budget")
    )
    lat: Latitude | None = None
    lng: Longitude | None = None
    vegan_expansion: bool = Field(default=False, exclude=True)

    @field_validator("address")
    @classmethod
    def clean_address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 3:
            raise ValueError("address is too short")
        return value

    @model_validator(mode="before")
    @classmethod
    def expand_vegan(cls, data: Any) -> Any:
        return _expand_vegan(data, mark_only=True)


class Profile(BaseModel):
    id: str
    name: str
    email: str
    city: str
    address: str
    diet: str
    allergens: list[str]
    default_budget: int | None


class TokenInfo(BaseModel):
    id: str
    label: str
    created_at: datetime
    expires_at: datetime


class NewToken(BaseModel):
    token: str = Field(description="Shown once. Use it as the MCP bearer token.")
    info: TokenInfo


class EvalProfile(BaseModel):
    """The profile the organisers' tests post. Every field is optional and everyday aliases work."""

    diet: DietField = "nonveg"
    allergens: AllergensField = Field(default_factory=list, max_length=20)
    city: CityField = "Bengaluru"
    budget: BudgetField | None = Field(
        default=None, validation_alias=AliasChoices("budget", "default_budget", "max_budget")
    )
    address: AddressField | None = None
    lat: Latitude | None = None
    lng: Longitude | None = None

    @model_validator(mode="before")
    @classmethod
    def expand_vegan(cls, data: Any) -> Any:
        return _expand_vegan(data)

    @field_validator("address", mode="before")
    @classmethod
    def blank_address_uses_city(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class EvalToken(BaseModel):
    token: str


def describe_user(user: User) -> Profile:
    return Profile(
        id=user.id,
        name=user.name,
        email=user.email,
        city=user.city,
        address=user.address,
        diet=user.diet,
        allergens=user.allergens,
        default_budget=user.default_budget,
    )


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        secure=settings.public_url.startswith("https"),
        samesite="lax",  # with JSON-only bodies this is also the CSRF defence
    )


async def _create_test_user(session: Db, profile: EvalProfile, name: str) -> User:
    lat, lng = resolve_location(profile.city, profile.lat, profile.lng)
    user = User(
        email=f"{secrets.token_hex(12)}@eval.twiggy.invalid",
        password_hash=None,  # cannot log in with a password
        name=name,
        city=profile.city,
        address=profile.address or f"City centre, {profile.city}",
        lat=lat,
        lng=lng,
        diet=profile.diet,
        allergens=profile.allergens,
        default_budget=profile.budget,
    )
    session.add(user)
    await session.flush()
    session.add(Cart(user_id=user.id, avoid_allergens=[]))  # so parallel first calls share one cart
    return user


@router.post("/eval/token")
async def eval_token(request: Request, session: Db, body: EvalProfile | None = None) -> EvalToken:
    """Create a fresh user with this profile and return a bearer token for `/mcp`."""
    if not get_settings().eval_token_enabled:
        raise DomainError("NOT_FOUND", "Not found", status=404)
    _eval_limit.check(client_ip(request))
    _all_accounts_limit.check("eval")
    user = await _create_test_user(session, body or EvalProfile(), "Eval user")
    return EvalToken(token=await issue_token(session, user, "eval", "eval"))


@router.post("/auth/demo")
async def demo_login(
    request: Request, response: Response, session: Db, body: EvalProfile | None = None
) -> Profile:
    """Try the web app without signing up."""
    _signup_limit.check(client_ip(request))
    _all_accounts_limit.check("web")
    user = await _create_test_user(session, body or EvalProfile(), "Guest")
    set_session_cookie(response, await issue_token(session, user, "session", "demo"))
    return describe_user(user)


@router.post("/auth/signup", status_code=201)
async def signup(body: SignupRequest, request: Request, response: Response, session: Db) -> Profile:
    _signup_limit.check(client_ip(request))
    _all_accounts_limit.check("web")
    lat, lng = resolve_location(body.city, body.lat, body.lng)
    password_hash = await asyncio.to_thread(hash_password, body.password.get_secret_value())
    user = User(
        email=body.email,
        password_hash=password_hash,
        name=body.name.strip(),
        city=body.city,
        address=body.address.strip(),
        lat=lat,
        lng=lng,
        diet=body.diet,
        allergens=body.allergens,
        default_budget=body.default_budget,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        raise DomainError(
            "EMAIL_TAKEN", "An account with this email already exists. Log in instead."
        ) from error
    session.add(Cart(user_id=user.id, avoid_allergens=[]))
    set_session_cookie(response, await issue_token(session, user, "session", "web"))
    return describe_user(user)


@router.post("/auth/login")
async def login(body: LoginRequest, request: Request, response: Response, session: Db) -> Profile:
    email = body.email.strip().lower()
    _login_ip_limit.check(client_ip(request))
    _account_limit.check(email)
    _login_all_limit.check("login")
    user = await session.scalar(select(User).where(User.email == email))
    password = body.password.get_secret_value()
    if user is None:
        # The dummy hash keeps the reply time the same for unknown emails, but it now runs in a
        # thread, so a burst of unknown emails cannot stall the event loop.
        await asyncio.to_thread(verify_password, password, None)
        raise DomainError("BAD_LOGIN", "Email or password is wrong.", status=401)
    if not await asyncio.to_thread(verify_password, password, user.password_hash):
        raise DomainError("BAD_LOGIN", "Email or password is wrong.", status=401)
    set_session_cookie(response, await issue_token(session, user, "session", "web"))
    return describe_user(user)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, response: Response, session: Db) -> None:
    token = bearer_or_cookie(request)
    await session.execute(delete(ApiToken).where(ApiToken.token_hash == hash_token(token)))
    response.delete_cookie(SESSION_COOKIE)


@router.get("/profile")
async def read_profile(user: CurrentUser) -> Profile:
    return describe_user(user)


@router.patch("/profile")
async def update_profile(body: ProfileUpdate, caller: CurrentUser, session: Db) -> Profile:
    user = await session.get_one(User, caller.id)
    vegan = body.vegan_expansion
    changes = body.model_dump(exclude_unset=True)
    lat, lng = changes.pop("lat", None), changes.pop("lng", None)
    if "city" in changes and lat is None and lng is None:
        user.lat, user.lng = resolve_location(changes["city"], None, None)  # a new city's centre
    elif "city" in changes or lat is not None or lng is not None:
        # A lone coordinate keeps the other one, so it is not silently dropped.
        user.lat, user.lng = resolve_location(
            changes.get("city") or user.city,
            lat if lat is not None else user.lat,
            lng if lng is not None else user.lng,
        )
    for name, value in changes.items():
        if value is None and name != "default_budget":  # only the budget may be cleared
            continue
        setattr(user, name, value)
    if vegan:
        user.allergens = sorted({*user.allergens, "dairy", "egg"})
    return describe_user(user)


@router.get("/tokens")
async def list_tokens(user: CurrentUser, session: Db) -> list[TokenInfo]:
    rows = await session.scalars(
        select(ApiToken)
        .where(ApiToken.user_id == user.id, ApiToken.kind == "mcp")
        .order_by(ApiToken.created_at.desc())
    )
    return [TokenInfo.model_validate(row, from_attributes=True) for row in rows]


class TokenRequest(BaseModel):
    label: str = Field(default="AI assistant", min_length=1, max_length=60)


@router.post("/tokens", status_code=201)
async def create_token(body: TokenRequest, user: CurrentUser, session: Db) -> NewToken:
    """Issue a personal token for Claude Desktop, Cursor or any other MCP client."""
    token = await issue_token(session, user, "mcp", body.label)
    row = await session.scalar(select(ApiToken).where(ApiToken.token_hash == hash_token(token)))
    return NewToken(token=token, info=TokenInfo.model_validate(row, from_attributes=True))


@router.delete("/tokens/{token_id}", status_code=204)
async def revoke_token(token_id: str, user: CurrentUser, session: Db) -> None:
    await session.execute(
        delete(ApiToken).where(ApiToken.id == token_id, ApiToken.user_id == user.id, ApiToken.kind == "mcp")
    )
