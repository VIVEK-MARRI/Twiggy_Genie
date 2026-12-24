"""Restaurant search and menus, always seen through one user's profile."""

import difflib
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.config import get_settings
from twiggy.domain import schemas
from twiggy.domain.errors import DomainError
from twiggy.domain.geo import haversine_km, travel_minutes
from twiggy.domain.language import Understood, tokens, understand
from twiggy.domain.policy import Restrictions, blocked_reasons, parse_allergens, parse_diet
from twiggy.domain.sanitize import clean_text
from twiggy.models import Dish, Restaurant, User

SortBy = Literal["best", "rating", "fastest", "cheapest"]
_DISHES_PER_RESTAURANT = 4
_MAX_ALTERNATIVES = 6


@dataclass
class SearchFilters:
    query: str = ""
    cuisine: str | None = None
    veg_only: bool = False
    max_price: int | None = None
    min_rating: float | None = None
    max_eta_minutes: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    avoid_allergens: list[str] = field(default_factory=list)
    diet: str | None = None
    include_closed: bool = False
    sort_by: SortBy = "best"
    limit: int = 5


def restrictions_for(user: User) -> Restrictions:
    return Restrictions(diet=parse_diet(user.diet), allergens=frozenset(user.allergens))


def applied_profile(user: User) -> schemas.AppliedProfile:
    return schemas.AppliedProfile(
        city=user.city,
        diet=user.diet,
        allergens=user.allergens,
        default_budget=user.default_budget,
    )


def distance_to(user: User, restaurant: Restaurant) -> float:
    return haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng)


def deliverable(user: User, restaurant: Restaurant) -> bool:
    return distance_to(user, restaurant) <= get_settings().delivery_radius_km


def restaurant_info(user: User, restaurant: Restaurant) -> schemas.RestaurantInfo:
    distance = distance_to(user, restaurant)
    description, filtered = clean_text(restaurant.description)
    return schemas.RestaurantInfo(
        restaurant_id=restaurant.id,
        name=restaurant.name,
        cuisine=restaurant.cuisine,
        city=restaurant.city,
        description=description,
        description_filtered=filtered,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        distance_km=round(distance, 1),
        travel_minutes=travel_minutes(distance),
    )


def dish_info(user: User, dish: Dish, restaurant: Restaurant) -> schemas.DishInfo:
    return schemas.DishInfo(
        dish_id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        rating=dish.rating,
        prep_minutes=dish.prep_minutes,
        eta_minutes=dish.prep_minutes + travel_minutes(distance_to(user, restaurant)),
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
    )


async def get_restaurant(session: AsyncSession, restaurant_id: str) -> Restaurant:
    restaurant = await session.get(Restaurant, restaurant_id.strip().upper())
    if restaurant is None:
        raise DomainError(
            "RESTAURANT_NOT_FOUND",
            f"No restaurant has the id {restaurant_id!r}. Use an id from search_restaurants.",
            status=404,
        )
    return restaurant


async def get_menu(
    session: AsyncSession,
    user: User,
    restaurant_id: str,
    *,
    query: str = "",
    max_price: int | None = None,
    max_spice: int | None = None,
    extra: Restrictions | None = None,
    allowed_only: bool = False,
) -> schemas.MenuResult:
    """Blocked dishes stay visible with the reason, so "why not?" has a truthful answer."""
    restaurant = await get_restaurant(session, restaurant_id)
    restrictions = extra or restrictions_for(user)
    wanted = understand(query).terms
    rows = await session.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id))
    dishes: list[schemas.MenuDish] = []
    blocked = 0
    for dish in rows:
        if max_price is not None and dish.price > max_price:
            continue
        if max_spice is not None and dish.spice_level > max_spice:
            continue
        if wanted and not set(wanted) <= set(tokens(dish.name)):
            continue
        reasons = blocked_reasons(dish, restrictions)
        blocked += bool(reasons)
        if reasons and allowed_only:
            continue
        dishes.append(
            schemas.MenuDish(
                **dish_info(user, dish, restaurant).model_dump(),
                allowed=not reasons,
                blocked_reasons=reasons,
            )
        )
    return schemas.MenuResult(
        restaurant=restaurant_info(user, restaurant),
        dishes=dishes,
        allowed_count=sum(d.allowed for d in dishes),
        blocked_count=blocked,
    )


