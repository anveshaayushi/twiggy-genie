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

# Read in this order, and matched words are removed, so "peanut butter" is not also read as dairy.
# When unsure, block more.
_ALLERGEN_WORDS = [
    (r"\bpeanut ?butters?\b|\bground ?nuts?\b|\bpea ?nut\w*|\bmoong ?phali\b|\bmungfali\b|मूंगफली", ["peanut"]),
    (r"\btree ?nuts?\b|\bcashew\w*(?: ?nuts?\b)?|\bkaju\b|\balmond\w*|\bbadam\b|\bwal ?nut\w*|\bpista\w*"
     r"|\bhazel ?nut\w*|\bpecans?\b|\bmacadamias?\b|\bpine ?nuts?\b|काजू|बादाम", ["tree_nut"]),
    (r"\bshell ?fish\w*|\bprawns?\b|\bshrimps?\b|\bcrabs?\b|\blobsters?\b|\bcrustaceans?\b|\bjhinga\b", ["shellfish"]),
    (r"\bsea ?foods?\b", ["shellfish", "fish"]),
    (r"\bdairy\w*|\blactose\w*|\bbutter ?milk\b|\bmilk\w*|\bpaneer\b|\bcheese\b|\bbutter\b|\bghee\b|\bcurd\b"
     r"|\byogh?urt\b|\bdahi\b|\bcream\b|\bcasein\b|\bwhey\b|\bmalai\b|\bkhoa\b|\bmawa\b|दूध|पनीर|घी", ["dairy"]),
    (r"\bgluten\w*|\bwheat\w*|\bmaida\b|\bbarley\b|\brye\b|\batta\b|\bsuji\b|\bsooji\b|\bsemolina\b"
     r"|\brava\b|\bco?eliacs?\b|गेहूं", ["gluten"]),
    (r"\beggs?\b|\banda\b|अंडा|अंडे", ["egg"]),
    (r"\bsoy ?a? ?beans?\b|\bsoya?\b|\btofu\b|सोया", ["soy"]),
    (r"\bnuts?\b", ["peanut", "tree_nut"]),
]
# Words that carry no food meaning in "I am allergic to ...". Whatever else is left is kept as an allergen.
_FILLER = set("""a allergen allergens allergic allergies allergy am an and any anything are at avoid bad be can cannot
    cant contain containing contains do dont eat eating food foods for free from get had has have i in intolerance
    intolerant is it items kind kindly me mild my na nil no none not nothing of oil on or please products reaction
    sauce seed seeds sensitive sensitivity severe severely strictly the to too type very with without based""".split())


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
    """Turn free text ("cashew nuts", "gluten-free", "allergic to shell fish") into allergen labels.

    Words we do not recognise are kept: they are checked against dish names, and because the menu data
    does not track them, an order then needs a second yes.
    """
    found: set[str] = set()
    for raw in values or []:
        text = " ".join(re.sub(r"[^\w\s\u0900-\u097F]+|_", " ", raw.lower()).split())
        for pattern, labels in _ALLERGEN_WORDS:
            text, hits = re.subn(pattern, " ", text)
            if hits:
                found.update(labels)
        for said in text.split():
            word = said[:-1] if len(said) > 3 and said.endswith("s") else said
            if len(word) > 2 and not {said, word} & _FILLER and not word.isdigit():
                found.add(word)
    return sorted(found)


def unlisted(allergens: list[str]) -> list[str]:
    """Allergens the menu data has no label for, so we cannot promise a dish is free of them."""
    return [a for a in allergens if a not in KNOWN_ALLERGENS]


def stricter_diet(*diets: str | None) -> str:
    return max((d for d in diets if d), key=DIET_RANK.__getitem__)


def violation(dish, diet: str, allergens: list[str]) -> str | None:
    """Why this dish must not be ordered, or None if it is safe."""
    hits = sorted(set(dish.allergens) & set(allergens))
    # The data has no label for e.g. "fish" or "sesame", so the dish name is the only evidence left.
    hits += [a for a in unlisted(allergens) if re.search(rf"\b{re.escape(a)}(?:e?s)?\b", dish.name, re.I)]
    if hits:
        return f"contains {', '.join(hits)}"
    if diet in ("veg", "jain") and dish.veg_type != "veg":
        return f"is not vegetarian ({dish.veg_type})"
    if diet == "jain" and not dish.jain_friendly:
        return "is not Jain-friendly"
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return "is non-vegetarian"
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


_CUE = (r"\b(under|below|within|less than|not more than|no more than|at most|up ?to|max(?:imum)?(?: of)?"
        r"|budget(?: of| is)?)")
_CURRENCY = r"(?:₹|rs\.?|inr|rupees?)"
_NUMBER = r"(\d+(?:,\d{3})*)(?![\d,]*\d)"
_PER_ITEM = r"(?!\s*(?:/|each\b|per\b|a head\b|apiece\b))"  # "300 each" is not a limit on the total
_OTHER_UNIT = (r"(?!\s*(?:-|–|to\b)\s*\d)(?!\s*(?:%|(?:min|mins|mts|minutes?|h|hrs?|hours?|secs?|seconds?|days?|weeks?"
               r"|km|kms|m|meters?|metres?|g|gm|gms|grams?|kg|ml|cals?|kcal|calories|people|persons?|pax|ppl|pieces?"
               r"|pcs|plates?|servings?|items?|stars?|rating)\b))")
_MONEY_WITH_CURRENCY = [
    re.compile(rf"{_CUE}\s*{_CURRENCY}\s*{_NUMBER}{_PER_ITEM}", re.I),
    re.compile(rf"{_CUE}\s*{_NUMBER}\s*(?:₹|(?:rs|inr|rupees?|bucks)\b){_PER_ITEM}", re.I),
]
_MONEY_BARE = re.compile(rf"{_CUE}\s*{_NUMBER}{_PER_ITEM}{_OTHER_UNIT}", re.I)
_MONEY_HINGLISH = re.compile(rf"{_NUMBER}\s*(?:₹|rs|rupees|rupaye)?\s*(?:ke andar|se kam|tak)\b", re.I)
_MINUTES = re.compile(
    r"\b(?:in|within|under|less than)\s+(?:\d{1,3}\s*(?:-|–|to)\s*)?(\d{1,3})\s*(?:min|mins|mts|minutes)\b", re.I)
_HOUR = re.compile(r"\b(?:in|within|under|less than)\s+(half an|an|one|1)\s+hour\b", re.I)


def stated_limits(message: str) -> dict[str, int]:
    """Price and time limits written plainly in a message. A backstop for when the model drops them.

    It only acts when the meaning is clear: a wrong limit would block a good order.
    """
    def number(text: str) -> int:
        return int(text.replace(",", ""))

    money = [number(m.group(2)) for pattern in _MONEY_WITH_CURRENCY for m in pattern.finditer(message)]
    for match in _MONEY_BARE.finditer(message):
        value = number(match.group(2))
        # A bare small number is more likely a count or a time than rupees.
        if value >= (100 if match.group(1).lower() == "within" else 50):
            money.append(value)
    money += [v for m in _MONEY_HINGLISH.finditer(message) if (v := number(m.group(1))) >= 50]

    found = {}
    if money := [v for v in money if 0 < v <= 1_000_000]:
        found["max_total"] = min(money)
    if minutes := _MINUTES.search(message):
        found["max_eta_minutes"] = int(minutes.group(1))
    elif hour := _HOUR.search(message):
        found["max_eta_minutes"] = 30 if hour.group(1).lower().startswith("half") else 60
    return found
