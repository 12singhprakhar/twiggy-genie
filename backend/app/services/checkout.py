import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.guardrails import commerce as policy
from app.guardrails.commerce import PolicyError
from app.models import (
    Approval,
    Cart,
    Confirmation,
    Order,
    OrderItem,
    OrderStatusEvent,
    User,
)
from app.schemas.commerce import ApprovalInput, Pending, Placed, Preview
from app.services.cart import active_cart, basket, lock_owner, summary
from app.services.orders import render


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def validate(db: Session, user: User, cart: Cart, fee: int):
    view, dishes = summary(db, user, cart, basket(cart), policy.limits(cart), fee)
    if not dishes:
        raise PolicyError("EMPTY_CART")
    if view.violations:
        raise PolicyError(view.violations[0])
    p = user.profile
    if not view.eta or (user.kind != "eval" and not p.address):
        raise PolicyError("LOCATION_REQUIRED")
    snapshot = {
        "cart": view.model_dump(mode="json"),
        "profile_version": p.profile_version,
        "destination": {
            "address": p.address,
            "city": p.city,
            "lat": p.lat,
            "lng": p.lng,
        },
        "policy": 1,
        "threshold": policy.HIGH_VALUE,
        "facts": [
            [
                d.id,
                d.veg_type,
                d.jain_friendly,
                d.allergen_state,
                sorted(a.code for a in d.allergens),
                d.prep_minutes,
            ]
            for d in dishes
        ],
    }
    return view, snapshot


def preview_order(
    db: Session, user: User, config: Settings, version: int | None = None
) -> Preview:
    lock_owner(db, user)
    cart = active_cart(db, user, version)
    view, snapshot = validate(db, user, cart, config.delivery_paise)
    db.execute(
        update(Confirmation)
        .where(
            Confirmation.cart_id == cart.id,
            Confirmation.invalidated_at.is_(None),
            Confirmation.consumed_at.is_(None),
        )
        .values(invalidated_at=func.clock_timestamp())
    )
    token = secrets.token_urlsafe(32)
    expiry = db.scalar(select(func.clock_timestamp())) + timedelta(
        seconds=config.confirmation_seconds
    )
    db.add(
        Confirmation(
            cart_id=cart.id,
            user_id=user.id,
            cart_version=cart.version,
            token_digest=digest(token),
            total_paise=view.total_paise,
            constraint_snapshot=snapshot,
            expires_at=expiry,
        )
    )
    result = Preview(
        cart=view,
        eta=view.eta,
        confirmation_id=token,
        expires_at=expiry,
        requires_extra_approval=view.total_paise > policy.HIGH_VALUE,
        destination=user.profile.address or user.profile.city,
    )
    db.commit()
    return result


def place_order(
    db: Session, user: User, config: Settings, command: ApprovalInput
) -> Placed | Pending:
    if not command.confirmation_id:
        raise PolicyError("CONFIRMATION_REQUIRED")
    lock_owner(db, user)
    key = digest(command.confirmation_id)
    confirmation = db.scalar(
        select(Confirmation)
        .where(Confirmation.token_digest == key, Confirmation.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not confirmation:
        raise PolicyError("CONFIRMATION_REQUIRED")
    if confirmation.consumed_at:
        raise PolicyError("CONFIRMATION_USED")
    if confirmation.invalidated_at:
        raise PolicyError("CART_CHANGED")
    if confirmation.expires_at <= db.scalar(select(func.clock_timestamp())):
        raise PolicyError("CONFIRMATION_EXPIRED")
    cart = active_cart(db, user, confirmation.cart_version, create=False)
    if cart.id != confirmation.cart_id:
        raise PolicyError("CART_CHANGED")
    view, snapshot = validate(db, user, cart, config.delivery_paise)
    if (
        confirmation.total_paise != view.total_paise
        or confirmation.constraint_snapshot != snapshot
    ):
        raise PolicyError("CART_CHANGED")
    high = view.total_paise > policy.HIGH_VALUE
    stages = {a.stage for a in confirmation.approvals}
    expected = "high_value" if high and "ordinary" in stages else "ordinary"
    if command.stage != expected:
        raise PolicyError(
            "HIGH_VALUE_APPROVAL_REQUIRED"
            if expected == "high_value"
            else "CONFIRMATION_REQUIRED"
        )
    at = db.scalar(select(func.clock_timestamp()))
    if at >= confirmation.expires_at:
        raise PolicyError("CONFIRMATION_EXPIRED")
    db.add(
        Approval(
            confirmation_id=confirmation.id,
            stage=command.stage,
            source="client",
            request_id=command.request_id,
            approved_at=at,
        )
    )
    try:
        db.flush()
        if high and expected == "ordinary":
            result = Pending(
                total_paise=view.total_paise, expires_at=confirmation.expires_at
            )
            db.commit()
            return result
        confirmation.consumed_at = at
        db.flush()
        order = Order(
            user_id=user.id,
            cart_id=cart.id,
            restaurant_id=cart.restaurant_id,
            confirmation_id=confirmation.id,
            delivery_snapshot={**snapshot["destination"], "eta": view.eta.model_dump()},
            total_paise=view.total_paise,
            delivery_paise=view.delivery_paise,
            eta_minutes=view.eta.minutes,
            status="PLACED",
            created_at=at,
            next_transition_at=at + timedelta(seconds=config.transition_seconds),
            items=[
                OrderItem(
                    dish_id=i.dish_id,
                    name_snapshot=i.name,
                    unit_price_paise=i.unit_price_paise,
                    quantity=i.quantity,
                )
                for i in view.items
            ],
            events=[
                OrderStatusEvent(
                    sequence=1, status="PLACED", occurred_at=at, actor_kind="user"
                )
            ],
        )
        cart.state = "converted"
        db.add(order)
        db.flush()
        placed = Placed(order=render(order))
        db.commit()
        return placed
    except IntegrityError as exc:
        db.rollback()
        if exc.orig.sqlstate == "23505":
            raise PolicyError("REQUEST_CONFLICT") from None
        if (
            exc.orig.sqlstate == "23514"
            and exc.orig.diag.message_primary == "Stale confirmation"
        ):
            raise PolicyError("CONFIRMATION_EXPIRED") from None
        raise
