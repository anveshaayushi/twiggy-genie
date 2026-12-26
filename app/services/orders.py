"""Preview, place, track and cancel.

`record_order` is the only code that creates an order. It is reached through `place_order` and through the group
checkout (app/services/groups.py), each behind a confirmation id and, when needed, `require_second_yes`.
"""

import math
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, taste
from app.config import get_settings
from app.errors import DomainError
from app.models import Cart, Confirmation, Dish, Order, OrderItem
from app.schemas import LineOut, OrderOut, PreviewOut
from app.services import cart as cart_service
from app.services import catalog
from app.services.users import UserCtx

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]  # the first four share the ETA
CANCELLABLE = {"PLACED", "ACCEPTED"}


def _check_cart(user: UserCtx, cart: Cart) -> tuple[int, int]:
    """Re-run every rule on the whole cart. Returns (total, eta_minutes)."""
    lines = [(item.dish, item.quantity) for item in cart.items]
    if not lines:
        raise DomainError("cart_empty", "The cart is empty.")
    if reason := catalog.unavailable_reason(user, lines[0][0].restaurant):
        raise DomainError("restaurant_unavailable", reason)
    diet, allergens = cart_service.effective_limits(user, cart)
    for dish, _ in lines:
        if reason := rules.violation(dish, diet, allergens):
            raise DomainError("dish_not_allowed", f"{dish.name} cannot be ordered: it {reason}.")
        if taste.sweeter_than(dish.name, cart.max_sweet):
            raise DomainError("too_sweet", f"{dish.name} is sweeter than the limit the user stated.")
    total, eta = cart_service.totals(user, lines)
    if cart.max_total is not None and total > cart.max_total:
        raise DomainError("over_max_total", f"Total ₹{total} is over the ₹{cart.max_total} limit the user stated.")
    if cart.max_eta_minutes is not None and eta > cart.max_eta_minutes:
        raise DomainError("over_max_eta", f"Delivery takes {eta} min, over the {cart.max_eta_minutes} min limit.")
    return total, eta


def preview_order(db: Session, user: UserCtx, **constraints) -> PreviewOut:
    ignored = cart_service.apply_constraints(cart_service.lock_cart(db, user.id), **constraints)
    db.commit()

    cart = cart_service.lock_cart(db, user.id)
    try:
        total, _ = _check_cart(user, cart)
    except DomainError as error:
        if not ignored:
            raise
        raise DomainError(error.code, " ".join([error.message, *ignored]) + cart_service.HOW_TO_RAISE,
                          **error.details) from None
    confirmation = Confirmation(
        id="cnf_" + secrets.token_urlsafe(16), user_id=user.id, cart_version=cart.version, total=total,
        expires_at=rules.utcnow() + timedelta(minutes=get_settings().confirmation_ttl_minutes),
    )
    db.add(confirmation)
    _, allergens = cart_service.effective_limits(user, cart)
    reasons = cart_service.second_yes_reasons(user, total, allergens)
    shown = cart_service.build_cart(db, user, cart)
    shown.warnings.extend(ignored)
    next_step = "Show this order to the user. Call place_order only after they clearly say yes."
    if reasons:
        next_step += (" It needs a second yes: the first place_order call will be refused and return an "
                      "override_code. Tell the user why, ask again, and only after a second yes call place_order "
                      "with that code.")
    return PreviewOut(
        confirmation_id=confirmation.id, expires_at=confirmation.expires_at,
        cart=shown, total=total, budget=user.budget, delivery_address=user.address,
        requires_extra_confirmation=bool(reasons), extra_confirmation_reasons=reasons, next_step=next_step,
    )


def require_second_yes(db: Session, confirmation: Confirmation, reasons: list[str], override_code: str | None) -> None:
    """Refuse once and hand out a code. The order goes through only when that code comes back."""
    # The code exists only after one refusal, so no caller can skip that step, even with parallel requests.
    if reasons and not _matches(confirmation.override_code, override_code):
        confirmation.override_code = confirmation.override_code or secrets.token_hex(3)
        db.commit()  # keep the code even though we are refusing
        raise DomainError(
            "extra_confirmation_required",
            " ".join(reasons) + " Not placed. Ask the user to confirm again. Only after a second yes, call "
            "place_order with the same confirmation_id and the override_code given here.",
            reasons=reasons, override_code=confirmation.override_code,
        )


def record_order(db: Session, user: UserCtx, confirmation: Confirmation, restaurant_id: str, total: int, eta: int,
                 lines: list[tuple[Dish, int]]) -> Order:
    """Write the order and use up the confirmation. The caller has locked and checked everything."""
    order = Order(
        id="ord_" + secrets.token_hex(8), user_id=user.id, restaurant_id=restaurant_id,
        confirmation_id=confirmation.id, total=total, eta_minutes=eta, address=user.address,
        placed_at=rules.utcnow(),
        items=[OrderItem(dish_id=d.id, name=d.name, unit_price=d.price, quantity=q) for d, q in lines],
    )
    db.add(order)
    confirmation.used_at, confirmation.order_id = order.placed_at, order.id
    db.flush()
    db.refresh(order, ["restaurant"])
    return order


