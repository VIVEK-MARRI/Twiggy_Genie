"""Accounts, profile and access tokens."""

import re
import secrets
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from pydantic import AliasChoices, BaseModel, BeforeValidator, Field, SecretStr, field_validator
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
_login_limit = RateLimiter(10)
# Per account, whatever the address: X-Forwarded-For can be faked, so an address alone is not a limit.
_account_limit = RateLimiter(30)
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


DietField = Annotated[str, _domain_check(parse_diet)]
CityField = Annotated[str, _domain_check(parse_city)]
AllergensField = Annotated[list[str], _domain_check(parse_allergens)]
BudgetField = Annotated[int, Field(ge=1, le=100_000)]
AddressField = Annotated[str, Field(min_length=3, max_length=300)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]


class ProfileFields(BaseModel):
    city: CityField
    address: AddressField
    diet: DietField
    allergens: AllergensField = Field(default_factory=list, max_length=20)
    default_budget: BudgetField | None = None
    lat: Latitude | None = None
    lng: Longitude | None = None


class SignupRequest(ProfileFields):
    email: str = Field(max_length=254)
    password: SecretStr = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=80)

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


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    city: CityField | None = None
    address: AddressField | None = None
    diet: DietField | None = None
    allergens: AllergensField | None = Field(default=None, max_length=20)
    default_budget: BudgetField | None = None
    lat: Latitude | None = None
    lng: Longitude | None = None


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
    """The profile the organisers' tests post. Everything but the body itself is optional."""

    diet: DietField = "nonveg"
    allergens: AllergensField = Field(default_factory=list, max_length=20)
    city: CityField = "Bengaluru"
    budget: BudgetField | None = Field(
        default=None, validation_alias=AliasChoices("budget", "default_budget")
    )
    address: AddressField | None = None
    lat: Latitude | None = None
    lng: Longitude | None = None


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
async def eval_token(body: EvalProfile, request: Request, session: Db) -> EvalToken:
    """Create a fresh user with this profile and return a bearer token for `/mcp`."""
    if not get_settings().eval_token_enabled:
        raise DomainError("NOT_FOUND", "Not found", status=404)
    _eval_limit.check(client_ip(request))
    _all_accounts_limit.check("eval")
    user = await _create_test_user(session, body, "Eval user")
    return EvalToken(token=await issue_token(session, user, "eval", "eval"))


@router.post("/auth/demo")
async def demo_login(body: EvalProfile, request: Request, response: Response, session: Db) -> Profile:
    """Try the web app without signing up."""
    _signup_limit.check(client_ip(request))
    _all_accounts_limit.check("web")
    user = await _create_test_user(session, body, "Guest")
    set_session_cookie(response, await issue_token(session, user, "session", "demo"))
    return describe_user(user)


@router.post("/auth/signup", status_code=201)
async def signup(body: SignupRequest, request: Request, response: Response, session: Db) -> Profile:
    _signup_limit.check(client_ip(request))
    _all_accounts_limit.check("web")
    lat, lng = resolve_location(body.city, body.lat, body.lng)
    user = User(
        email=body.email,
        password_hash=hash_password(body.password.get_secret_value()),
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
    _login_limit.check(f"{client_ip(request)}:{email}")
    _account_limit.check(email)
    user = await session.scalar(select(User).where(User.email == email))
    if not verify_password(body.password.get_secret_value(), user.password_hash if user else None):
        raise DomainError("BAD_LOGIN", "Email or password is wrong.", status=401)
    assert user is not None  # noqa: S101  (verify_password is false without a user)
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
    changes = body.model_dump(exclude_unset=True)
    lat, lng = changes.pop("lat", None), changes.pop("lng", None)
    if "city" in changes or lat is not None:
        user.lat, user.lng = resolve_location(changes.get("city") or user.city, lat, lng)
    for name, value in changes.items():
        if value is None and name != "default_budget":  # only the budget may be cleared
            continue
        setattr(user, name, value)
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
