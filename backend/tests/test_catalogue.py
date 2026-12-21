import json
import shutil
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.models import (
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    OrderItem,
    OrderStatusEvent,
    Profile,
    Restaurant,
    User,
    dish_allergens,
)
from app.seed import DATA, InvalidBatch, MenuEntry, normalize_allergen, seed


def test_aliases():
    assert normalize_allergen(" Tree-Nuts ") == "tree_nut"
    assert normalize_allergen("PEANUTS") == "peanut"
    assert normalize_allergen("milk") == "dairy"
    with pytest.raises(ValueError):
        normalize_allergen("nuts")
    raw = json.loads((DATA / "dishes.json").read_text(encoding="utf8"))[0]
    row = MenuEntry.model_validate(
        {**raw, "veg_type": " Non-Veg ", "allergens": ["soya", "Soy"]}
    )
    assert row.veg_type == "nonveg" and row.allergens == ["soy"]
    for invalid in (
        {"allergens": None},
        {"allergens": ["mystery"]},
        {"veg_type": "unknown"},
        {"jain_friendly": True, "veg_type": "egg"},
        {"price": True},
    ):
        with pytest.raises(ValidationError):
            MenuEntry.model_validate({**raw, **invalid})


def test_real_seed(database, db):
    _, report = database
    assert report["restaurants"]["inserted"] == 120
    assert report["dishes"]["inserted"] == 3000
    assert report["warnings"] == {
        "empty_allergen_list": 875,
        "zero_spice": 430,
        "nonstandard_untrusted_description": 8,
    }
    assert db.scalar(sa.select(sa.func.count()).select_from(Restaurant)) == 120
    assert db.scalar(sa.select(sa.func.count()).select_from(Dish)) == 3000
    assert db.scalar(sa.select(sa.func.count()).select_from(dish_allergens)) == 3133
    dish = db.get(Dish, "D0001")
    assert dish.price_paise == 34300 and dish.restaurant.id == "R001"
    assert len(dish.restaurant.dishes) == 25
    assert db.get(Dish, "D0763").name == db.get(Dish, "D0774").name
    assert (
        db.get(Restaurant, "R007").description
        == json.loads((DATA / "restaurants.json").read_text(encoding="utf8"))[6][
            "description"
        ]
    )
    result = seed(db.connection())
    for table, n in (("restaurants", 120), ("dishes", 3000)):
        assert result[table] == {"inserted": 0, "updated": 0, "unchanged": n}


def test_update_and_allergen_reconciliation(db):
    db.execute(
        sa.update(Restaurant).where(Restaurant.id == "R001").values(name="changed")
    )
    db.execute(dish_allergens.delete().where(dish_allergens.c.dish_id == "D0763"))
    report = seed(db.connection())
    assert report["restaurants"]["updated"] == report["dishes"]["updated"] == 1
    assert [a.code for a in db.get(Dish, "D0763").allergens] == ["peanut"]


def test_reject_batch(db, tmp_path):
    for filename in ("dishes.csv", "restaurants.csv", "restaurants.json"):
        shutil.copy(DATA / filename, tmp_path)
    rows = json.loads((DATA / "dishes.json").read_text(encoding="utf8"))
    rows[0]["allergens"] = ["unknown"]
    rows[1]["restaurant_id"] = "R999"
    rows[2]["id"] = rows[3]["id"]
    (tmp_path / "dishes.json").write_text(json.dumps(rows), encoding="utf8")
    with pytest.raises(InvalidBatch) as err:
        seed(db.connection(), tmp_path)
    for message in (
        "unrecognized allergen",
        "missing restaurant",
        "duplicate ID",
        "CSV mismatch",
    ):
        assert message in str(err.value)
    assert db.get(Dish, "D0001").allergens == []


@pytest.fixture
def cart(db):
    user = User(kind="eval", profile=Profile(city="Bengaluru", diet="veg"))
    cart = Cart(
        user=user, restaurant_id="R001", items=[CartItem(dish_id="D0001", quantity=1)]
    )
    db.add(cart)
    db.flush()
    db.refresh(cart)
    return cart


