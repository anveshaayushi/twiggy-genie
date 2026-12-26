"""The cart. Every rule is checked here, so REST, MCP and Genie cannot bypass it."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, taste
from app.config import get_settings
from app.errors import DomainError
from app.models import Cart, CartItem, Dish
from app.schemas import CartOut, LineOut
from app.services import catalog
from app.services.users import UserCtx

MAX_QUANTITY = 50


def lock_cart(db: Session, user_id: str) -> Cart:
    """SELECT ... FOR UPDATE: a second request for the same user waits until we commit."""
    cart = db.scalars(
        select(Cart).where(Cart.user_id == user_id).with_for_update().execution_options(populate_existing=True)
    ).one()
    db.expire(cart, ["items"])  # reload items as they are now, after any wait
    return cart


def effective_limits(user: UserCtx, cart: Cart, diet: str | None = None) -> tuple[str, list[str]]:
    """Profile + what was said earlier + this request. Each layer can only tighten."""
    if diet:
        diet = rules.normalize_diet(diet)
    allergens = sorted(set(user.allergens) | set(cart.extra_allergens))
    return rules.stricter_diet(user.diet, cart.diet, diet), allergens


def apply_constraints(cart: Cart, *, diet: str | None = None, exclude_allergens: list[str] | None = None,
                      max_total: int | None = None, max_eta_minutes: int | None = None,
                      raise_limits: bool = False) -> list[str]:
    """Save what the user stated. Returns a note for each looser limit that was passed and not applied.

    A price or time limit only gets stricter until the order is placed or the cart is cleared, so a caller cannot
    get past it by passing a bigger number. `raise_limits` is for when the user themselves asked for more.
    """
    ignored = []
    before = (cart.diet, list(cart.extra_allergens), cart.max_total, cart.max_eta_minutes)
    if diet:
        cart.diet = rules.stricter_diet(cart.diet, rules.normalize_diet(diet))
    if exclude_allergens:
        added = rules.normalize_allergens(exclude_allergens)
        cart.extra_allergens = sorted(set(cart.extra_allergens) | set(added))
    if max_total is not None:
        if raise_limits or cart.max_total is None or max_total <= cart.max_total:
            cart.max_total = max_total
        else:
            ignored.append(f"The ₹{cart.max_total} limit set earlier still applies; ₹{max_total} was not applied.")
    if max_eta_minutes is not None:
        if raise_limits or cart.max_eta_minutes is None or max_eta_minutes <= cart.max_eta_minutes:
            cart.max_eta_minutes = max_eta_minutes
        else:
            ignored.append(f"The {cart.max_eta_minutes} min limit set earlier still applies; {max_eta_minutes} min "
                           "was not applied.")
    if before != (cart.diet, list(cart.extra_allergens), cart.max_total, cart.max_eta_minutes):
        cart.version += 1  # a confirmation made under the old limits is no longer valid
    return ignored


# How to get past a limit, added to the refusal so that a client that was asked for more can say so.
HOW_TO_RAISE = " If the user asked for a higher limit, send it again with raise_limits true."


def totals(user: UserCtx, lines: list[tuple[Dish, int]]) -> tuple[int, int | None]:
    if not lines:
        return 0, None
    total = sum(dish.price * qty for dish, qty in lines)
    prep = max(dish.prep_minutes for dish, _ in lines)
    return total, catalog.eta_for(user, lines[0][0].restaurant, prep)


def second_yes_reasons(user: UserCtx, total: int, allergens: list[str], budget_name: str = "your budget") -> list[str]:
    """Why this order needs the user to say yes a second time."""
    reasons = []
    if user.budget is not None and total > user.budget:
        reasons.append(f"Total ₹{total} is over {budget_name} of ₹{user.budget}.")
    if total > get_settings().high_value_limit:
        reasons.append(f"Total ₹{total} is above ₹{get_settings().high_value_limit}.")
    if unknown := rules.unlisted(allergens):
        reasons.append(f"The menu data does not track {', '.join(unknown)}, so only dish names were checked.")
    return reasons


def build_cart(db: Session, user: UserCtx, cart: Cart) -> CartOut:
    lines = [(item.dish, item.quantity) for item in cart.items]
    total, eta = totals(user, lines)
    diet, allergens = effective_limits(user, cart)
    restaurant = lines[0][0].restaurant if lines else None

    warnings = second_yes_reasons(user, total, allergens) if lines else []
    for dish, _ in lines:
        if reason := rules.violation(dish, diet, allergens):
            warnings.append(f"{dish.name} can no longer be ordered: it {reason}.")
        if taste.sweeter_than(dish.name, cart.max_sweet):
            warnings.append(f"{dish.name} is sweeter than the limit you set.")
    if restaurant and (reason := catalog.unavailable_reason(user, restaurant)):
        warnings.append(reason)

    return CartOut(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        items=[LineOut(dish_id=d.id, name=d.name, quantity=q, unit_price=d.price, line_total=d.price * q,
                       spice_level=d.spice_level, sweet_level=taste.levels(d.name)[0],
                       tangy_level=taste.levels(d.name)[1])
               for d, q in lines],
        total=total, eta_minutes=eta, diet_applied=diet, allergens_excluded=allergens,
        max_total=cart.max_total, max_eta_minutes=cart.max_eta_minutes, max_sweet=cart.max_sweet, warnings=warnings,
    )


def view_cart(db: Session, user: UserCtx) -> CartOut:
    return build_cart(db, user, db.get(Cart, user.id))


def _write_items(cart: Cart, quantities: dict[str, int]) -> None:
    current = {item.dish_id: item for item in cart.items}
    for dish_id, item in current.items():
        if dish_id not in quantities:
            cart.items.remove(item)
    for dish_id, quantity in quantities.items():
        if dish_id in current:
            current[dish_id].quantity = quantity
        else:
            cart.items.append(CartItem(dish_id=dish_id, quantity=quantity))


def add_to_cart(
    db: Session, user: UserCtx, dish_id: str, *, quantity: int | None = None, set_quantity: bool = False,
    replace_dish_id: str | None = None, replace_cart: bool = False, diet: str | None = None,
    exclude_allergens: list[str] | None = None, max_total: int | None = None,
    max_eta_minutes: int | None = None, raise_limits: bool = False,
) -> CartOut:
    # Save the stated limits first: they must survive even if the dish below is refused.
    ignored = apply_constraints(lock_cart(db, user.id), diet=diet, exclude_allergens=exclude_allergens,
                                max_total=max_total, max_eta_minutes=max_eta_minutes, raise_limits=raise_limits)
    db.commit()

    cart = lock_cart(db, user.id)
    dish_id = dish_id.strip().upper()
    quantities = {item.dish_id: item.quantity for item in cart.items}

    if quantity == 0:
        if not set_quantity:
            raise DomainError("bad_quantity", "quantity 0 only removes an item when set_quantity is true.")
        if quantities.pop(dish_id, None) is None:
            raise DomainError("not_in_cart", f"{dish_id} is not in the cart.", status=404)
        return _save(db, user, cart, quantities)

    dish = db.get(Dish, dish_id)
    if not dish:
        raise DomainError("dish_not_found", f"No dish with id {dish_id}.", status=404)
    if reason := catalog.unavailable_reason(user, dish.restaurant):
        raise DomainError("restaurant_unavailable", reason)
    limit_diet, allergens = effective_limits(user, cart)
    if reason := rules.violation(dish, limit_diet, allergens):
        raise DomainError("dish_not_allowed", f"{dish.name} was not added: it {reason}.")
    if taste.sweeter_than(dish.name, cart.max_sweet):
        raise DomainError("too_sweet", f"Not added: {dish.name} is sweeter than the limit the user stated. "
                          "The user can lift it by saying 'sweet is fine'.")

    if replace_dish_id:
        replaced = quantities.pop(replace_dish_id.strip().upper(), None)
        if replaced is None:
            raise DomainError("not_in_cart", f"{replace_dish_id} is not in the cart.", status=404)
        quantity = quantity or replaced  # a swap keeps the old quantity

    others = [item.dish for item in cart.items if item.dish_id in quantities]
    if others and others[0].restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise DomainError(
                "different_restaurant",
                f"The cart has items from {others[0].restaurant.name}. One order comes from one restaurant. "
                "Ask the user, then pass replace_cart=true to empty the cart and add this.",
            )
        quantities = {}

    quantity = quantity or 1
    quantities[dish.id] = quantity if set_quantity else quantities.get(dish.id, 0) + quantity
    if quantities[dish.id] > MAX_QUANTITY:
        raise DomainError("bad_quantity", f"At most {MAX_QUANTITY} of one dish per order.")

    lines = [(db.get(Dish, i), q) for i, q in quantities.items()]
    total, eta = totals(user, lines)
    note = " ".join(["", *ignored, HOW_TO_RAISE.strip()]) if ignored else ""
    if cart.max_total is not None and total > cart.max_total:
        raise DomainError("over_max_total", f"Not added: the cart would be ₹{total}, over the ₹{cart.max_total} "
                          f"limit the user stated.{note}", total=total, max_total=cart.max_total)
    if cart.max_eta_minutes is not None and eta > cart.max_eta_minutes:
        raise DomainError("over_max_eta", f"Not added: delivery would take {eta} min, over the "
                          f"{cart.max_eta_minutes} min limit.{note}", eta_minutes=eta)
    out = _save(db, user, cart, quantities)
    out.warnings.extend(ignored)
    return out


def _save(db: Session, user: UserCtx, cart: Cart, quantities: dict[str, int]) -> CartOut:
    _write_items(cart, quantities)
    cart.version += 1
    db.flush()
    db.expire(cart, ["items"])
    return build_cart(db, user, cart)


def clear_cart(db: Session, user: UserCtx) -> CartOut:
    """Empty the cart and forget per-order limits. Stated allergies are kept."""
    cart = lock_cart(db, user.id)
    cart.items.clear()
    cart.diet = cart.max_total = cart.max_eta_minutes = cart.max_sweet = None
    cart.version += 1
    db.flush()
    return build_cart(db, user, cart)
