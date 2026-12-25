import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.guardrails import commerce as policy
from app.guardrails.commerce import PolicyError
from app.models import Cart, CartItem, CartReceipt, Dish, Restaurant, User
from app.schemas.commerce import CartView, Edit, LimitEdit, Limits, Line
from app.services.accounts import resolve_allergens
from app.services.discovery import destination


def lock_owner(db: Session, user: User) -> None:
    db.execute(select(User.id).where(User.id == user.id).with_for_update()).scalar_one()
    db.expire(user, ["profile", "allergens"])


def active_cart(
    db: Session, user: User, expected: int | None = None, create: bool = True
) -> Cart:
    cart = db.scalar(
        select(Cart)
        .where(Cart.user_id == user.id, Cart.state == "active")
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if cart is None:
        if not create or expected is not None:
            raise PolicyError("CART_CHANGED")
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.flush()
    if expected is not None and cart.version != expected:
        raise PolicyError("CART_CHANGED")
    return cart


def basket(cart: Cart) -> dict[str, int]:
    return {line.dish_id: line.quantity for line in cart.items}


def catalogue(
    db: Session, amounts: dict[str, int]
) -> tuple[Restaurant | None, list[Dish]]:
    if not amounts:
        return None, []
    venue_ids = set(db.scalars(select(Dish.restaurant_id).where(Dish.id.in_(amounts))))
    if len(venue_ids) > 1:
        raise PolicyError("MIXED_RESTAURANT")
    restaurant = db.scalar(
        select(Restaurant)
        .where(Restaurant.id.in_(venue_ids))
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    dishes = list(
        db.scalars(
            select(Dish)
            .where(Dish.id.in_(amounts))
            .order_by(Dish.id)
            .options(selectinload(Dish.allergens))
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    if len(dishes) != len(amounts) or restaurant is None:
        raise PolicyError("DISH_NOT_FOUND", 404)
    return restaurant, dishes


def summary(
    db: Session,
    user: User,
    cart: Cart,
    amounts: dict[str, int],
    active: Limits,
    fee: int,
) -> tuple[CartView, list[Dish]]:
    if cart.user_id != user.id:
        raise PolicyError("ACCESS_DENIED", 403)
    r, dishes = catalogue(db, amounts)
    lines = []
    for d in dishes:
        n = policy.quantity(amounts[d.id])
        lines.append(
            Line(
                dish_id=d.id,
                name=d.name,
                quantity=n,
                unit_price_paise=d.price_paise,
                line_total_paise=n * d.price_paise,
            )
        )
    subtotal = sum(line.line_total_paise for line in lines)
    charge = fee if lines else 0
    total = subtotal + charge
    at = policy.now()
    estimate = None
    errors = []
    if r:
        pin, basis = destination(db, user)
        estimate = policy.eta(r, pin, basis, max(d.prep_minutes for d in dishes))
        errors = policy.violations(user, active, r, dishes, total, estimate, at)
    default = user.profile.default_budget_paise
    return CartView(
        cart_id=cart.id,
        version=cart.version,
        restaurant_id=r.id if r else None,
        restaurant=policy.venue(r, at) if r else None,
        items=lines,
        subtotal_paise=subtotal,
        delivery_paise=charge,
        total_paise=total,
        eta=estimate,
        limits=active,
        effective_cap_paise=active.max_total_paise,
        default_budget_paise=default,
        profile_diet=user.profile.diet,
        profile_allergens=sorted(a.code for a in user.allergens),
        warnings=["DEFAULT_BUDGET_EXCEEDED"]
        if default is not None and total > default
        else [],
        violations=errors,
    ), dishes


def view_cart(db: Session, user: User, fee: int) -> CartView:
    lock_owner(db, user)
    cart = active_cart(db, user)
    view, _ = summary(db, user, cart, basket(cart), policy.limits(cart), fee)
    db.commit()
    return view


def candidate(before: dict[str, int], edit: Edit) -> dict[str, int]:
    result = before.copy()
    key = edit.dish_id
    if edit.action == "clear":
        return {}
    if edit.action == "tighten_limits":
        return result
    if edit.action == "add":
        result[key] = policy.quantity(
            result.get(key, 0)
            + policy.quantity(1 if edit.quantity is None else edit.quantity)
        )
        return result
    if key not in result:
        raise PolicyError("ITEM_NOT_FOUND", 404)
    old = result.pop(key)
    if edit.action == "set_quantity":
        result[key] = policy.quantity(edit.quantity)
    if edit.action == "replace":
        target = edit.replacement_dish_id
        if target == key or target in result:
            raise PolicyError("INVALID_REPLACEMENT")
        result[target] = policy.quantity(
            old if edit.quantity is None else edit.quantity
        )
    return result


def mutate(db: Session, user: User, command: Edit | LimitEdit, fee: int) -> CartView:
    lock_owner(db, user)
    edit = (
        command
        if isinstance(command, Edit)
        else Edit(
            action="tighten_limits",
            limits=command.limits,
            expected_version=command.expected_version,
        )
    )
    digest = hashlib.sha256(
        json.dumps(edit.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    if edit.request_id:
        receipt = db.get(CartReceipt, (user.id, edit.request_id))
        if receipt:
            if receipt.digest != digest:
                raise PolicyError("REQUEST_CONFLICT")
            return CartView.model_validate(receipt.result)
    cart = active_cart(db, user, edit.expected_version)
    current = policy.limits(cart)
    extra = edit.limits or Limits()
    active = policy.tighten(current, extra)
    # Explicit profile-owner settings can replace spending/ETA limits only.
    if isinstance(command, LimitEdit) and command.mode == "replace":
        active.max_total_paise = extra.max_total_paise
        active.max_eta_minutes = extra.max_eta_minutes
    amounts = candidate(basket(cart), edit)
    view, _ = summary(db, user, cart, amounts, active, fee)
    if view.violations and edit.action not in ("clear", "remove", "tighten_limits"):
        raise PolicyError(view.violations[0])
    cart.restaurant_id = view.restaurant_id
    cart.active_cap_paise = active.max_total_paise
    cart.max_eta_minutes = active.max_eta_minutes
    cart.diet = active.diet
    if current.exclude_allergens != active.exclude_allergens:
        cart.allergens = resolve_allergens(db, active.exclude_allergens)
    db.flush()
    existing = {i.dish_id: i for i in cart.items}
    for key, item in existing.items():
        if key not in amounts:
            db.delete(item)
        else:
            item.quantity = amounts[key]
    for key, n in amounts.items():
        if key not in existing:
            db.add(CartItem(cart_id=cart.id, dish_id=key, quantity=n))
    db.flush()
    db.refresh(cart)
    view.version = cart.version
    if edit.request_id:
        db.add(
            CartReceipt(
                user_id=user.id,
                request_id=edit.request_id,
                digest=digest,
                result=view.model_dump(mode="json"),
            )
        )
    db.commit()
    return view