def preview(cart):
    return Confirmation(
        cart_id=cart.id,
        user_id=cart.user_id,
        cart_version=cart.version,
        token_digest=uuid4().hex,
        total_paise=34300,
        constraint_snapshot={"version": cart.version},
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_version_and_invalidation(db, cart):
    assert cart.user.profile.diet == "veg" and cart.user.carts == [cart]
    old = cart.version
    confirmation = preview(cart)
    db.add(confirmation)
    db.flush()
    cart.items[0].quantity = 2
    db.flush()
    db.refresh(cart)
    db.refresh(confirmation)
    assert cart.version == old + 1 and confirmation.invalidated_at.tzinfo
    assert confirmation.cart == cart


@pytest.mark.parametrize(
    "case", ["duplicate", "orphan", "zero", "negative", "mixed", "owner", "expired"]
)
def test_constraints(db, cart, case):
    if case == "duplicate":
        db.add(Cart(user_id=cart.user_id))
    elif case == "orphan":
        db.add(Cart(user_id=uuid4()))
    elif case in ("zero", "negative"):
        cart.items[0].quantity = 0 if case == "zero" else -1
    elif case == "mixed":
        db.add(CartItem(cart_id=cart.id, dish_id="D0026", quantity=1))
    else:
        confirmation = preview(cart)
        if case == "owner":
            other = User(kind="eval")
            db.add(other)
            db.flush()
            confirmation.user_id = other.id
        else:
            confirmation.expires_at = datetime.now(UTC) - timedelta(days=1)
        db.add(confirmation)
    with pytest.raises(IntegrityError):
        db.flush()
        db.execute(sa.text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.mark.parametrize(
    "case", ["stale", "rebind", "reopen", "revive", "extend", "rewrite"]
)
def test_confirmation_guards(db, cart, case):
    confirmation = preview(cart)
    db.add(confirmation)
    if case == "stale":
        confirmation.cart_version -= 1
    else:
        db.flush()
        if case == "rebind":
            confirmation.total_paise += 1
        elif case == "rewrite":
            confirmation.constraint_snapshot = {"changed": True}
        elif case == "extend":
            confirmation.expires_at += timedelta(minutes=10)
        elif case == "reopen":
            confirmation.consumed_at = datetime.now(UTC)
            db.flush()
            confirmation.consumed_at = None
        else:
            cart.items[0].quantity += 1
            db.flush()
            db.refresh(confirmation)
            assert confirmation.invalidated_at is not None
            confirmation.invalidated_at = None
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.sqlstate == "23514"


@pytest.mark.parametrize(
    "case", ["valid", "owner", "amount", "quantity", "rewrite", "delivery"]
)
def test_order_binding(db, cart, case):
    confirmation = preview(cart)
    confirmation.consumed_at = datetime.now(UTC)
    other = User(kind="eval")
    db.add_all([confirmation, other])
    db.flush()
    order = Order(
        user_id=other.id if case == "owner" else cart.user_id,
        cart_id=cart.id,
        confirmation_id=confirmation.id,
        restaurant_id="R001",
        status="PLACED",
        eta_minutes=30,
        total_paise=34300,
        delivery_snapshot={"city": "Bengaluru"},
        items=[
            OrderItem(
                dish_id="D0001",
                quantity=0 if case == "quantity" else 1,
                unit_price_paise=1 if case == "amount" else 34300,
                name_snapshot=cart.items[0].dish.name,
            )
        ],
        events=[OrderStatusEvent(sequence=1, status="PLACED", actor_kind="user")],
    )
    db.add(order)
    if case in ("owner", "amount", "quantity"):
        with pytest.raises(IntegrityError):
            db.flush()
            db.execute(sa.text("SET CONSTRAINTS ALL IMMEDIATE"))
        return
    db.flush()
    db.execute(sa.text("SET CONSTRAINTS ALL IMMEDIATE"))
    if case in ("rewrite", "delivery"):
        if case == "rewrite":
            order.items[0].quantity = 2
            order.items[0].unit_price_paise = 17150
        else:
            order.delivery_snapshot = {"city": "Delhi"}
        with pytest.raises(IntegrityError) as error:
            db.flush()
        assert error.value.orig.sqlstate == "23514"
        return
    order.status = "ACCEPTED"
    db.flush()
    db.expire_all()
    assert order.user == cart.user and order.confirmation == confirmation
    assert order.events[0].occurred_at.tzinfo
    order.items[0].dish.price_paise = 1
    db.flush()
    assert order.items[0].unit_price_paise == 34300
