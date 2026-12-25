from __future__ import annotations

from datetime import datetime, time
from decimal import Decimal
from typing import Annotated, Any, ClassVar
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, relationship
from sqlalchemy.orm import mapped_column as col

Instant = Annotated[datetime, col(sa.DateTime(timezone=True))]
Money = Annotated[int, col(sa.BigInteger)]
Identity = Annotated[UUID, col(primary_key=True, default=uuid4)]
DIETS = "('veg','jain','eggetarian','nonveg')"
STATES = "('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')"


class Base(DeclarativeBase):
    metadata = sa.MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class Created:
    created_at: Mapped[Instant] = col(server_default=sa.func.now())


def links(owner: str, table: str) -> sa.Table:
    return sa.Table(
        f"{owner}_allergens",
        Base.metadata,
        sa.Column(
            f"{owner}_id",
            sa.ForeignKey(f"{table}.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("allergen_code", sa.ForeignKey("allergens.code"), primary_key=True),
        sa.Index(f"ix_{owner}_allergens_reverse", "allergen_code", f"{owner}_id"),
    )


dish_allergens = links("dish", "dishes")
cart_allergens = links("cart", "carts")
user_allergens = links("user", "users")


class Conversation(Created, Base):
    __tablename__ = "conversations"
    id: Mapped[Identity]
    user_id: Mapped[UUID] = col(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    history: Mapped[list] = col(JSONB, default=list)
    context: Mapped[dict] = col(JSONB, default=dict)
    pending: Mapped[str | None]
    revision: Mapped[int] = col(default=0)
    busy_until: Mapped[datetime | None] = col(sa.DateTime(timezone=True))


class Allergen(Base):
    __tablename__ = "allergens"
    code: Mapped[str] = col(primary_key=True)
    __table_args__ = (
        sa.CheckConstraint("code ~ '^[a-z]+(_[a-z]+)*$'", name="canonical"),
    )


class User(Created, Base):
    __tablename__ = "users"
    id: Mapped[Identity]
    kind: Mapped[str]
    email: Mapped[str | None] = col(unique=True)
    password_hash: Mapped[str | None]
    expires_at: Mapped[Instant | None]
    profile: Mapped[Profile] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    allergens: Mapped[list[Allergen]] = relationship(secondary=user_allergens)
    carts: Mapped[list[Cart]] = relationship(back_populates="user")
    orders: Mapped[list[Order]] = relationship(back_populates="user")
    __table_args__ = (
        sa.CheckConstraint(
            """(kind='regular' AND email IS NOT NULL AND email=lower(trim(email))
        AND email<>'' AND password_hash IS NOT NULL AND password_hash<>'')
        OR (kind='eval' AND email IS NULL AND password_hash IS NULL)""",
            name="credentials",
        ),
        sa.CheckConstraint("expires_at>created_at", name="expiry"),
    )


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[UUID] = col(
        sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    user: Mapped[User] = relationship(back_populates="profile")
    city: Mapped[str]
    address: Mapped[str | None]
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    diet: Mapped[str]
    default_budget_paise: Mapped[Money | None]
    profile_version: Mapped[int] = col(server_default="0")
    __table_args__ = (
        sa.CheckConstraint(f"diet IN {DIETS}", name="diet"),
        sa.CheckConstraint(
            "profile_version>=0 AND default_budget_paise>=0", name="limits"
        ),
        sa.CheckConstraint(
            "(lat IS NULL)=(lng IS NULL) AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name="location",
        ),
    )


class Restaurant(Created, Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = col(primary_key=True)
    name: Mapped[str] = col()
    city: Mapped[str]
    cuisine: Mapped[str] = col(index=True)
    description: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[Decimal] = col(sa.Numeric(2, 1))
    opens_at: Mapped[time]
    closes_at: Mapped[time]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    dishes: Mapped[list[Dish]] = relationship(back_populates="restaurant")
    __table_args__ = (
        sa.CheckConstraint("id ~ '^R[0-9]{3}$'", name="source_id"),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="location"
        ),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="rating"),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name="band"),
        sa.CheckConstraint("opens_at<>closes_at", name="hours"),
        sa.Index(
            "ix_restaurant_discovery", "city", "cuisine", "is_open", "rating", "id"
        ),
        sa.Index("ix_restaurant_name", sa.func.lower(name)),
    )


class Dish(Created, Base):
    __tablename__ = "dishes"
    id: Mapped[str] = col(primary_key=True)
    restaurant_id: Mapped[str] = col(sa.ForeignKey("restaurants.id"))
    name: Mapped[str] = col()
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergen_state: Mapped[str]
    price_paise: Mapped[Money]
    prep_minutes: Mapped[int]
    rating: Mapped[Decimal] = col(sa.Numeric(2, 1))
    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
    allergens: Mapped[list[Allergen]] = relationship(secondary=dish_allergens)
    __table_args__ = (
        sa.CheckConstraint("id ~ '^D[0-9]{4}$'", name="source_id"),
        sa.CheckConstraint(
            "veg_type IN ('veg','egg','nonveg') AND (NOT jain_friendly OR veg_type='veg')",
            name="diet",
        ),
        sa.CheckConstraint(
            "allergen_state IN ('declared','unknown')", name="allergen_state"
        ),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="rating"),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice"),
        sa.CheckConstraint("price_paise>0 AND prep_minutes>0", name="positive"),
        sa.Index("ix_menu", "restaurant_id", "veg_type", "price_paise", "id"),
        sa.Index("ix_dish_name", sa.func.lower(name)),
    )


class Cart(Created, Base):
    __tablename__ = "carts"
    id: Mapped[Identity]
    user_id: Mapped[UUID] = col(sa.ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str | None] = col(sa.ForeignKey("restaurants.id"))
    state: Mapped[str] = col(server_default="active")
    version: Mapped[int] = col(sa.BigInteger, server_default="0")
    active_cap_paise: Mapped[Money | None]
    diet: Mapped[str | None]
    max_eta_minutes: Mapped[int | None]
    updated_at: Mapped[Instant] = col(
        server_default=sa.func.now(), onupdate=sa.func.now()
    )
    user: Mapped[User] = relationship(back_populates="carts")
    restaurant: Mapped[Restaurant | None] = relationship()
    items: Mapped[list[CartItem]] = relationship(
        back_populates="cart", cascade="all, delete-orphan"
    )
    allergens: Mapped[list[Allergen]] = relationship(secondary=cart_allergens)
    confirmations: Mapped[list[Confirmation]] = relationship(back_populates="cart")
    __mapper_args__: ClassVar[dict[str, Any]] = {"version_id_col": version}
    __table_args__ = (
        sa.UniqueConstraint("id", "user_id"),
        sa.CheckConstraint("state IN ('active','converted','abandoned')", name="state"),
        sa.CheckConstraint(f"diet IN {DIETS}", name="diet"),
        sa.CheckConstraint(
            "version>=0 AND active_cap_paise>=0 AND max_eta_minutes>0", name="limits"
        ),
        sa.Index(
            "uq_active_cart",
            "user_id",
            unique=True,
            postgresql_where=sa.text("state='active'"),
        ),
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    cart_id: Mapped[UUID] = col(
        sa.ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = col(sa.ForeignKey("dishes.id"), primary_key=True, index=True)
    quantity: Mapped[int]
    cart: Mapped[Cart] = relationship(back_populates="items")
    dish: Mapped[Dish] = relationship()
    __table_args__ = (sa.CheckConstraint("quantity>0", name="quantity"),)


class Confirmation(Created, Base):
    __tablename__ = "confirmations"
    id: Mapped[Identity]
    token_digest: Mapped[str] = col(unique=True)
    cart_id: Mapped[UUID]
    user_id: Mapped[UUID]
    cart_version: Mapped[int] = col(sa.BigInteger)
    total_paise: Mapped[Money]
    constraint_snapshot: Mapped[dict[str, Any]] = col(JSONB)
    expires_at: Mapped[Instant]
    invalidated_at: Mapped[Instant | None]
    consumed_at: Mapped[Instant | None]
    cart: Mapped[Cart] = relationship(back_populates="confirmations")
    approvals: Mapped[list[Approval]] = relationship(back_populates="confirmation")
    __table_args__ = (
        sa.ForeignKeyConstraint(["cart_id", "user_id"], ["carts.id", "carts.user_id"]),
        sa.UniqueConstraint("id", "user_id", "cart_id"),
        sa.CheckConstraint(
            "cart_version>=0 AND total_paise>0 AND token_digest<>''", name="binding"
        ),
        sa.CheckConstraint(
            "expires_at>created_at AND consumed_at>=created_at AND consumed_at<expires_at AND invalidated_at>=created_at AND (invalidated_at IS NULL OR consumed_at IS NULL)",
            name="lifetime",
        ),
        sa.Index("ix_confirmation_cart", "cart_id", "cart_version"),
        sa.Index(
            "ix_outstanding_expiry",
            "expires_at",
            postgresql_where=sa.text("consumed_at IS NULL AND invalidated_at IS NULL"),
        ),
    )


class Approval(Base):
    __tablename__ = "approvals"
    confirmation_id: Mapped[UUID] = col(
        sa.ForeignKey("confirmations.id"), primary_key=True
    )
    stage: Mapped[str] = col(primary_key=True)
    source: Mapped[str]
    request_id: Mapped[UUID] = col(unique=True)
    approved_at: Mapped[Instant] = col(server_default=sa.func.now())
    confirmation: Mapped[Confirmation] = relationship(back_populates="approvals")
    __table_args__ = (
        sa.CheckConstraint("stage IN ('ordinary','high_value')", name="stage"),
    )


class Order(Created, Base):
    __tablename__ = "orders"
    id: Mapped[Identity]
    user_id: Mapped[UUID] = col(sa.ForeignKey("users.id"))
    restaurant_id: Mapped[str] = col(sa.ForeignKey("restaurants.id"))
    cart_id: Mapped[UUID] = col(sa.ForeignKey("carts.id"), unique=True)
    confirmation_id: Mapped[UUID] = col(unique=True)
    delivery_snapshot: Mapped[dict[str, Any]] = col(JSONB)
    delivery_paise: Mapped[Money] = col(server_default="0")
    total_paise: Mapped[Money]
    eta_minutes: Mapped[int]
    status: Mapped[str]
    next_transition_at: Mapped[Instant | None]
    user: Mapped[User] = relationship(back_populates="orders")
    restaurant: Mapped[Restaurant] = relationship()
    cart: Mapped[Cart] = relationship()
    confirmation: Mapped[Confirmation] = relationship(foreign_keys=[confirmation_id])
    items: Mapped[list[OrderItem]] = relationship(back_populates="order")
    events: Mapped[list[OrderStatusEvent]] = relationship(
        back_populates="order", order_by="OrderStatusEvent.sequence"
    )
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["confirmation_id", "user_id", "cart_id"],
            ["confirmations.id", "confirmations.user_id", "confirmations.cart_id"],
        ),
        sa.CheckConstraint("total_paise>0 AND eta_minutes>0", name="positive"),
        sa.CheckConstraint(
            "delivery_paise>=0 AND delivery_paise<total_paise", name="delivery"
        ),
        sa.CheckConstraint(f"status IN {STATES}", name="status"),
        sa.Index("ix_order_history", "user_id", "created_at"),
        sa.Index(
            "ix_due_orders",
            "next_transition_at",
            postgresql_where=sa.text("next_transition_at IS NOT NULL"),
        ),
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    order_id: Mapped[UUID] = col(sa.ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = col(sa.ForeignKey("dishes.id"), primary_key=True)
    name_snapshot: Mapped[str]
    unit_price_paise: Mapped[Money]
    quantity: Mapped[int]
    order: Mapped[Order] = relationship(back_populates="items")
    dish: Mapped[Dish] = relationship()
    __table_args__ = (
        sa.CheckConstraint("unit_price_paise>0 AND quantity>0", name="positive"),
    )


class OrderStatusEvent(Base):
    __tablename__ = "order_status_events"
    order_id: Mapped[UUID] = col(sa.ForeignKey("orders.id"), primary_key=True)
    sequence: Mapped[int] = col(primary_key=True)
    status: Mapped[str]
    occurred_at: Mapped[Instant] = col(server_default=sa.func.now())
    actor_kind: Mapped[str]
    order: Mapped[Order] = relationship(back_populates="events")
    __table_args__ = (
        sa.CheckConstraint(f"status IN {STATES} AND sequence>0", name="event"),
        sa.UniqueConstraint("order_id", "status"),
    )


class CartReceipt(Created, Base):
    __tablename__ = "cart_receipts"
    user_id: Mapped[UUID] = col(sa.ForeignKey("users.id"), primary_key=True)
    request_id: Mapped[UUID] = col(primary_key=True)
    digest: Mapped[str]
    result: Mapped[dict[str, Any]] = col(JSONB)
