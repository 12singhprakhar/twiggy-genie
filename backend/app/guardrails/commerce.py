"""Deterministic checks shared by discovery, cart and checkout."""

from datetime import UTC, datetime, timedelta, timezone
from math import asin, ceil, cos, radians, sin, sqrt

from app.guardrails.allergens import CODES
from app.models import Cart, Dish, Restaurant, User
from app.schemas.accounts import Pin
from app.schemas.commerce import ETA, Limits, Venue

IST = timezone(timedelta(hours=5, minutes=30))
DIETS = ("nonveg", "eggetarian", "veg", "jain")
MAX_MONEY = 2**63 - 1
HIGH_VALUE = 200000


class PolicyError(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code = code
        self.status = status
        super().__init__(code)


def now() -> datetime:
    return datetime.now(UTC)


def available(r: Restaurant, at: datetime) -> bool:
    t = at.astimezone(IST).time()
    start, end = r.opens_at, r.closes_at
    return r.is_open and (start <= t < end if start < end else t >= start or t < end)


def venue(r: Restaurant, at: datetime) -> Venue:
    return Venue(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        rating=float(r.rating),
        open_hours=f"{r.opens_at:%H:%M}-{r.closes_at:%H:%M}",
        is_open=r.is_open,
        available_now=available(r, at),
    )


def eta(r: Restaurant, pin: Pin | None, basis: str, prep: int) -> ETA | None:
    if pin is None:
        return None
    p, q = radians(r.lat), radians(pin.lat)
    a = sin((q - p) / 2) ** 2 + cos(p) * cos(q) * sin(radians(pin.lng - r.lng) / 2) ** 2
    distance = 12742 * asin(sqrt(min(1, max(0, a))))
    travel = ceil(distance * 3)
    return ETA(minutes=prep + travel, travel_minutes=travel, basis=basis)


def stricter(*values: str | None) -> str:
    return max((v for v in values if v is not None), key=DIETS.index, default="nonveg")


def minimum(a: int | None, b: int | None) -> int | None:
    return b if a is None else a if b is None else min(a, b)


def limits(cart: Cart | None) -> Limits:
    if cart is None:
        return Limits()
    return Limits(
        diet=cart.diet,
        exclude_allergens=sorted(a.code for a in cart.allergens),
        max_total_paise=cart.active_cap_paise,
        max_eta_minutes=cart.max_eta_minutes,
    )


def tighten(current: Limits, extra: Limits) -> Limits:
    return Limits(
        diet=stricter(current.diet, extra.diet) if current.diet or extra.diet else None,
        exclude_allergens=sorted(
            set(current.exclude_allergens + extra.exclude_allergens)
        ),
        max_total_paise=minimum(current.max_total_paise, extra.max_total_paise),
        max_eta_minutes=minimum(current.max_eta_minutes, extra.max_eta_minutes),
    )


def safety(d: Dish, diet: str, excluded: set[str]) -> list[str]:
    problems = []
    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }
    labels = {a.code for a in d.allergens}
    if d.veg_type not in allowed[diet] or (diet == "jain" and not d.jain_friendly):
        problems.append("DIET_VIOLATION")
    if (
        d.allergen_state != "declared"
        or not labels <= CODES
        or not excluded <= CODES
        or (d.veg_type == "egg" and "egg" not in labels)
    ):
        problems.append("ALLERGEN_UNKNOWN")
    if excluded & labels:
        problems.append("ALLERGEN_VIOLATION")
    return problems


def quantity(n: int | None) -> int:
    if type(n) is not int or not 1 <= n <= 2147483647:
        raise PolicyError("INVALID_QUANTITY", 422)
    return n


def violations(
    user: User,
    active: Limits,
    r: Restaurant,
    dishes: list[Dish],
    total: int,
    estimate: ETA | None,
    at: datetime,
) -> list[str]:
    errors = []
    if r.city != user.profile.city:
        errors.append("CITY_MISMATCH")
    if not available(r, at):
        errors.append("RESTAURANT_CLOSED")
    excluded = {a.code for a in user.allergens} | set(active.exclude_allergens)
    for d in dishes:
        if d.restaurant_id != r.id:
            errors.append("MIXED_RESTAURANT")
        errors.extend(safety(d, stricter(user.profile.diet, active.diet), excluded))
    if total > MAX_MONEY or (
        active.max_total_paise is not None and total > active.max_total_paise
    ):
        errors.append("BUDGET_EXCEEDED")
    if active.max_eta_minutes is not None:
        if estimate is None:
            errors.append("LOCATION_REQUIRED")
        elif estimate.minutes > active.max_eta_minutes:
            errors.append("ETA_EXCEEDED")
    return list(dict.fromkeys(errors))
