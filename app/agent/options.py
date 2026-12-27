"""When an order cannot be had as asked: checked ways out, each changing one thing the user may change.

Diet, allergies and the sweet limit are never offered. Every option is checked with the same rules the server
applies, nothing is changed until the user picks one, and the server checks it all again then.
"""

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, taste
from app.agent.named import named_dishes
from app.models import Cart, Dish, Restaurant
from app.services import cart as cart_service
from app.services import catalog
from app.services.users import UserCtx

MAX_OPTIONS = 3
_COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5}
_COUNT = rf"(\d{{1,2}}|{'|'.join(_COUNTS)})"
_FOR = re.compile(rf"\bfor\s+{_COUNT}\b(?!\s*(?:min|mins|minutes|hour|rs|rupees?|₹))", re.I)
_PLATES = re.compile(rf"\b{_COUNT}\s+(?:plates?|portions?)\b", re.I)


def _count(word: str) -> int:
    return _COUNTS.get(word.lower()) or (int(word) if word.isdigit() else 0)


def requested_quantity(message: str) -> int:
    """How many portions the message asks for: "two masala dosas", "for 3", "2 plate". 1 when it does not say."""
    text = message.lower()
    for dish in named_dishes(message):
        before = re.search(rf"(?<!you )(?<!to )\b{_COUNT}\s+(?:plates?\s+(?:of\s+)?|portions?\s+(?:of\s+)?)?"
                           rf"{re.escape(dish)}", text)
        if before and 0 < (n := _count(before[1])) <= 20:
            return n
    for pattern in (_PLATES, _FOR):
        if (m := pattern.search(text)) and 0 < (n := _count(m[1])) <= 20:
            return n
    return 1


@dataclass
class Want:
    """What the user asked for, apart from the limits."""

    quantity: int = 1
    dishes: list[str] = field(default_factory=list)  # names from their own words
    cuisine: str | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    dish_id: str | None = None  # the dish that did not fit, when there was one
    replaces: str | None = None  # in a swap, the cart dish that leaves: it is neither priced nor offered again


@dataclass
class _Row:
    restaurant: Restaurant
    dish: Dish
    eta: int


def _named(dish: Dish, names: list[str]) -> bool:
    return not names or any(all(word in dish.name.lower() for word in n.split()) for n in names)


def _rows(db: Session, user: UserCtx, cart: Cart, want: Want) -> tuple[list[_Row], int]:
    """(every dish that could be ordered next to what stays in the cart, what that already costs)."""
    diet, allergens = cart_service.effective_limits(user, cart)
    leaving = next((item.dish for item in cart.items if item.dish_id == want.replaces), None)
    # Items already in the cart stay: an option must fit around them, from the same restaurant.
    others = [item for item in cart.items if item.dish_id not in (want.dish_id, want.replaces)]
    base = sum(item.dish.price * item.quantity for item in others)
    prep = max((item.dish.prep_minutes for item in others), default=0)
    # A swap stays with the restaurant of the dish it replaces.
    here = leaving.restaurant_id if leaving else others[0].dish.restaurant_id if others else None
    # A dessert does not stand in for a main dish.
    no_sweets = leaving is not None and (taste.levels(leaving.name)[0] or 0) < 2

    query = select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == user.city).order_by(Dish.id)
    return [_Row(r, d, catalog.eta_for(user, r, max(d.prep_minutes, prep)))
            for d, r in db.execute(query).all()
            if (here is None or r.id == here) and catalog.unavailable_reason(user, r) is None
            and not (leaving and d.id == leaving.id) and not (no_sweets and (taste.levels(d.name)[0] or 0) >= 2)
            and rules.violation(d, diet, allergens) is None and not taste.sweeter_than(d.name, cart.max_sweet)], base


def swaps(db: Session, user: UserCtx, want: Want, max_total: int | None, max_eta: int | None) -> list[dict]:
    """Dishes that can take the place of `want.replaces` inside every limit, best rated first."""
    rows, base = _rows(db, user, db.get(Cart, user.id), want)
    fits = [r for r in rows if _named(r.dish, want.dishes)
            and (want.min_spice is None or r.dish.spice_level >= want.min_spice)
            and (want.max_spice is None or r.dish.spice_level <= want.max_spice)
            and (max_total is None or base + r.dish.price * want.quantity <= max_total)
            and (max_eta is None or r.eta <= max_eta)]
    return [{"dish_id": r.dish.id, "name": r.dish.name, "spice_level": r.dish.spice_level}
            for r in sorted(fits, key=lambda r: (-r.dish.rating, r.dish.price, r.eta, r.dish.id))]


