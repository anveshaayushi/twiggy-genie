"""Shapes of everything that goes in or out. REST and MCP share these.

No output model has a `description` field, so injected restaurant text has no path to any client.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app import rules

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
# Upper bounds keep absurd numbers from overflowing a database integer.
MAX_RUPEES = 1_000_000
MAX_MINUTES = 10_000


class ProfileIn(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str
    budget: int | None = Field(None, ge=0, le=MAX_RUPEES)
    address: str | None = Field(None, max_length=300)
    lat: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)

    @field_validator("diet", mode="before")
    @classmethod
    def _diet(cls, value):
        return rules.normalize_diet(value) if isinstance(value, str) else value

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, value):
        return rules.normalize_allergens(value)

    @field_validator("city")
    @classmethod
    def _city(cls, value):
        city = rules.normalize_city(value)
        if not city:
            raise ValueError(f"unknown city; we deliver in {', '.join(rules.CITIES)}")
        return city


class ProfileOut(BaseModel):
    diet: str
    allergens: list[str]
    city: str
    address: str
    budget: int | None


class DishOut(BaseModel):
    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    sweet_level: int | None = None  # 0-3, judged from the name (app/taste.py)
    tangy_level: int | None = None
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    allowed: bool = True
    blocked_reason: str | None = None
    eta_minutes: int | None = None  # this dish alone, to this address


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    orderable: bool
    unavailable_reason: str | None = None
    eta_minutes: int | None = None
    matching_dishes: int = 0
    dishes: list[DishOut] = Field(default_factory=list)


class WeatherOut(BaseModel):
    temp_c: int
    condition: str


class PickOut(BaseModel):
    dish: DishOut
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    reasons: list[str]


class RecommendOut(BaseModel):
    greeting: str
    meal: str
    city: str
    diet_applied: str
    allergens_excluded: list[str]
    budget: int | None  # no suggestion costs more than this
    past_orders: int
    favourite_cuisine: str | None = None
    weather: WeatherOut | None = None  # absent when it could not be fetched
    weather_url: str | None = None  # then the browser may ask here and send the reading back
    picks: list[PickOut]


class SearchOut(BaseModel):
    city: str
    diet_applied: str
    allergens_excluded: list[str]
    restaurants: list[RestaurantOut]
    note: str | None = None
    opens_at: str | None = None  # set when every matching restaurant is outside its hours: next opening, IST
    max_total: int | None = None  # the limits in force for this order
    max_eta_minutes: int | None = None
    alternatives: list[str] = Field(default_factory=list)  # when nothing matches: the smallest change that would


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]


class LineOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    spice_level: int | None = None  # in the cart only: "less spicy" needs something to compare with
    sweet_level: int | None = None
    tangy_level: int | None = None


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[LineOut]
    total: int
    eta_minutes: int | None
    diet_applied: str
    allergens_excluded: list[str]
    max_total: int | None
    max_eta_minutes: int | None
    max_sweet: int | None = None
    warnings: list[str]


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    cart: CartOut
    total: int
    budget: int | None  # the profile's default budget; an order above it needs a second yes
    delivery_address: str
    requires_extra_confirmation: bool
    extra_confirmation_reasons: list[str]
    next_step: str


class UsualOut(BaseModel):
    restaurant_id: str
    restaurant_name: str
    times_ordered: int
    items: list[LineOut]
    total: int
    eta_minutes: int


class OrderOut(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    restaurant_name: str
    items: list[LineOut]
    total: int
    delivery_address: str
    placed_at: datetime
    eta_minutes: int
    minutes_remaining: int
    can_cancel: bool


class GroupMemberOut(BaseModel):
    """What friends see of each other: a name and the food. Never a diet, an allergy or an address."""

    member_id: str
    name: str
    is_host: bool
    items: list[LineOut]
    subtotal: int


class GroupOut(BaseModel):
    code: str
    restaurant_id: str
    restaurant_name: str
    host_name: str
    status: Literal["open", "placed", "cancelled", "expired"]
    joined: int
    version: int
    you: str | None = None  # your member id once you have joined
    is_host: bool = False
    members: list[GroupMemberOut] = Field(default_factory=list)  # empty until you join
    total: int = 0
    eta_minutes: int | None = None
    order_id: str | None = None  # the host only
    order_status: str | None = None
    unavailable_reason: str | None = None
    budget: int | None = None  # the group budget, seen by those who joined


class GroupSummaryOut(BaseModel):
    code: str
    restaurant_name: str
    joined: int
    total: int


class GroupPreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    version: int
    restaurant_name: str
    members: list[GroupMemberOut]
    total: int
    eta_minutes: int
    budget: int | None
    delivery_address: str
    requires_extra_confirmation: bool
    extra_confirmation_reasons: list[str]
