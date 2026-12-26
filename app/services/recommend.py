"""What to suggest right now, from the time of day, the weather and what this user has ordered before.

Plain scoring, no model: the same facts always give the same picks, and every reason shown is one of the facts
used to score. It only reads. Nothing is added to a cart, and only dishes this user may order right now are shown.
"""

from collections import Counter
from datetime import datetime
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, taste
from app.models import Cart, Dish, GroupOrder, Order, Restaurant
from app.schemas import PickOut, RecommendOut, WeatherOut
from app.services import cart as cart_service
from app.services import catalog
from app.services.users import UserCtx
from app.services.weather import Weather

# What tends to be eaten when, by words in the dish name.
MEAL_DISHES = {
    "breakfast": ("idli", "dosa", "vada", "upma", "paratha", "khichdi", "chole bhature"),
    "lunch": ("thali", "biryani", "rice", "dal", "curry", "masala", "bowl", "salad", "khichdi"),
    "evening snack": ("chaat", "puri", "vada pav", "dabeli", "roll", "bhaji", "manchurian", "tikka", "vada"),
    "dinner": ("biryani", "butter chicken", "paneer", "rogan josh", "dal", "curry", "noodles", "thali", "masala"),
    "late night": ("roll", "noodles", "fried rice", "brownie", "gulab jamun", "biryani"),
}
RAINY = ("vada", "bhaji", "sambar", "noodles", "manchurian", "khichdi", "gulab jamun", "chole")
COOLING = ("salad", "custard", "rasmalai", "lemon rice", "idli", "bowl")
WARMING = ("biryani", "curry", "rogan josh", "butter chicken", "khichdi", "gulab jamun", "masala", "noodles")
HOT_FROM, COOL_TO = 32, 20  # degrees Celsius
PICKS = 4


def meal_at(hour: int) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "evening snack"
    return "dinner" if 19 <= hour < 23 else "late night"


def greeting_at(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    return "Good evening" if 17 <= hour < 23 else "Hello, night owl"


def _weather_fit(name: str, spice: int, weather: Weather | None) -> str | None:
    if not weather:
        return None
    has = lambda words: any(w in name for w in words)  # noqa: E731
    if weather.wet and (has(RAINY) or spice >= 4):
        return "Warm pick for a rainy day"
    if weather.temp_c >= HOT_FROM and has(COOLING) and spice <= 2:
        return f"Easy on a {weather.temp_c}° day"
    if weather.temp_c <= COOL_TO and (has(WARMING) or spice >= 4):
        return f"Warming at {weather.temp_c}°"
    return None


def taste_memory(db: Session, user_id: str) -> dict:
    """What this user's own past orders say they like. Cancelled and group orders do not count."""
    shared = select(GroupOrder.order_id).where(GroupOrder.order_id.is_not(None))
    orders = db.scalars(select(Order).where(Order.user_id == user_id, Order.cancelled_at.is_(None),
                                            Order.id.not_in(shared))
                        .order_by(Order.placed_at.desc()).limit(50)).unique().all()
    memory = {"orders": len(orders), "cuisines": Counter(), "dishes": Counter(), "restaurants": Counter(),
              "spice": None, "spend": None}
    if not orders:
        return memory
    ids = {item.dish_id for order in orders for item in order.items}
    spice = {d.id: d.spice_level for d in db.scalars(select(Dish).where(Dish.id.in_(ids)))}
    for order in orders:
        memory["cuisines"][order.restaurant.cuisine] += 1
        memory["restaurants"][order.restaurant_id] += 1
        memory["dishes"].update(item.name for item in order.items)
    hot = [spice[i.dish_id] for order in orders for i in order.items if i.dish_id in spice]
    memory["spice"] = sum(hot) / len(hot) if hot else None
    memory["spend"] = median(order.total for order in orders)
    return memory


def recommend(db: Session, user: UserCtx, *, now: datetime | None = None, weather: Weather | None = None,
              limit: int = PICKS) -> RecommendOut:
    local = (now or rules.utcnow()).astimezone(rules.IST)
    meal = meal_at(local.hour)
    cart = db.get(Cart, user.id)
    diet, allergens = cart_service.effective_limits(user, cart)
    caps = [x for x in (cart.max_total, user.budget) if x is not None]
    price_cap = min(caps) if caps else None
    memory = taste_memory(db, user.id)

    restaurants = db.scalars(select(Restaurant).where(Restaurant.city == user.city).order_by(Restaurant.id)).all()
    open_now = {r.id: r for r in restaurants if not catalog.unavailable_reason(user, r)}
    scored = []
    for dish in db.scalars(select(Dish).where(Dish.restaurant_id.in_(open_now)).order_by(Dish.id)):
        place = open_now[dish.restaurant_id]
        eta = catalog.eta_for(user, place, dish.prep_minutes)
        if (rules.violation(dish, diet, allergens) or taste.sweeter_than(dish.name, cart.max_sweet)
                or (price_cap is not None and dish.price > price_cap)
                or (cart.max_eta_minutes is not None and eta > cart.max_eta_minutes)):
            continue
        name = dish.name.lower()
        score, reasons = dish.rating + place.rating - eta / 60, []
        if times := memory["dishes"][dish.name]:
            score += 1.0
            reasons.append(f"You've had this {times} time{'s' if times > 1 else ''}")
        elif times := memory["cuisines"][place.cuisine]:
            reasons.append(f"You've ordered {place.cuisine} {times} time{'s' if times > 1 else ''}")
        score += min(memory["cuisines"][place.cuisine], 3) * 0.7 + (0.3 if memory["restaurants"][place.id] else 0)
        if memory["spice"] is not None and abs(dish.spice_level - memory["spice"]) <= 1:
            score += 0.5
        if memory["spend"] and dish.price > memory["spend"] * 1.5:
            score -= 1.5
        if any(word in name for word in MEAL_DISHES[meal]):
            score += 2.0
            reasons.append(f"Fits {meal}")
        if reason := _weather_fit(name, dish.spice_level, weather):
            score += 1.5
            reasons.append(reason)
        reasons.append(f"Rated {dish.rating:.1f}")
        scored.append((-score, dish.price, dish.id, dish, place, eta, reasons))

    picks, places, names, cuisines = [], set(), set(), Counter()
    for *_, dish, place, eta, reasons in sorted(scored, key=lambda row: row[:3]):
        kind = dish.name.split(" (")[0]  # "Kadai Paneer (Combo)" is still Kadai Paneer
        if place.id in places or kind in names or cuisines[place.cuisine] >= 2:
            continue  # variety: one dish per restaurant, no repeats, at most two of a cuisine
        places.add(place.id)
        names.add(kind)
        cuisines[place.cuisine] += 1
        picks.append(PickOut(dish=catalog.dish_out(dish, diet, allergens, eta), restaurant_id=place.id,
                             restaurant_name=place.name, cuisine=place.cuisine, reasons=reasons[:3]))
        if len(picks) == limit:
            break

    return RecommendOut(
        greeting=greeting_at(local.hour), meal=meal, city=user.city, diet_applied=diet, allergens_excluded=allergens,
        budget=price_cap, past_orders=memory["orders"],
        favourite_cuisine=memory["cuisines"].most_common(1)[0][0] if memory["cuisines"] else None,
        weather=WeatherOut(temp_c=weather.temp_c, condition=weather.condition) if weather else None, picks=picks,
    )
