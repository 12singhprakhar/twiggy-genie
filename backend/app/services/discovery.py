from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.orm import Session, selectinload

from app.guardrails import commerce as policy
from app.models import Cart, Dish, Restaurant, User
from app.schemas.accounts import Pin
from app.schemas.commerce import (
    DishView,
    Filters,
    Limits,
    Match,
    Page,
    Paging,
    Search,
)


def destination(db: Session, user: User) -> tuple[Pin | None, str]:
    p = user.profile
    if p.lat is not None:
        return Pin(lat=p.lat, lng=p.lng), "pin"
    lat, lng = db.execute(
        select(
            func.avg(cast(Restaurant.lat, Numeric)),
            func.avg(cast(Restaurant.lng, Numeric)),
        ).where(Restaurant.city == p.city)
    ).one()
    return (
        Pin(lat=float(lat), lng=float(lng)) if lat is not None else None
    ), "city_estimate"


def page(items: list, filters: Paging) -> Page:
    end = filters.cursor + filters.limit
    return Page(
        items=items[filters.cursor : end], next_cursor=end if end < len(items) else None
    )


def discover(
    db: Session,
    user: User,
    filters: Filters,
    fee: int,
    restaurant_id: str | None = None,
) -> Page:
    query = select(Restaurant).options(
        selectinload(Restaurant.dishes).selectinload(Dish.allergens)
    )
    search = isinstance(filters, Search)
    if search:
        query = query.where(
            Restaurant.city == (filters.city or user.profile.city),
            Restaurant.rating >= filters.min_rating,
        )
        if filters.cuisine:
            query = query.where(
                func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower()
            )
    else:
        query = query.where(Restaurant.id == restaurant_id)
    restaurants = db.scalars(
        query.order_by(Restaurant.rating.desc(), Restaurant.id)
    ).all()
    if not search and not restaurants:
        raise policy.PolicyError("RESTAURANT_NOT_FOUND", 404)
    cart = db.scalar(
        select(Cart).where(Cart.user_id == user.id, Cart.state == "active")
    )
    active = policy.tighten(
        policy.limits(cart),
        Limits(
            max_total_paise=filters.max_total_paise,
            diet=filters.diet,
            exclude_allergens=filters.exclude_allergens,
            max_eta_minutes=filters.max_eta_minutes,
        ),
    )
    pin, basis = destination(db, user)
    words = (filters.query or "").casefold().split()
    at = policy.now()
    results = []
    for r in restaurants:
        venue = policy.venue(r, at)
        if search and filters.open_only and not venue.available_now:
            continue
        matches = []
        for d in sorted(r.dishes, key=lambda dish: (-dish.rating, dish.id)):
            text = f"{r.name} {r.cuisine} {d.name}" if search else d.name
            normalized = text.casefold()
            if not all(
                word in normalized.split() if word.isdecimal() else word in normalized
                for word in words
            ):
                continue
            if d.spice_level < filters.min_spice or (
                not search and float(d.rating) < filters.min_rating
            ):
                continue
            if (
                filters.max_price_paise is not None
                and d.price_paise > filters.max_price_paise
            ):
                continue
            estimate = (
                policy.eta(r, pin, basis, d.prep_minutes)
                if r.city == user.profile.city
                else None
            )
            reasons = policy.violations(
                user, active, r, [d], d.price_paise + fee, estimate, at
            )
            if search and any(code != "RESTAURANT_CLOSED" for code in reasons):
                continue
            if (
                not search
                and (
                    filters.diet
                    or filters.exclude_allergens
                    or filters.max_eta_minutes
                    or filters.max_total_paise is not None
                )
                and any(code != "RESTAURANT_CLOSED" for code in reasons)
            ):
                continue
            matches.append(
                DishView(
                    id=d.id,
                    restaurant_id=r.id,
                    name=d.name,
                    veg_type=d.veg_type,
                    jain_friendly=d.jain_friendly,
                    allergens=sorted(a.code for a in d.allergens),
                    spice_level=d.spice_level,
                    price_paise=d.price_paise,
                    prep_minutes=d.prep_minutes,
                    rating=float(d.rating),
                    eta=estimate,
                    eligible=not reasons,
                    reasons=reasons,
                )
            )
        if not search:
            return page(matches, filters)
        if matches:
            results.append(
                Match(
                    **venue.model_dump(),
                    matching_dishes=matches,
                    from_price_paise=min(d.price_paise for d in matches),
                    eta=min(
                        (d.eta for d in matches if d.eta),
                        key=lambda x: x.minutes,
                        default=None,
                    ),
                )
            )
    return page(results, filters)
