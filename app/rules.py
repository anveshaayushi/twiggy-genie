"""Pure business rules: no database, no framework. Everything safety-related is decided here."""

import math
import re
from datetime import UTC, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
CITY_ALIASES = {
    "bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi",
    "madras": "Chennai", "poona": "Pune",
}

KNOWN_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
# Words people actually say, mapped to the dataset's labels. When unsure, block more.
ALLERGEN_ALIASES = {
    "nut": ["peanut", "tree_nut"], "treenut": ["tree_nut"], "cashew": ["tree_nut"], "almond": ["tree_nut"],
    "groundnut": ["peanut"], "milk": ["dairy"], "lactose": ["dairy"], "wheat": ["gluten"],
    "soya": ["soy"], "soybean": ["soy"], "prawn": ["shellfish"], "shrimp": ["shellfish"],
    "crab": ["shellfish"], "seafood": ["shellfish", "fish"],
}

# Higher number = stricter. A request can move a user up this ladder, never down.
DIET_RANK = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
DIET_ALIASES = {"non-veg": "nonveg", "non veg": "nonveg", "vegetarian": "veg", "non-vegetarian": "nonveg"}


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalize_city(value: str) -> str | None:
    key = value.strip().lower()
    return CITY_ALIASES.get(key) or next((c for c in CITIES if c.lower() == key), None)


def normalize_diet(value: str) -> str:
    key = value.strip().lower()
    return DIET_ALIASES.get(key, key)


def normalize_allergens(values: list[str] | None) -> list[str]:
    found: set[str] = set()
    for raw in values or []:
        word = re.sub(r"[\s\-]+", "_", raw.strip().lower())
        if not word:
            continue
        if word not in KNOWN_ALLERGENS and word not in ALLERGEN_ALIASES and word.endswith("s"):
            word = word[:-1]  # "peanuts" -> "peanut"
        found.update(ALLERGEN_ALIASES.get(word, [word]))
    return sorted(found)


def stricter_diet(*diets: str | None) -> str:
    return max((d for d in diets if d), key=DIET_RANK.__getitem__)


def violation(dish, diet: str, allergens: list[str]) -> str | None:
    """Why this dish must not be ordered, or None if it is safe."""
    hits = sorted(set(dish.allergens) & set(allergens))
    # The data has no label for e.g. "fish" or "sesame", so the dish name is the only evidence left.
    hits += [
        a for a in allergens
        if a not in KNOWN_ALLERGENS and re.search(rf"\b{re.escape(a.replace('_', ' '))}\b", dish.name, re.I)
    ]
    if hits:
        return f"contains {', '.join(hits)}"
    if diet in ("veg", "jain") and dish.veg_type != "veg":
        return f"not vegetarian ({dish.veg_type})"
    if diet == "jain" and not dish.jain_friendly:
        return "not Jain-friendly"
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return "non-vegetarian"
    return None


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine: straight-line distance on a sphere."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def eta_minutes(prep_minutes: int, km: float, kmph: float) -> int:
    return prep_minutes + math.ceil(km / kmph * 60)


def within_hours(open_hours: str, now: datetime) -> bool:
    """open_hours is "HH:MM-HH:MM" in IST and may wrap past midnight ("18:00-02:00")."""
    opens, closes = (time.fromisoformat(part) for part in open_hours.split("-"))
    current = now.astimezone(IST).time()
    if opens <= closes:
        return opens <= current < closes
    return current >= opens or current < closes


_MONEY = re.compile(
    r"\b(?:under|below|within|less than|max(?:imum)?(?: of)?|budget(?: of)?)\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d{2,5})\b(?!\s*(?:min|km|g\b|gm|gram|cal|%))", re.IGNORECASE)
_MINUTES = re.compile(r"\b(?:in|within|under)\s+(\d{1,3})\s*(?:min\b|mins\b|minutes\b)", re.IGNORECASE)


def stated_limits(message: str) -> dict[str, int]:
    """Price and time limits written plainly in a message. A backstop for when the model drops them."""
    found = {}
    if money := _MONEY.search(message):
        found["max_total"] = int(money.group(1))
    if minutes := _MINUTES.search(message):
        found["max_eta_minutes"] = int(minutes.group(1))
    return found