def find(db: Session, user: UserCtx, want: Want, max_total: int | None, max_eta: int | None) -> list[dict]:
    """Up to three options, or none when something already fits as asked (then nothing is impossible)."""
    cart = db.get(Cart, user.id)
    rows, base = _rows(db, user, cart, want)
    cuisine = (want.cuisine or "").strip().lower()

    def asked(row: _Row) -> bool:
        return _named(row.dish, want.dishes) and (not cuisine or cuisine in row.restaurant.cuisine.lower())

    def total(row: _Row, qty: int) -> int:
        return base + row.dish.price * qty

    def affordable(row: _Row, qty: int) -> bool:
        return max_total is None or total(row, qty) <= max_total

    def in_time(row: _Row) -> bool:
        return max_eta is None or row.eta <= max_eta

    def spiced(row: _Row) -> bool:
        return ((want.min_spice is None or row.dish.spice_level >= want.min_spice)
                and (want.max_spice is None or row.dish.spice_level <= want.max_spice))

    qty = max(1, want.quantity)
    pool = [r for r in rows if asked(r)]
    if not pool or any(affordable(r, qty) and in_time(r) and spiced(r) for r in pool):
        return []  # nothing by that name is a different problem, and something fitting is no problem

    found: list[dict] = []

    def add(change: str, row: _Row, count: int, **raised: int) -> None:
        amount, what = total(row, count), f"{count} × {row.dish.name} from {row.restaurant.name}"
        say = {"price": f"Raise my limit to ₹{amount} for {what}",
               "time": f"Raise my time limit to {row.eta} minutes for {what}",
               "quantity": f"Make it {what} instead of {qty}",
               "dish": f"Have {what} instead",
               "spice": f"Spice {row.dish.spice_level} of 5 is fine: {what}"}[change]
        replaces = bool(cart.items) and cart.items[0].dish.restaurant_id != row.restaurant.id
        found.append({"change": change, "say": say + (" (this replaces your cart)" if replaces else ""),
                      "dish_id": row.dish.id, "name": row.dish.name, "restaurant_name": row.restaurant.name,
                      "restaurant_id": row.restaurant.id,
                      "quantity": count, "total": amount, "eta_minutes": row.eta,
                      "from_dish_id": want.replaces or want.dish_id,
                      **raised})

    def best(candidates: list[_Row], key) -> _Row | None:
        return min(candidates, key=key, default=None)

    if max_total is not None:
        row = best([r for r in pool if in_time(r) and spiced(r)], lambda r: (total(r, qty), -r.dish.rating, r.eta))
        if row and total(row, qty) > max_total:
            add("price", row, qty, max_total=total(row, qty))
    if max_eta is not None:
        row = best([r for r in pool if affordable(r, qty) and spiced(r)], lambda r: (r.eta, total(r, qty)))
        if row and row.eta > max_eta:
            add("time", row, qty, max_eta_minutes=row.eta)
    if qty > 1 and max_total is not None:
        fewer = [(min(qty - 1, (max_total - base) // r.dish.price), r) for r in pool if in_time(r) and spiced(r)]
        fewer = [(n, r) for n, r in fewer if n >= 1]
        if fewer:
            n, row = min(fewer, key=lambda x: (-x[0], -x[1].dish.rating, x[1].dish.price))
            add("quantity", row, n)
    if want.dishes:
        kinds = {r.restaurant.cuisine for r in rows if _named(r.dish, want.dishes)}
        swaps = [r for r in rows if not _named(r.dish, want.dishes) and affordable(r, qty) and in_time(r)
                 and spiced(r) and (not kinds or r.restaurant.cuisine in kinds)]
        row = best(swaps, lambda r: (-r.dish.rating, r.dish.price, r.eta))
        if row:
            add("dish", row, qty)
    wanted_spice = want.min_spice if want.min_spice is not None else want.max_spice
    if wanted_spice is not None and not want.replaces:  # a swap for milder food cannot settle for spicier
        row = best([r for r in pool if affordable(r, qty) and in_time(r) and not spiced(r)],
                   lambda r: (abs(r.dish.spice_level - wanted_spice), -r.dish.rating, total(r, qty)))
        if row:
            add("spice", row, qty)
    return found[:MAX_OPTIONS]


def fitting(db: Session, user: UserCtx, want: Want, max_total: int | None, max_eta: int | None) -> str:
    """When something does fit as asked: one line naming it, for the model to add instead."""
    cart = db.get(Cart, user.id)
    diet, allergens = cart_service.effective_limits(user, cart)
    query = select(Dish, Restaurant).join(Restaurant).where(Restaurant.city == user.city)
    rows = [(d, r, catalog.eta_for(user, r, d.prep_minutes)) for d, r in db.execute(query).all()
            if catalog.unavailable_reason(user, r) is None and rules.violation(d, diet, allergens) is None
            and not taste.sweeter_than(d.name, cart.max_sweet) and _named(d, want.dishes)]
    rows = [(d, r, eta) for d, r, eta in rows
            if (max_total is None or d.price * want.quantity <= max_total) and (max_eta is None or eta <= max_eta)]
    if not rows:
        return ""
    d, r, eta = min(rows, key=lambda x: (-x[0].rating, x[0].price, x[2]))
    return (f" This fits every limit: {d.name}, dish_id {d.id}, at {r.name}, {want.quantity} × ₹{d.price}, "
            f"{eta} min.")


_ORDINALS = {"1": 0, "option 1": 0, "first": 0, "the first one": 0, "first one": 0, "pehla": 0, "pehla wala": 0,
             "2": 1, "option 2": 1, "second": 1, "the second one": 1, "second one": 1, "doosra": 1,
             "doosra wala": 1, "3": 2, "option 3": 2, "third": 2, "the third one": 2, "third one": 2, "teesra": 2}


def picked(offered: list[dict] | None, message: str, numbered: bool = False) -> dict | None:
    """The option the message chooses: the button's own words, or its number when a numbered list was shown."""
    if not offered:
        return None
    said = " ".join(message.lower().split()).strip(" .!।")
    for option in offered:
        if said == option["say"].lower():
            return option
    index = _ORDINALS.get(said) if numbered else None  # elsewhere "1" may mean one portion
    return offered[index] if index is not None and index < len(offered) else None


def told(offered: list[dict], hindi: bool, blocked: str) -> tuple[str, str]:
    """(the whole reply, the reply without the list for a screen that shows buttons)."""
    brief = (f"{blocked}, isliye maine kuch nahi badla. Inmein se ek chunein:" if hindi else
             f"{blocked}, so I changed nothing. These work, each changing one thing:")
    lines = [f"{n}. {o['say']} (₹{o['total']}, {o['eta_minutes']} min)" for n, o in enumerate(offered, 1)]
    return "\n".join([brief, *lines]), brief