@dataclass
class _Candidate:
    dish: Dish
    restaurant: Restaurant
    info: schemas.DishInfo
    term_hits: int
    in_filters: bool
    blocked: list[str]


def _merge_query(filters: SearchFilters, words: Understood) -> SearchFilters:
    """Limits written in the query text count too. Where both are given, the tighter one wins."""

    def lowest(*values: int | None) -> int | None:
        return min((v for v in values if v is not None), default=None)

    def highest(*values: int | None) -> int | None:
        return max((v for v in values if v is not None), default=None)

    return SearchFilters(
        query=filters.query,
        cuisine=filters.cuisine or words.cuisine,
        veg_only=filters.veg_only,
        max_price=lowest(filters.max_price, words.max_price),
        min_rating=filters.min_rating,
        max_eta_minutes=lowest(filters.max_eta_minutes, words.max_minutes),
        min_spice=highest(filters.min_spice, words.min_spice),
        max_spice=lowest(filters.max_spice, words.max_spice),
        avoid_allergens=[*filters.avoid_allergens, *words.avoid_allergens],
        diet=filters.diet or words.diet,
        include_closed=filters.include_closed,
        sort_by=filters.sort_by,
        limit=filters.limit,
    )


def _dish_rank(candidate: _Candidate, sort_by: SortBy) -> tuple[float, ...]:
    info = candidate.info
    if sort_by == "rating":
        return (-info.rating, info.eta_minutes)
    if sort_by == "fastest":
        return (info.eta_minutes, -info.rating)
    if sort_by == "cheapest":
        return (info.price, -info.rating)
    # Best: a rating point is worth about 20 minutes of waiting.
    return (-(info.rating + candidate.restaurant.rating) / 2 + info.eta_minutes / 20, info.price)


def _named_restaurants(query: str, terms: list[str], pool: Iterable[Restaurant]) -> list[Restaurant]:
    """Restaurants the text names outright, or whose name holds every leftover word and number."""
    words = tokens(query)
    text = " ".join(words)
    exact = [r for r in pool if " ".join(tokens(r.name)) in text]
    if exact or not terms:
        return exact
    wanted = set(terms) | {w for w in words if w.isdigit() and len(w) <= 3}
    return [r for r in pool if wanted <= set(tokens(r.name))]


def _similar_names(query: str, terms: list[str], pool: list[Restaurant]) -> list[Restaurant]:
    if not terms:
        return []
    names = {" ".join(tokens(r.name)): r for r in pool}
    close = difflib.get_close_matches(" ".join(tokens(query)), names, n=3, cutoff=0.45)
    shared = [r for r in pool if set(terms) & set(tokens(r.name))]
    return list(dict.fromkeys([*shared, *(names[n] for n in close)]))[:3]


_CATALOGUE_SECONDS = 60
_catalogue: dict[str, tuple[float, list[tuple[Dish, Restaurant]]]] = {}


async def _city_catalogue(session: AsyncSession, city: str) -> list[tuple[Dish, Restaurant]]:
    """Every dish in a city, kept for a minute: search would otherwise read 500 rows each time. Carts,
    previews and orders always read the database, so an old price or closed place can never be ordered."""
    loaded_at, rows = _catalogue.get(city, (0.0, []))
    if rows and time.monotonic() - loaded_at < _CATALOGUE_SECONDS:
        return rows
    found = await session.execute(select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == city))
    rows = [(dish, restaurant) for dish, restaurant in found]
    for item in {*(d for d, _ in rows), *(r for _, r in rows)}:
        session.expunge(item)  # shared between requests, so it must not belong to this one
    _catalogue[city] = (time.monotonic(), rows)
    return rows


