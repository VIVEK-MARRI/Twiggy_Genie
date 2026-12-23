"""Typed results shared by the REST API, the MCP tools' output schemas and the web app."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class AppliedProfile(BaseModel):
    """The restrictions every result on this account is checked against."""

    city: str
    diet: str
    allergens: list[str]
    default_budget: int | None


class RestaurantInfo(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    city: str
    description: str = Field(description="Short blurb. Instruction-like text has been removed.")
    description_filtered: bool = Field(
        description="True when part of the restaurant's own text was withheld as unsafe."
    )
    rating: float
    price_band: int
    open_hours: str
    is_open: bool = Field(description="Closed restaurants cannot take orders.")
    distance_km: float
    travel_minutes: int


class DishInfo(BaseModel):
    dish_id: str
    name: str
    price: int = Field(description="Rupees")
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(description="1 (mild) to 5 (very hot)")
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int = Field(description="Prep time plus travel time to the user's address")
    restaurant_id: str
    restaurant_name: str


class MenuDish(DishInfo):
    allowed: bool = Field(description="False when it breaks the user's diet or allergies")
    blocked_reasons: list[str]


class RestaurantHit(RestaurantInfo):
    eta_minutes: int | None = Field(description="Fastest delivery time among the matching dishes")
    matching_dishes: list[DishInfo]


class RestaurantRef(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str


class SafetyExclusion(BaseModel):
    dish_count: int = Field(description="Matching dishes withheld because they are unsafe")
    reasons: dict[str, int]
    examples: list[str]


class SearchResult(BaseModel):
    match: Literal["exact", "none"]
    note: str = Field(description="What to tell the user about this result")
    restaurants: list[RestaurantHit]
    alternatives: list[DishInfo] = Field(
        description="Safe dishes to offer when nothing matched. Say that they are alternatives."
    )
    withheld_for_safety: SafetyExclusion | None = None
    similar_restaurant_names: list[RestaurantRef] = Field(default_factory=list)
    applied_profile: AppliedProfile


class MenuResult(BaseModel):
    restaurant: RestaurantInfo
    dishes: list[MenuDish]
    allowed_count: int
    blocked_count: int


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    spice_level: int
    allergens: list[str]
    added_by: str = Field(description="Guest name in a group order, empty for the account owner")


class CartResult(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    item_count: int
    total: int = Field(description="Rupees. The sum of the dishes; Twiggy adds no hidden fees.")
    eta_minutes: int | None
    order_limit: int | None = Field(description="Hard spending cap the user set for this order")
    avoid_allergens: list[str] = Field(description="Extra allergens avoided for this order")
    warnings: list[str]
    applied_profile: AppliedProfile


class PreviewResult(BaseModel):
    confirmation_id: str = Field(description="Pass to place_order after the user says yes")
    expires_at: datetime
    expires_in_seconds: int
    restaurant_id: str
    restaurant_name: str
    items: list[CartLine]
    total: int
    delivery_address: str = Field(description="From the user's profile. No tool can change it.")
    eta_minutes: int
    needs_second_confirmation: bool
    second_confirmation_reasons: list[str]
    warnings: list[str]
    next_step: str


class OrderEventInfo(BaseModel):
    status: OrderStatus
    at: datetime


class OrderLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int


class OrderResult(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant_id: str
    restaurant_name: str
    items: list[OrderLine]
    total: int
    delivery_address: str
    eta_minutes: int = Field(description="Promised delivery time when the order was placed")
    minutes_remaining: int
    placed_at: datetime
    timeline: list[OrderEventInfo]
    can_cancel: bool


class UsualOrder(BaseModel):
    restaurant_id: str
    restaurant_name: str
    items: list[OrderLine]
    times_ordered: int


class PastOrdersResult(BaseModel):
    orders: list[OrderResult]
    usual: list[UsualOrder] = Field(description="Most repeated order per restaurant, best first")


class GroupInfo(BaseModel):
    code: str
    host_name: str
    restaurant_id: str
    restaurant_name: str
    city: str
    expires_at: datetime
    guests: list[str]


class GuestAccess(BaseModel):
    guest_token: str = Field(description="Lets this guest edit only their own dishes in this group")
    name: str


class GroupView(BaseModel):
    """What a guest sees: the menu that is safe for them and the host, and the shared cart."""

    group: GroupInfo
    you: str
    dishes: list[MenuDish]
    cart: list[CartLine]
    total: int


class Suggestion(BaseModel):
    title: str
    reason: str
    message: str = Field(description="Send this to Genie to act on the suggestion")
    dish: DishInfo | None


class SuggestionsResult(BaseModel):
    headline: str
    weather: str | None
    suggestions: list[Suggestion]
