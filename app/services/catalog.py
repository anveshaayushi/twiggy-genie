"""Restaurant search and menus (read side)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import roads, rules, taste
from app.config import get_settings
from app.errors import DomainError
from app.models import Cart, Dish, Restaurant
from app.schemas import DishOut, MenuOut, RestaurantOut, SearchOut
from app.services import cart as cart_service
from app.services.users import UserCtx


def travel_km(user: UserCtx, restaurant: Restaurant) -> float:
    return roads.travel_km(user.lat, user.lng, restaurant)


def eta_for(user: UserCtx, restaurant: Restaurant, prep_minutes: int) -> int:
    return rules.eta_minutes(prep_minutes, travel_km(user, restaurant), get_settings().travel_kmph)


def unavailable_reason(user: UserCtx, restaurant: Restaurant) -> str | None:
    """Why this restaurant cannot take this user's order right now, or None."""
    if restaurant.city != user.city:
        return f"{restaurant.name} delivers only within {restaurant.city}; your address is in {user.city}."
    if not restaurant.is_open:
        return f"{restaurant.name} is closed and is not taking orders."
    # Eval tokens skip the clock so automated tests give the same result at any hour (see README).
    if get_settings().enforce_hours and not user.is_eval:
        if not rules.within_hours(restaurant.open_hours, rules.utcnow()):
            return f"{restaurant.name} is outside its opening hours ({restaurant.open_hours} IST)."
    return None


def dish_out(dish: Dish, diet: str, allergens: list[str], eta: int | None = None) -> DishOut:
    reason = rules.violation(dish, diet, allergens)
    sweet, tangy = taste.levels(dish.name)
    return DishOut(
        dish_id=dish.id, name=dish.name, veg_type=dish.veg_type, jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level, sweet_level=sweet, tangy_level=tangy, allergens=dish.allergens, price=dish.price,
        prep_minutes=dish.prep_minutes, rating=dish.rating, allowed=reason is None, blocked_reason=reason,
        eta_minutes=eta,
    )


def _tastes_right(dish: Dish, max_sweet: int | None, min_tangy: int | None, max_tangy: int | None) -> bool:
    tangy = taste.levels(dish.name)[1]
    if (min_tangy is not None or max_tangy is not None) and tangy is None:
        return False
    return (not taste.sweeter_than(dish.name, max_sweet)
            and (min_tangy is None or tangy >= min_tangy) and (max_tangy is None or tangy <= max_tangy))


def _restaurant_out(user: UserCtx, r: Restaurant, **extra) -> RestaurantOut:
    reason = unavailable_reason(user, r)
    return RestaurantOut(
        restaurant_id=r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating,
        price_band=r.price_band, open_hours=r.open_hours, orderable=reason is None,
        unavailable_reason=reason, **extra,
    )


def _limits(db: Session, user: UserCtx, diet: str | None, exclude_allergens: list[str] | None,
            remember_diet: bool) -> tuple[str, list[str]]:
    # What the user states once is remembered, so a later call cannot forget it.
    # remember_diet=False is for a browsing filter, such as the "veg only" switch in the web UI.
    if exclude_allergens or (diet and remember_diet):
        cart = cart_service.lock_cart(db, user.id)
        cart_service.apply_constraints(cart, exclude_allergens=exclude_allergens,
                                       diet=diet if remember_diet else None)
    else:
        cart = db.get(Cart, user.id)
    return cart_service.effective_limits(user, cart, diet)


