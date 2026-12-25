from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.auth.dependencies import Config, Database, Principal
from app.schemas.commerce import (
    ApprovalInput,
    CartView,
    DishView,
    Edit,
    Filters,
    LimitEdit,
    Match,
    OrderView,
    Page,
    Paging,
    Pending,
    Placed,
    Preview,
    PreviewInput,
    Search,
)
from app.services import cart, checkout, orders
from app.services.discovery import discover

router = APIRouter(prefix="/api", tags=["Commerce"])


@router.get("/restaurants")
def search_restaurants(
    db: Database, user: Principal, config: Config, filters: Annotated[Search, Query()]
) -> Page[Match]:
    return discover(db, user, filters, config.delivery_paise)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    db: Database,
    user: Principal,
    config: Config,
    filters: Annotated[Filters, Query()],
) -> Page[DishView]:
    return discover(db, user, filters, config.delivery_paise, restaurant_id)


@router.get("/cart")
def view_cart(db: Database, user: Principal, config: Config) -> CartView:
    return cart.view_cart(db, user, config.delivery_paise)


@router.post("/cart/items")
def edit_cart(body: Edit, db: Database, user: Principal, config: Config) -> CartView:
    return cart.mutate(db, user, body, config.delivery_paise)


@router.post("/cart/limits")
def edit_limits(
    body: LimitEdit, db: Database, user: Principal, config: Config
) -> CartView:
    return cart.mutate(db, user, body, config.delivery_paise)


@router.post("/orders/preview")
def preview_order(
    db: Database, user: Principal, config: Config, body: PreviewInput | None = None
) -> Preview:
    return checkout.preview_order(
        db, user, config, body.expected_version if body else None
    )


@router.post("/orders")
def place_order(
    body: ApprovalInput, db: Database, user: Principal, config: Config
) -> Placed | Pending:
    return checkout.place_order(db, user, config, body)


@router.get("/orders")
def history(
    db: Database, user: Principal, filters: Annotated[Paging, Query()]
) -> Page[OrderView]:
    return orders.history(db, user, filters)


@router.get("/orders/{order_id}")
def track_order(order_id: UUID, db: Database, user: Principal) -> OrderView:
    return orders.render(orders.owned(db, user, order_id))


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: UUID, db: Database, user: Principal) -> OrderView:
    return orders.cancel(db, user, order_id)
