"""Who is calling."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import get_session, session_scope
from twiggy.domain.errors import DomainError
from twiggy.models import User
from twiggy.security import user_for_token

SESSION_COOKIE = "twiggy_session"
# Function scope commits before the response is sent. The default commits after it, so a client could use
# a new token before it exists.
Db = Annotated[AsyncSession, Depends(get_session, scope="function")]


def bearer_or_cookie(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        return token.strip()
    return request.cookies.get(SESSION_COOKIE, "")


async def current_user(request: Request) -> User:
    """The caller, detached. The connection goes back at once: holding it while the endpoint opens its own
    would let a burst of requests take every connection and then wait for each other."""
    token = bearer_or_cookie(request)
    found = None
    if token:
        async with session_scope() as session:
            found = await user_for_token(session, token)
    if found is None:
        raise DomainError("UNAUTHENTICATED", "Log in to continue.", status=401)
    return found[0]


CurrentUser = Annotated[User, Depends(current_user)]


def client_ip(request: Request) -> str:
    # Uvicorn rewrites this from X-Forwarded-For when run with --proxy-headers.
    return request.client.host if request.client else "unknown"