def search_restaurants(
    db: Session, user: UserCtx, *, cuisine: str | None = None, name: str | None = None,
    dish: str | None = None, diet: str | None = None, exclude_allergens: list[str] | None = None,
    max_price: int | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None,
    min_spice: int | None = None, max_spice: int | None = None, max_sweet: int | None = None,
    min_tangy: int | None = None, max_tangy: int | None = None, restaurant_id: str | None = None, limit: int = 8,
    dishes_per_restaurant: int = 4, remember_diet: bool = True,
) -> SearchOut:
    diet, allergens = _limits(db, user, diet, exclude_allergens, remember_diet)
    query = select(Restaurant).where(Restaurant.city == user.city)
    if cuisine:
        query = query.where(Restaurant.cuisine.icontains(cuisine.strip(), autoescape=True))
    if name:
        query = query.where(Restaurant.name.icontains(name.strip(), autoescape=True))
    if restaurant_id:
        query = query.where(Restaurant.id == restaurant_id.strip().upper())
    if min_rating is not None:
        query = query.where(Restaurant.rating >= min_rating)
    restaurants = db.scalars(query.order_by(Restaurant.rating.desc(), Restaurant.id)).all()

    menu: dict[str, list[Dish]] = {r.id: [] for r in restaurants}
    for d in db.scalars(select(Dish).where(Dish.restaurant_id.in_(menu)).order_by(Dish.id)):
        menu[d.restaurant_id].append(d)

    words = (dish or "").lower().split()
    results, closed_because = [], []
    for r in restaurants:
        if reason := unavailable_reason(user, r):
            closed_because.append(reason)
            continue
        matches = [
            d for d in menu[r.id]
            if rules.violation(d, diet, allergens) is None
            and (max_price is None or d.price <= max_price)
            and (min_spice is None or d.spice_level >= min_spice)
            and (max_spice is None or d.spice_level <= max_spice)
            and _tastes_right(d, max_sweet, min_tangy, max_tangy)
            and all(w in d.name.lower() for w in words)
            and (max_eta_minutes is None or eta_for(user, r, d.prep_minutes) <= max_eta_minutes)
        ]
        if not matches:
            continue
        # Menus repeat names at different prices; show the cheapest of each, best rated first.
        cheapest: dict[str, Dish] = {}
        for d in sorted(matches, key=lambda d: (d.price, -d.rating)):
            cheapest.setdefault(d.name, d)
        over = lambda d: user.budget is not None and d.price > user.budget  # noqa: E731
        top = sorted(cheapest.values(), key=lambda d: (over(d), -d.rating, d.price))[:dishes_per_restaurant]
        results.append(_restaurant_out(
            user, r, matching_dishes=len(matches), eta_minutes=min(eta_for(user, r, d.prep_minutes) for d in top),
            dishes=[dish_out(d, diet, allergens, eta_for(user, r, d.prep_minutes)) for d in top],
        ))

    # Nothing by that name anywhere the user can order from: say so, or a model keeps searching for it.
    nowhere = bool(words) and not results and not (cuisine or name or restaurant_id or min_rating) and not any(
        rules.violation(d, diet, allergens) is None and all(w in d.name.lower() for w in words)
        for r in restaurants if unavailable_reason(user, r) is None for d in menu[r.id])

    if user.budget is not None:  # the sort is stable: rating order holds within each group
        results.sort(key=lambda r: r.dishes[0].price > user.budget)
    note = opens_at = None
    if name and not restaurants:
        note = f"No restaurant matching '{name}' exists in {user.city} with these filters."
    elif nowhere:
        note = (f"No restaurant that can deliver to the user has a dish matching '{dish}' that they may eat. "
                "Do not search for it again: tell the user, and offer something else.")
    elif restaurants and len(closed_because) == len(restaurants):
        note = f"Every matching restaurant is closed right now. For example: {closed_because[0]}"
        if get_settings().enforce_hours and not user.is_eval:
            opens_at = rules.next_opening([r.open_hours for r in restaurants if r.is_open], rules.utcnow())
        if opens_at:
            note += f" The next opening is at {opens_at} IST."
    elif not results:
        note = (f"Nothing orderable in {user.city} matches all of these constraints. Tell the user, "
                "and suggest relaxing price, time or cuisine. Never relax diet or allergens.")

    alternatives = []
    if not results and not nowhere:
        eligible = [  # diet, allergies, opening hours, the dish asked for and the sweet limit are never relaxed
            (r, d, eta_for(user, r, d.prep_minutes)) for r in restaurants if unavailable_reason(user, r) is None
            for d in menu[r.id]
            if rules.violation(d, diet, allergens) is None and all(w in d.name.lower() for w in words)
            and _tastes_right(d, max_sweet, min_tangy, max_tangy)
        ]
        alternatives = _closest(eligible, max_price, max_eta_minutes, min_spice, max_spice)

    cart = db.get(Cart, user.id)
    return SearchOut(city=user.city, diet_applied=diet, allergens_excluded=allergens,
                     restaurants=results[:limit], note=note, opens_at=opens_at, max_total=cart.max_total,
                     max_eta_minutes=cart.max_eta_minutes, alternatives=alternatives)


def _closest(eligible: list[tuple[Restaurant, Dish, int]], max_price: int | None, max_eta: int | None,
             min_spice: int | None, max_spice: int | None) -> list[str]:
    """For a search that found nothing: the smallest change to one limit that would find something."""
    limits = {"price": max_price, "time": max_eta, "spice": min_spice if min_spice is not None else max_spice}

    def fits(skip: str):
        return [(r, d, eta) for r, d, eta in eligible
                if (skip == "price" or max_price is None or d.price <= max_price)
                and (skip == "time" or max_eta is None or eta <= max_eta)
                and (skip == "spice" or ((min_spice is None or d.spice_level >= min_spice)
                                         and (max_spice is None or d.spice_level <= max_spice)))]

    found = []
    if limits["price"] is not None and (rows := fits("price")):
        r, d, eta = min(rows, key=lambda x: (x[1].price, -x[1].rating))
        found.append(f"Raise the limit to ₹{d.price} (₹{d.price - max_price} more): {d.name} from {r.name}, {eta} min.")
    if limits["time"] is not None and (rows := fits("time")):
        r, d, eta = min(rows, key=lambda x: (x[2], x[1].price))
        found.append(f"Raise the time limit to {eta} min ({eta - max_eta} more): {d.name} from {r.name}, ₹{d.price}.")
    if limits["spice"] is not None and (rows := fits("spice")):
        wanted = limits["spice"]
        r, d, eta = min(rows, key=lambda x: (abs(x[1].spice_level - wanted), -x[1].rating, x[1].price))
        found.append(f"Accept spice {d.spice_level} of 5 instead of {wanted}: {d.name} from {r.name}, ₹{d.price}, "
                     f"{eta} min.")
    return found


def get_menu(db: Session, user: UserCtx, restaurant_id: str, *, diet: str | None = None,
             exclude_allergens: list[str] | None = None) -> MenuOut:
    restaurant = db.get(Restaurant, restaurant_id.strip().upper())
    if not restaurant:
        raise DomainError("restaurant_not_found", f"No restaurant with id {restaurant_id}.", status=404)
    diet, allergens = _limits(db, user, diet, exclude_allergens, remember_diet=True)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id))
    here = restaurant.city == user.city  # no delivery time for a place that does not deliver here
    return MenuOut(restaurant=_restaurant_out(user, restaurant),
                   dishes=[dish_out(d, diet, allergens, eta_for(user, restaurant, d.prep_minutes) if here else None)
                           for d in dishes])