async def search_restaurants(
    session: AsyncSession, user: User, filters: SearchFilters
) -> schemas.SearchResult:
    words = understand(filters.query)
    if filters.avoid_allergens:
        # Order-level allergens can be loose words ("nuts", "milk") from any MCP client, just like the
        # profile or chat text. Normalise them before merge adds the already-parsed query allergens.
        filters = replace(filters, avoid_allergens=parse_allergens(filters.avoid_allergens))
    filters = _merge_query(filters, words)
    restrictions = restrictions_for(user).tightened(
        filters.diet or ("veg" if filters.veg_only else None), filters.avoid_allergens
    )
    limit = max(1, min(filters.limit, 10))

    everything = [(d, r) for d, r in await _city_catalogue(session, user.city) if deliverable(user, r)]
    nearby = list({r.id: r for _, r in everything}.values())

    terms = words.terms
    dish_names_match = bool(terms) and any(set(terms) <= set(tokens(d.name)) for d, _ in everything)
    named = [] if dish_names_match else _named_restaurants(filters.query, terms, nearby)
    if named:
        # "Chinese from Dragon Hub 12": the name says where, so its words are not dish words, and a
        # cuisine word inside a name must not filter the restaurant's own menu.
        name_words = {t for r in named for t in tokens(r.name)}
        terms = [t for t in terms if t not in name_words]
    named_ids = {r.id for r in named}

    candidates: list[_Candidate] = []
    for dish, restaurant in everything:
        if named and restaurant.id not in named_ids:
            continue
        if not restaurant.is_open and not (filters.include_closed or named):
            continue
        name_tokens = set(tokens(dish.name))
        if name_tokens & set(words.exclude):
            continue
        if words.wants_nonveg and dish.veg_type != "nonveg":
            continue
        info = dish_info(user, dish, restaurant)
        in_filters = (
            (named or not filters.cuisine or restaurant.cuisine.lower() == filters.cuisine.lower())
            and (filters.min_rating is None or restaurant.rating >= filters.min_rating)
            and (filters.max_eta_minutes is None or info.eta_minutes <= filters.max_eta_minutes)
            and (filters.min_spice is None or dish.spice_level >= filters.min_spice)
            and (filters.max_spice is None or dish.spice_level <= filters.max_spice)
            and (filters.max_price is None or dish.price <= filters.max_price)
        )
        candidates.append(
            _Candidate(
                dish=dish,
                restaurant=restaurant,
                info=info,
                term_hits=len(set(terms) & name_tokens),
                in_filters=bool(in_filters),
                blocked=blocked_reasons(dish, restrictions),
            )
        )

    matched = [c for c in candidates if c.in_filters and c.term_hits == len(terms)]
    safe = [c for c in matched if not c.blocked]
    withheld = [c for c in matched if c.blocked]

    hits = _group_by_restaurant(user, safe, filters.sort_by)[:limit]
    alternatives: list[schemas.DishInfo] = []
    cheapest: int | None = None
    similar: list[Restaurant] = []
    if not hits:
        alternatives = _alternatives(candidates, everything, user, restrictions, filters, withheld)
        if not alternatives:
            cheapest = min(
                (d.price for d, r in everything if r.is_open and not blocked_reasons(d, restrictions)),
                default=None,
            )
        if not dish_names_match and not named:
            similar = _similar_names(filters.query, words.terms, nearby)

    exclusion = None
    if withheld:
        reasons = Counter(reason for c in withheld for reason in c.blocked)
        exclusion = schemas.SafetyExclusion(
            dish_count=len(withheld),
            reasons=dict(reasons.most_common()),
            examples=list(dict.fromkeys(c.dish.name for c in withheld))[:3],
        )
    return schemas.SearchResult(
        match="exact" if hits else "none",
        note=_note(user, filters, hits, withheld, alternatives, cheapest, named, nearby),
        restaurants=hits,
        alternatives=alternatives,
        withheld_for_safety=exclusion,
        similar_restaurant_names=[
            schemas.RestaurantRef(restaurant_id=r.id, name=r.name, cuisine=r.cuisine) for r in similar
        ],
        applied_profile=applied_profile(user),
    )


