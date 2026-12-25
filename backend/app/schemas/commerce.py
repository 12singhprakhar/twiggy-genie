from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.accounts import Allergens, Body, City, Diet, Paise

Version = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
DishID = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
Minutes = Annotated[int, Field(strict=True, gt=0, le=2147483647)]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: int | None = None


class Paging(Body):
    cursor: int = Field(default=0, ge=0, le=2147483647)
    limit: int = Field(default=25, ge=1, le=100)


class Filters(Paging):
    max_total_paise: int | None = Field(default=None, ge=0, le=2**63 - 1)
    query: str | None = Field(default=None, max_length=150)
    diet: Diet | None = None
    max_price_paise: int | None = Field(default=None, ge=0, le=2**63 - 1)
    min_rating: float = Field(default=0, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, gt=0)
    min_spice: int = Field(default=0, ge=0, le=5)
    exclude_allergens: Allergens = Field(default_factory=list)


class Search(Filters):
    city: City | None = None
    cuisine: str | None = Field(default=None, max_length=100)
    open_only: bool = True


class ETA(BaseModel):
    minutes: int
    travel_minutes: int
    basis: Literal["pin", "city_estimate"]


class DishView(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    price_paise: int
    prep_minutes: int
    rating: float
    eta: ETA | None
    eligible: bool
    reasons: list[str]


class Venue(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    open_hours: str
    is_open: bool
    available_now: bool


class Match(Venue):
    matching_dishes: list[DishView]
    from_price_paise: int
    eta: ETA | None


class Limits(Body):
    diet: Diet | None = None
    exclude_allergens: Allergens = Field(default_factory=list)
    max_total_paise: Paise | None = None
    max_eta_minutes: Minutes | None = None


class LimitEdit(Body):
    expected_version: Version
    limits: Limits
    mode: Literal["tighten", "replace"] = "tighten"


class Edit(Body):
    action: Literal[
        "add", "set_quantity", "replace", "remove", "clear", "tighten_limits"
    ] = "add"
    dish_id: DishID | None = None
    quantity: int | None = Field(default=None, strict=True)
    replacement_dish_id: DishID | None = None
    expected_version: Version | None = None
    request_id: UUID | None = None
    limits: Limits | None = None

    @field_validator("quantity")
    @classmethod
    def explicit_quantity(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("null quantity")
        return value

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if self.action != "add" and self.expected_version is None:
            raise ValueError("expected_version required")
        if (self.action in ("clear", "tighten_limits")) != (self.dish_id is None):
            raise ValueError("invalid dish selection")
        if (self.action == "replace") != (self.replacement_dish_id is not None):
            raise ValueError("replacement target required only for replace")
        if self.action == "tighten_limits" and self.limits is None:
            raise ValueError("limits required")
        if (
            self.action in ("clear", "remove", "tighten_limits")
            and "quantity" in self.model_fields_set
        ):
            raise ValueError("unexpected quantity")
        return self


class Line(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int


class Totals(BaseModel):
    items: list[Line]
    subtotal_paise: int
    delivery_paise: int
    total_paise: int


class CartView(Totals):
    cart_id: UUID
    version: int
    restaurant_id: str | None
    restaurant: Venue | None
    limits: Limits
    profile_diet: Diet
    profile_allergens: list[str]
    default_budget_paise: int | None
    effective_cap_paise: int | None
    warnings: list[str]
    violations: list[str]
    eta: ETA | None


class PreviewInput(Body):
    expected_version: Version | None = None


class Preview(BaseModel):
    cart: CartView
    confirmation_id: str = Field(repr=False)
    expires_at: datetime
    destination: str
    eta: ETA
    requires_extra_approval: bool


class ApprovalInput(Body):
    confirmation_id: str | None = Field(default=None, repr=False, max_length=256)
    stage: Literal["ordinary", "high_value"]
    request_id: UUID


Status = Literal[
    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
]


class Event(BaseModel):
    status: Status
    occurred_at: datetime


class OrderView(Totals):
    order_id: UUID
    restaurant_id: str
    status: Status
    events: list[Event]
    eta: ETA


class HistoryEntry(OrderView):
    restaurant_name: str
    cuisine: str


class Placed(BaseModel):
    state: Literal["placed"] = "placed"
    order: OrderView


class Pending(BaseModel):
    state: Literal["needs_high_value_approval"] = "needs_high_value_approval"
    total_paise: int
    expires_at: datetime
