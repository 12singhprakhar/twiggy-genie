from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.guardrails.commerce import PolicyError
from app.models import Order, OrderStatusEvent, User
from app.schemas.commerce import Event, HistoryEntry, Line, OrderView, Page, Paging

NEXT = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}


def render(order: Order) -> OrderView:
    return OrderView(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        total_paise=order.total_paise,
        delivery_paise=order.delivery_paise,
        subtotal_paise=order.total_paise - order.delivery_paise,
        status=order.status,
        eta=order.delivery_snapshot["eta"],
        items=[
            Line(
                dish_id=i.dish_id,
                name=i.name_snapshot,
                quantity=i.quantity,
                unit_price_paise=i.unit_price_paise,
                line_total_paise=i.quantity * i.unit_price_paise,
            )
            for i in sorted(order.items, key=lambda x: x.dish_id)
        ],
        events=[
            Event(status=e.status, occurred_at=e.occurred_at) for e in order.events
        ],
    )


def history(db: Session, user: User, filters: Paging) -> Page:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .options(
            selectinload(Order.items),
            selectinload(Order.events),
            selectinload(Order.restaurant),
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset(filters.cursor)
        .limit(filters.limit + 1)
    )
    rows = db.scalars(stmt).all()
    return Page(
        items=[
            HistoryEntry(
                **render(o).model_dump(),
                restaurant_name=o.restaurant.name,
                cuisine=o.restaurant.cuisine,
            )
            for o in rows[: filters.limit]
        ],
        next_cursor=filters.cursor + filters.limit
        if len(rows) > filters.limit
        else None,
    )


def owned(db: Session, user: User, order_id: UUID, lock: bool = False) -> Order:
    query = select(Order).where(Order.id == order_id, Order.user_id == user.id)
    if lock:
        query = query.with_for_update()
    order = db.scalar(query.execution_options(populate_existing=True))
    if order is None:
        raise PolicyError("ACCESS_DENIED", 404)
    return order


def transition(order: Order, target: str, at: datetime, interval: int) -> None:
    if target == "CANCELLED":
        if order.status not in ("PLACED", "ACCEPTED"):
            raise PolicyError("CANCELLATION_TOO_LATE")
    elif NEXT.get(order.status) != target:
        raise PolicyError("INVALID_TRANSITION")
    order.status = target
    order.next_transition_at = (
        at + timedelta(seconds=interval) if target in NEXT else None
    )
    order.events.append(
        OrderStatusEvent(
            sequence=len(order.events) + 1,
            status=target,
            occurred_at=at,
            actor_kind="user" if target == "CANCELLED" else "simulator",
        )
    )


def cancel(db: Session, user: User, order_id: UUID) -> OrderView:
    order = owned(db, user, order_id, True)
    if order.status != "CANCELLED":
        transition(order, "CANCELLED", db.scalar(select(func.clock_timestamp())), 0)
    result = render(order)
    db.commit()
    return result


def advance(db: Session, interval: int, at: datetime | None = None) -> int:
    """One bounded, restart-safe batch. Caller commits the worker transaction."""
    at = at or db.scalar(select(func.clock_timestamp()))
    orders = db.scalars(
        select(Order)
        .where(Order.next_transition_at <= at, Order.status.in_(NEXT.keys()))
        .order_by(Order.next_transition_at, Order.id)
        .limit(50)
        .with_for_update(skip_locked=True)
        .options(selectinload(Order.events))
        .execution_options(populate_existing=True)
    ).all()
    for order in orders:
        while order.next_transition_at and order.next_transition_at <= at:
            transition(order, NEXT[order.status], order.next_transition_at, interval)
    db.flush()
    return len(orders)
