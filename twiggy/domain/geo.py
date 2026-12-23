"""Distance and delivery time."""

import math
import re

from twiggy.config import get_settings
from twiggy.domain.errors import DomainError

CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
_CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "bombay": "Mumbai",
    "newdelhi": "Delhi",
    "delhincr": "Delhi",
    "madras": "Chennai",
    "poona": "Pune",
} | {city.lower(): city for city in CITY_CENTRES}


def parse_city(value: str) -> str:
    city = _CITY_ALIASES.get(re.sub(r"[^a-z]", "", value.lower()))
    if city is None:
        raise DomainError("UNKNOWN_CITY", f"Twiggy delivers in {', '.join(CITY_CENTRES)}", status=422)
    return city


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    rad = math.pi / 180
    a = (
        math.sin((lat2 - lat1) * rad / 2) ** 2
        + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin((lng2 - lng1) * rad / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    settings = get_settings()
    return math.ceil(distance_km * settings.road_factor / settings.speed_kmh * 60)


def resolve_location(city: str, lat: float | None, lng: float | None) -> tuple[float, float]:
    """Exact coordinates when given and inside the service area, otherwise the city centre."""
    centre = CITY_CENTRES[city]
    if lat is None or lng is None:
        return centre
    if haversine_km(*centre, lat, lng) > get_settings().delivery_radius_km:
        raise DomainError("LOCATION_OUTSIDE_CITY", f"That location is too far from {city}", status=422)
    return lat, lng
