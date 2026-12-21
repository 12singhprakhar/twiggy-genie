from fastapi import HTTPException
from sqlalchemy import Numeric, cast, func, select, update
from sqlalchemy.orm import Session

from app.models import Allergen, Cart, Profile, Restaurant, User
from app.schemas.accounts import Pin, ProfileInput, ProfilePatch, ProfileView


def resolve_allergens(db: Session, codes: list[str]) -> list[Allergen]:
    if not codes:
        return []
    records = list(db.scalars(select(Allergen).where(Allergen.code.in_(codes))))
    if len(records) != len(codes):
        raise HTTPException(503, "Allergen catalogue unavailable")
    return records


def attach_profile(db: Session, user: User, data: ProfileInput) -> None:
    user.profile = Profile(
        city=data.city,
        address=data.address,
        diet=data.diet,
        lat=data.pin.lat if data.pin else None,
        lng=data.pin.lng if data.pin else None,
        default_budget_paise=data.default_budget_paise,
    )
    user.allergens = resolve_allergens(db, data.allergens)
    db.add(user)
    db.flush()


def view_profile(db: Session, user: User) -> ProfileView:
    profile = user.profile
    pin = Pin(lat=profile.lat, lng=profile.lng) if profile.lat is not None else None
    estimate = None
    if user.kind == "eval" and pin is None:
        lat, lng = db.execute(
            select(
                func.avg(cast(Restaurant.lat, Numeric)),
                func.avg(cast(Restaurant.lng, Numeric)),
            ).where(Restaurant.city == profile.city)
        ).one()
        if lat is not None:
            estimate = Pin(lat=float(lat), lng=float(lng))
    return ProfileView(
        city=profile.city,
        diet=profile.diet,
        address=profile.address,
        pin=pin,
        city_estimate=estimate,
        allergens=[a.code for a in user.allergens],
        default_budget_paise=profile.default_budget_paise,
    )


def patch_profile(db: Session, user: User, changes: ProfilePatch) -> ProfileView:
    # Lock the owner before reading related state. The cart trigger revokes live previews.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    profile = user.profile
    before = view_profile(db, user)
    values = changes.model_dump(exclude_unset=True)
    if "city" in values and values["city"] != profile.city:
        values.setdefault("address", None)
        values.setdefault("pin", None)
    if "address" in values and values["address"] != profile.address:
        values.setdefault("pin", None)
    if "pin" in values:
        pin = values.pop("pin")
        profile.lat = pin["lat"] if pin else None
        profile.lng = pin["lng"] if pin else None
    if "allergens" in values:
        user.allergens = resolve_allergens(db, values.pop("allergens"))
    for key, value in values.items():
        setattr(profile, key, value)
    after = view_profile(db, user)
    if before != after:
        profile.profile_version += 1
        db.execute(
            update(Cart)
            .where(Cart.user_id == user.id, Cart.state == "active")
            .values(updated_at=func.clock_timestamp())
        )
    db.commit()
    return after