def place_order(db: Session, user: UserCtx, confirmation_id: str, *, override_code: str | None = None) -> OrderOut:
    cart = cart_service.lock_cart(db, user.id)  # concurrent calls for one user queue up here
    confirmation = db.get(Confirmation, confirmation_id.strip(), populate_existing=True)
    # Someone else's id gets the same answer as a made-up one.
    if not confirmation or confirmation.user_id != user.id:
        raise DomainError("invalid_confirmation", "Unknown confirmation id. Call preview_order first.", status=404)
    if confirmation.used_at:
        raise DomainError("confirmation_already_used", f"This order was already placed as {confirmation.order_id}. "
                          "Do not place it again.", order_id=confirmation.order_id)
    if confirmation.expires_at <= rules.utcnow():
        raise DomainError("confirmation_expired", "The confirmation expired. Call preview_order again.")
    if confirmation.cart_version != cart.version:
        raise DomainError("cart_changed", "The cart changed since the preview. Call preview_order again.")

    total, eta = _check_cart(user, cart)  # things may have changed since the preview
    if total != confirmation.total:
        raise DomainError("cart_changed", "The total changed since the preview. Call preview_order again.")

    _, allergens = cart_service.effective_limits(user, cart)
    require_second_yes(db, confirmation, cart_service.second_yes_reasons(user, total, allergens), override_code)

    order = record_order(db, user, confirmation, cart.items[0].dish.restaurant_id, total, eta,
                         [(i.dish, i.quantity) for i in cart.items])
    cart.items.clear()
    cart.diet = cart.max_total = cart.max_eta_minutes = cart.max_sweet = None  # per-order limits end here
    cart.version += 1
    db.flush()
    return order_out(order)


def _matches(expected: str | None, given: str | None) -> bool:
    return bool(expected and given) and secrets.compare_digest(expected.encode(), given.strip().lower().encode())


def simulated_minutes(order: Order) -> float:
    """How far into the delivery the order is. SIM_SPEED makes it run faster than the clock."""
    return (rules.utcnow() - order.placed_at).total_seconds() / 60 * get_settings().sim_speed


def status_of(order: Order) -> str:
    """The simulator: status is a function of the time since placing, so no background job can die.

    It follows the order's own ETA, so the status, the minutes left and the promise always agree.
    """
    if order.cancelled_at:
        return "CANCELLED"
    done = simulated_minutes(order) / order.eta_minutes
    return STAGES[min(int(done * (len(STAGES) - 1)), len(STAGES) - 1)]


def order_out(order: Order) -> OrderOut:
    status = status_of(order)
    elapsed_minutes = simulated_minutes(order)
    done = status in ("DELIVERED", "CANCELLED")
    return OrderOut(
        order_id=order.id, status=status, restaurant_id=order.restaurant_id, restaurant_name=order.restaurant.name,
        items=[LineOut(dish_id=i.dish_id, name=i.name, quantity=i.quantity, unit_price=i.unit_price,
                       line_total=i.unit_price * i.quantity) for i in order.items],
        total=order.total, delivery_address=order.address, placed_at=order.placed_at, eta_minutes=order.eta_minutes,
        minutes_remaining=0 if done else max(0, math.ceil(order.eta_minutes - elapsed_minutes)),
        can_cancel=status in CANCELLABLE,
    )


def _own_order(db: Session, user: UserCtx, order_id: str | None) -> Order:
    query = select(Order).where(Order.user_id == user.id)
    if order_id:
        query = query.where(Order.id == order_id.strip())
    order = db.scalars(query.order_by(Order.placed_at.desc()).limit(1)).first()
    if not order:
        raise DomainError("order_not_found", "No such order.", status=404)
    return order


def list_orders(db: Session, user: UserCtx) -> list[OrderOut]:
    query = select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(20)
    return [order_out(o) for o in db.scalars(query).unique()]


def track_order(db: Session, user: UserCtx, order_id: str | None = None) -> OrderOut:
    return order_out(_own_order(db, user, order_id))


def cancel_order(db: Session, user: UserCtx, order_id: str) -> OrderOut:
    if not order_id.strip():  # never guess which order to cancel
        raise DomainError("order_id_required", "Say which order to cancel.", status=422)
    cart_service.lock_cart(db, user.id)
    order = _own_order(db, user, order_id)
    status = status_of(order)
    if status == "CANCELLED":
        return order_out(order)  # repeating a cancel is harmless
    if status not in CANCELLABLE:
        raise DomainError("too_late_to_cancel", f"The order is {status}; it can no longer be cancelled.")
    order.cancelled_at = rules.utcnow()
    return order_out(order)
