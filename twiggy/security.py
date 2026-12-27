"""Passwords, bearer tokens and request limits."""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.config import get_settings
from twiggy.domain.errors import DomainError
from twiggy.models import ApiToken, User, utcnow

_hasher = PasswordHasher()
# Checked when an email is unknown, so response time does not reveal which emails have accounts.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    """Tokens are 256-bit random values, so a plain fast hash is enough to store them safely."""
    return hashlib.sha256(token.encode()).hexdigest()


async def issue_token(session: AsyncSession, user: User, kind: str, label: str = "") -> str:
    """Create a token. The caller sees it once; only its hash is stored."""
    token = f"twg_{secrets.token_urlsafe(32)}"
    session.add(
        ApiToken(
            user_id=user.id,
            token_hash=hash_token(token),
            kind=kind,
            label=label,
            expires_at=utcnow() + timedelta(days=get_settings().session_ttl_days),
        )
    )
    await session.flush()
    return token


async def user_for_token(session: AsyncSession, token: str) -> tuple[User, ApiToken] | None:
    result = await session.execute(
        select(User, ApiToken)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(ApiToken.token_hash == hash_token(token), ApiToken.expires_at > utcnow())
    )
    row = result.first()
    return (row[0], row[1]) if row else None


class RateLimiter:
    """Sliding window per key, one minute unless said otherwise, in memory. Enough for a single process.

    The dict is bounded: keys are pruned, so many different addresses cannot grow it without limit."""

    def __init__(self, limit: int, seconds: int = 60, max_keys: int = 10_000) -> None:
        self.limit = limit
        self.seconds = seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._last_prune = float("-inf")

    def check(self, key: str) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] < now - self.seconds:
            hits.popleft()
        if len(hits) >= self.limit:
            raise DomainError("RATE_LIMITED", "Too many requests. Try again in a minute.", status=429)
        hits.append(now)
        if len(self._hits) > self.max_keys:
            self._prune(now)

    def _prune(self, now: float) -> None:
        # One sweep for stale keys per window. If that is not enough (or is not due yet because a
        # burst of brand-new keys arrived in one window), drop the oldest keys, so the dict can
        # never hold more than max_keys.
        if now - self._last_prune >= self.seconds:
            self._last_prune = now
            stale = [k for k, v in self._hits.items() if not v or v[-1] < now - self.seconds]
            for k in stale:
                del self._hits[k]
        while len(self._hits) > self.max_keys:
            del self._hits[next(iter(self._hits))]


# Shared by every signed-in REST commerce route and every MCP tool call.
api_limit = RateLimiter(get_settings().api_rate_per_minute)