def _group_by_restaurant(
    user: User, candidates: list[_Candidate], sort_by: SortBy
) -> list[schemas.RestaurantHit]:
    ranked = sorted(candidates, key=lambda c: _dish_rank(c, sort_by))
    groups: dict[str, list[_Candidate]] = {}
    for candidate in ranked:
        groups.setdefault(candidate.restaurant.id, []).append(candidate)
    return [
        schemas.RestaurantHit(
            **restaurant_info(user, group[0].restaurant).model_dump(),
            eta_minutes=min(c.info.eta_minutes for c in group),
            matching_dishes=[c.info for c in group[:_DISHES_PER_RESTAURANT]],
        )
        for group in groups.values()
    ]


def _alternatives(
    candidates: list[_Candidate],
    everything: list[tuple[Dish, Restaurant]],
    user: User,
    restrictions: Restrictions,
    filters: SearchFilters,
    withheld: list[_Candidate],
) -> list[schemas.DishInfo]:
    """Nearest safe dishes. Price and safety never give way. Taste gives way last."""

    def affordable(dish: Dish) -> bool:
        return filters.max_price is None or dish.price <= filters.max_price

    def tastes_right(dish: Dish) -> bool:
        low = 0 if filters.min_spice is None else filters.min_spice
        high = 5 if filters.max_spice is None else filters.max_spice
        return low <= dish.spice_level <= high

    pool = [c for c in candidates if not c.blocked and c.restaurant.is_open and affordable(c.dish)]
    if not pool:  # e.g. the one named restaurant is closed or has nothing safe
        pool = [
            _Candidate(d, r, dish_info(user, d, r), 0, False, [])
            for d, r in everything
            if r.is_open and affordable(d) and not blocked_reasons(d, restrictions)
        ]
    wanted_cuisines = {c.restaurant.cuisine for c in withheld}
    pool.sort(
        key=lambda c: (
            not tastes_right(c.dish),
            -c.term_hits,
            c.restaurant.cuisine not in wanted_cuisines,
            not c.in_filters,
            *_dish_rank(c, filters.sort_by),
        )
    )
    distinct: dict[str, schemas.DishInfo] = {}
    for candidate in pool:
        distinct.setdefault(candidate.dish.name.partition(" (")[0], candidate.info)
    return list(distinct.values())[:_MAX_ALTERNATIVES]


def _note(
    user: User,
    filters: SearchFilters,
    hits: list[schemas.RestaurantHit],
    withheld: list[_Candidate],
    alternatives: list[schemas.DishInfo],
    cheapest: int | None,
    named: list[Restaurant],
    nearby: list[Restaurant],
) -> str:
    if hits:
        closed = [hit.name for hit in hits if not hit.is_open]
        if closed:
            return f"{', '.join(closed)} is closed right now and cannot take orders."
        return "All dishes listed are safe for this user's diet and allergies."
    offer = " Offer the alternatives and say clearly that they are alternatives." if alternatives else ""
    if cheapest is not None:
        offer = f" Nothing else safe fits the limits either; the cheapest safe dish is ₹{cheapest}."
    if withheld:
        counts = Counter(reason for c in withheld for reason in c.blocked)
        reasons = ", ".join(reason for reason, _ in counts.most_common(2))
        return (
            f"Every match breaks this user's diet or allergies ({reasons}), so none can be ordered. "
            f"Tell the user why.{offer}"
        )
    if named and not any(r.is_open for r in named):
        return f"{named[0].name} is closed right now and cannot take orders.{offer}"
    if filters.cuisine and not any(
        r.cuisine.lower() == filters.cuisine.lower() and r.is_open for r in nearby
    ):
        return f"No open {filters.cuisine} restaurant delivers in {user.city}.{offer}"
    return f"Nothing in {user.city} matches this request exactly.{offer}"
