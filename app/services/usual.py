"""Your usual: what this user has ordered most, offered again only if it can still be ordered safely.

This only reads. Putting it in the cart and ordering it go through the same checks and the same yes as
any other order.
"""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, taste
from app.models import Cart, Dish, GroupOrder, Order
from app.schemas import LineOut, UsualOut
from app.services import cart as cart_service
from app.services import catalog
from app.services.users import UserCtx

HISTORY = 50  # most recent orders looked at


def usual_orders(db: Session, user: UserCtx, limit: int = 2) -> list[UsualOut]:
    """Most repeated first, then most recent. Cancelled orders do not count."""
    shared = select(GroupOrder.order_id).where(GroupOrder.order_id.is_not(None))  # a group's food is not "yours"
    history = db.scalars(select(Order).where(Order.user_id == user.id, Order.cancelled_at.is_(None),
                                             Order.id.not_in(shared))
                         .order_by(Order.placed_at.desc()).limit(HISTORY)).unique().all()
    times, latest = Counter(), {}
    for order in history:
        key = (order.restaurant_id, tuple((i.dish_id, i.quantity) for i in order.items))
        times[key] += 1
        latest.setdefault(key, order)

    cart = db.get(Cart, user.id)
    diet, allergens = cart_service.effective_limits(user, cart)
    found = []
    for key, count in times.most_common():  # equal counts keep the newest-first order
        order = latest[key]
        lines = [(db.get(Dish, i.dish_id), i.quantity) for i in order.items]
        # The profile, an allergy said since, or opening hours may rule out what was fine last time.
        if catalog.unavailable_reason(user, order.restaurant):
            continue
        if any(rules.violation(dish, diet, allergens) or taste.sweeter_than(dish.name, cart.max_sweet)
               for dish, _ in lines):
            continue
        total, eta = cart_service.totals(user, lines)
        if cart.max_total is not None and total > cart.max_total:
            continue
        if cart.max_eta_minutes is not None and eta > cart.max_eta_minutes:
            continue
        found.append(UsualOut(
            restaurant_id=order.restaurant_id, restaurant_name=order.restaurant.name, times_ordered=count,
            items=[LineOut(dish_id=d.id, name=d.name, quantity=q, unit_price=d.price, line_total=d.price * q)
                   for d, q in lines],
            total=total, eta_minutes=eta,
        ))
        if len(found) == limit:
            break
    return found
