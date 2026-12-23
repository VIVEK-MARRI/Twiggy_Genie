"""Load the organisers' dataset, keeping its ids exactly as given, and create the public test logins.

Safe to run on every start.
"""

import asyncio
import json
import logging
from typing import Any

from sqlalchemy import func, select

from twiggy.config import ROOT, get_settings
from twiggy.db import create_schema, session_scope
from twiggy.domain.geo import resolve_location
from twiggy.models import Cart, Dish, Restaurant, User
from twiggy.security import hash_password

logger = logging.getLogger(__name__)

# Printed in the README so that anyone can try the app. It protects nothing: the accounts are shared.
TEST_LOGIN_PASSWORD = "twiggy-test-2026"  # noqa: S105
TEST_LOGINS: tuple[dict[str, Any], ...] = (
    {
        "email": "veg@twiggy.example",
        "name": "Veg tester",
        "city": "Bengaluru",
        "address": "City centre, Bengaluru",
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": 500,
    },
    {
        "email": "nonveg@twiggy.example",
        "name": "Non-veg tester",
        "city": "Mumbai",
        "address": "City centre, Mumbai",
        "diet": "nonveg",
        "allergens": [],
        "default_budget": 1000,
    },
)


async def seed_catalogue() -> None:
    async with session_scope() as session:
        if await session.scalar(select(func.count()).select_from(Dish)):
            return
        restaurants = json.loads((ROOT / "data" / "restaurants.json").read_text())
        dishes = json.loads((ROOT / "data" / "dishes.json").read_text())
        session.add_all(Restaurant(**row) for row in restaurants)
        await session.flush()
        session.add_all(Dish(**row) for row in dishes)
        logger.info("seeded %d restaurants and %d dishes", len(restaurants), len(dishes))


async def seed_test_logins() -> None:
    """Create the shared test accounts, or put their profile and password back to what the README says."""
    async with session_scope() as session:
        for profile in TEST_LOGINS:
            lat, lng = resolve_location(profile["city"], None, None)
            values = {**profile, "lat": lat, "lng": lng, "password_hash": hash_password(TEST_LOGIN_PASSWORD)}
            user = await session.scalar(select(User).where(User.email == profile["email"]))
            if user is None:
                user = User(**values)
                session.add(user)
                await session.flush()
                session.add(Cart(user_id=user.id, avoid_allergens=[]))
            else:
                for name, value in values.items():
                    setattr(user, name, value)


async def main() -> None:
    await create_schema()
    await seed_catalogue()
    if get_settings().test_logins_enabled:
        await seed_test_logins()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
