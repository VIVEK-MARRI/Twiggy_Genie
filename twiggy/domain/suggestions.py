"""What to eat right now, from the clock in India, the weather and the user's past orders.

Ideas are fixed rules. Each one is run through the normal search, so only dishes that are open, close by
and safe for this user are ever suggested.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.domain import schemas
from twiggy.domain.catalog import SearchFilters, deliverable, restrictions_for, search_restaurants
from twiggy.domain.geo import CITY_CENTRES
from twiggy.domain.orders import past_orders
from twiggy.domain.policy import blocked_reasons
from twiggy.models import Dish, Restaurant, User

logger = logging.getLogger(__name__)
_WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
_WEATHER_TTL_SECONDS = 1800
_weather_cache: dict[str, tuple[float, "Weather | None"]] = {}


@dataclass(frozen=True)
class Weather:
    celsius: float
    raining: bool

    def __str__(self) -> str:
        return f"{round(self.celsius)}°C{' and raining' if self.raining else ''}"


@dataclass(frozen=True)
class Idea:
    title: str
    reason: str
    message: str
    filters: SearchFilters


_FALLBACK = Idea(
    "Top rated near you", "Loved by other people nearby", "The best rated dish near me", SearchFilters()
)


async def weather_in(city: str) -> Weather | None:
    """Current weather at the city centre. The user's own location is never sent. None when unavailable."""
    cached = _weather_cache.get(city)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    lat, lng = CITY_CENTRES[city]
    weather = None
    try:
        async with httpx.AsyncClient(timeout=2) as http:
            response = await http.get(
                _WEATHER_URL,
                params={"latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation"},
            )
            response.raise_for_status()
            now = response.json()["current"]
            weather = Weather(celsius=float(now["temperature_2m"]), raining=float(now["precipitation"]) > 0)
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        logger.info("weather unavailable for %s: %s", city, error)
    _weather_cache[city] = (time.monotonic() + _WEATHER_TTL_SECONDS, weather)
    return weather


def meal_ideas(hour: int) -> tuple[str, list[Idea]]:
    """Ideas for this hour. Several per slot, because a city may have none open for the first."""

    def cuisine(title: str, reason: str, name: str) -> Idea:
        return Idea(title, reason, f"Something {name}, you choose", SearchFilters(cuisine=name))

    if 5 <= hour < 11:
        return "Good morning", [
            cuisine("South Indian breakfast", "Dosas and idlis are made for mornings", "South Indian"),
            cuisine("A light start", "Easy on the stomach", "Healthy"),
        ]
    if 11 <= hour < 16:
        return "Lunch time", [
            cuisine("North Indian lunch", "A filling plate for the afternoon", "North Indian"),
            cuisine("A lighter lunch", "So the afternoon stays productive", "Healthy"),
        ]
    if 16 <= hour < 19:
        return "Evening snack time", [
            cuisine("Street food", "The evening chaat hour", "Street Food"),
            cuisine("Something sweet", "A small reward before dinner", "Desserts"),
        ]
    if 19 <= hour < 23:
        return "Dinner time", [
            cuisine("Biryani night", "The most asked-for dinner", "Biryani"),
            cuisine("North Indian dinner", "Comfort food to end the day", "North Indian"),
        ]
    fast = SearchFilters(max_eta_minutes=30, sort_by="fastest")
    return "Up late?", [
        Idea(
            "Quickest to reach you", "Fast food for a late hour", "Something that arrives in 30 minutes", fast
        ),
        cuisine("Late night Chinese", "A midnight classic", "Chinese"),
    ]


def weather_idea(weather: Weather | None) -> Idea | None:
    if weather is None:
        return None
    if weather.raining:
        filters = SearchFilters(cuisine="Street Food", min_spice=3)
        return Idea("Rainy day snack", "It is raining outside", "Something spicy, street food", filters)
    if weather.celsius >= 33:
        filters = SearchFilters(max_spice=2)
        return Idea("Easy on a hot day", f"It is {weather}", "Something light and not spicy", filters)
    if weather.celsius <= 18:
        filters = SearchFilters(min_spice=4)
        return Idea("Something to warm you up", f"It is {weather}", "Something very spicy", filters)
    return None


async def suggest(
    session: AsyncSession, user: User, weather: Weather | None, now: datetime | None = None
) -> schemas.SuggestionsResult:
    now = now or datetime.now(ZoneInfo("Asia/Kolkata"))
    headline, ideas = meal_ideas(now.hour)
    if idea := weather_idea(weather):
        ideas.insert(0, idea)
    found: list[schemas.Suggestion] = []
    history = await past_orders(session, user, "", 10)
    # A saved basket can become unsafe after a profile change or a restaurant closing.
    restrictions = restrictions_for(user)
    for usual in history.usual:
        restaurant = await session.get(Restaurant, usual.restaurant_id)
        if restaurant is None or not restaurant.is_open or not deliverable(user, restaurant):
            continue
        dishes = [await session.get(Dish, item.dish_id) for item in usual.items]
        if any(dish is None or blocked_reasons(dish, restrictions) for dish in dishes):
            continue
        found.append(
            schemas.Suggestion(
                title="Your usual",
                reason=f"{', '.join(i.name for i in usual.items)} from {usual.restaurant_name}",
                message=f"Order my usual from {usual.restaurant_name}",
                dish=None,
            )
        )
        break
    for idea in [*ideas, _FALLBACK]:
        result = await search_restaurants(session, user, idea.filters)
        if result.match == "exact":
            found.append(
                schemas.Suggestion(
                    title=idea.title,
                    reason=idea.reason,
                    message=idea.message,
                    dish=result.restaurants[0].matching_dishes[0],
                )
            )
    return schemas.SuggestionsResult(
        headline=headline, weather=str(weather) if weather else None, suggestions=found[:3]
    )
