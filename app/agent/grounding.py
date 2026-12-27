"""Tool arguments the user never asked for.

A model may narrow a search on its own ("vegetarian and spicy" becomes cuisine Healthy) and then report that
nothing exists. Here a search keeps only the cuisine the user's words point to, and a search that finds nothing
is run once more with only what the user did say. Diet, allergies, the sweet limit, and any price or time limit
the user gave are never touched.
"""

import re
from functools import lru_cache

from sqlalchemy import select

from app import rules
from app.agent.named import _places, named_dishes
from app.db import session_scope
from app.models import Dish, Restaurant

# Words that ask for a cuisine outright: its name, or a dish only that cuisine sells.
_ASKED = {
    "south indian": r"south[\s-]?indian|साउथ इंडियन|dosa|idli|vada\b(?!\s+pav)|upma|sambh?ar|chettinad|डोसा|इडली",
    "chinese": r"chinese|चाइनीज|noodles?|hakka|manchurian|s[cz]h?e[sz][wu]an|kung pao|fried rice|chill?i paneer|नूडल",
    "biryani": r"bir[iy]+ani|बिरयानी",
    "street food": r"street[\s-]?food|cha+t\b|pani puri|gol ?gappa|bhel|vada pav|pav bhaji|dabeli|kathi|चाट",
    "healthy": r"healthy|salad|quinoa|millet|sprouts|bowl|हेल्दी",
    "desserts": r"desserts?|sweets?(?!\s+(?:limit|corner))|meetha|mitha|mithai|gulab|rasmalai|brownie|custard|chikki"
                r"|मीठा|मिठाई",
    "north indian": r"north[\s-]?indian|punjabi|paratha|chole|bhature|dal makhani|butter chicken|paneer butter|kadai"
                    r"|rogan josh|jeera rice",
    "seafood": r"sea[\s-]?food|fish|prawns?|crab|thali",
}
# Wishes a model may fairly read as a cuisine, but that the user can be served without it.
_IMPLIED = {"healthy": r"light\b|diet food|low[\s-]?(?:oil|cal)|halk[aei]|हल्का"}

# The other ways a search can be narrowed, and the words that show the user asked for it.
_SOFT = {
    "min_spice": r"spic|teekh|tikh|chatpat|hot\b|तीखा",
    "max_spice": r"spic|teekh|tikh|mild|bland|तीखा",
    "min_tangy": r"tang|chatpat|khatt|sour|खट्टा",
    "max_tangy": r"tang|chatpat|khatt|sour|खट्टा",
    "min_rating": r"rat(?:ed|ing)|best|top|popular|good|great|accha|acha|badh?iya",
}
_NUMBER_WORDS = {"half an hour": "30", "an hour": "60", "one hour": "60"}


def _said(history: list[dict]) -> list[str]:
    return [m["content"] for m in history if m["role"] == "user" and m.get("content")]


def _figures(messages: list[str]) -> set[int]:
    found: set[int] = set()
    for message in messages:
        text = rules.spoken_numbers(message.lower().replace(",", ""))
        for words, digits in _NUMBER_WORDS.items():
            text = text.replace(words, digits)
        found |= {int(n) for n in re.findall(r"\d+", text)} | rules.figures_said(message)
    return found


@lru_cache(maxsize=1)
def _cuisine_of() -> dict[str, str]:
    """Every dish name and the one cuisine that sells it."""
    with session_scope() as db:
        rows = db.execute(select(Dish.name, Restaurant.cuisine).join(Restaurant).distinct()).all()
    return {name.lower(): cuisine.lower() for name, cuisine in rows}


def asked_for(cuisine: str, history: list[dict], *, outright: bool = False) -> bool:
    """Does anything the user has said in this chat point to this cuisine?"""
    cuisine = cuisine.strip().lower()
    key = next((k for k in _ASKED if cuisine and (cuisine in k or k in cuisine)), None)
    if key is None:
        return False
    pattern = _ASKED[key] + ("" if outright else f"|{_IMPLIED[key]}" if key in _IMPLIED else "")
    messages = _said(history)
    if any(re.search(pattern, m, re.I) for m in messages):
        return True
    sold = _cuisine_of()
    return any(dish in name and where == key for m in messages for dish in named_dishes(m)
               for name, where in sold.items())


def stale_limits(history: list[dict], caps: dict) -> dict[str, set[int]]:
    """Price and time figures the user gave earlier and has since replaced or dropped."""
    seen: dict[str, set[int]] = {"max_total": set(), "max_eta_minutes": set()}
    for message in _said(history)[:-1]:
        changes, _ = rules.limit_changes(message, {})
        for name, value in (rules.stated_limits(message) | changes).items():
            seen[name].add(value)
    return {name: values - {caps.get(name)} for name, values in seen.items()}


def drop_stale(arguments: dict, history: list[dict], caps: dict, budget: int | None) -> dict:
    """Undo two things a model does with limits: repeating one the user has replaced, and treating the saved
    profile budget as a limit on this order (over budget only needs a second yes)."""
    out = dict(arguments)
    stale = stale_limits(history, caps)
    for name in ("max_total", "max_eta_minutes"):
        if out.get(name) in stale[name]:
            del out[name]
    if budget is not None and out.get("max_total") == budget != caps.get("max_total"):
        if budget not in _figures(_said(history)):
            del out["max_total"]
    if out.get("max_price") in stale["max_total"]:
        del out["max_price"]
    return out


def ground_search(arguments: dict, history: list[dict]) -> dict:
    """The search as the user would recognise it: without a cuisine nothing they said points to."""
    cuisine = arguments.get("cuisine")
    if isinstance(cuisine, str) and not asked_for(cuisine, history):
        return {k: v for k, v in arguments.items() if k != "cuisine"}
    return arguments


def confirmed_only(arguments: dict, history: list[dict], caps: dict, cart_dishes: list[str]) -> dict:
    """For a search that found nothing: keep only what the user asked for. Returns `arguments` itself when
    there is nothing to leave out."""
    messages = _said(history)
    text = " ".join([*messages, *cart_dishes]).lower().replace("biriyani", "biryani")
    said = " ".join(messages).lower()
    drop = set()
    if isinstance(arguments.get("cuisine"), str) and not asked_for(arguments["cuisine"], history, outright=True):
        drop.add("cuisine")
    for name in ("dish", "name"):
        words = re.findall(r"\w+", str(arguments.get(name) or "").lower())
        if words and not all(word.rstrip("s") in text for word in words):
            drop.add(name)
    drop |= {name for name, words in _SOFT.items() if name in arguments and not re.search(words, said, re.I)}
    figures = _figures(messages)
    for name, cap in (("max_price", "max_total"), ("max_eta_minutes", "max_eta_minutes")):
        if name in arguments and caps.get(cap) is None and arguments[name] not in figures:
            drop.add(name)
    if not drop:
        return arguments
    return {k: v for k, v in arguments.items() if k not in drop}


_NOT_AGREEING = re.compile(r"\b(?:not|nahi|nahin|nhi|never|too (?:long|much|expensive|costly|late))\b|n't\b", re.I)
_OTHER_UNITS = (r"(?:ml|g|gm|grams?|kg|km|kms|cals?|kcal|calories|people|persons?|pax|plates?|portions?|pieces?|pcs|"
                r"stars?|rupees? cheaper|%)")
# A figure that follows one of these is an address or a reference number, not a limit.
_ADDRESS = (r"(?:flat|sector|house|room|floor|road|street|lane|block|building|gate|wing|tower|plot|phase|"
            r"apartment|apt|order|number|no\.|pin|door)\s*(?:no\.?|number)?\s*")


def read_by_model(arguments: dict, message: str, caps: dict, understood: set[str]) -> dict[str, int]:
    """A higher limit the model understood from the latest message that the rules did not.

    Language has more ways of saying "45 is fine" than any list of patterns. So the model may move a limit up,
    but only to a figure the user wrote in this very message, in a sentence that is not a refusal or a question.
    Nothing from an earlier turn, a tool result or a restaurant's description can do it.
    """
    text = rules.spoken_numbers(message.lower().replace(",", "").replace("\u2019", "'"))
    for words, digits in _NUMBER_WORDS.items():
        text = text.replace(words, f"{digits} min")
    if _NOT_AGREEING.search(text) or text.rstrip().endswith("?"):
        return {}
    for place in _places():
        text = text.replace(place, "#")  # "Corner 85" is a name, not a price
    text = re.sub(rf"\b{_ADDRESS}\d+", "#", text)
    found = {}
    for name, unit, low, high in (("max_total", r"(?:min|mins|mts|minutes?)\b", 50, 1_000_000),
                                  ("max_eta_minutes", r"(?:₹|rs\b|rupees?)", 10, 240)):
        value = arguments.get(name)
        if (name in understood or caps.get(name) is None or not isinstance(value, int)
                or not (caps[name] < value and low <= value <= high)):
            continue
        said = re.search(rf"(?<![\d#:])\b{value}(?![\d:]|st\b|nd\b|rd\b|th\b)(?!\s*{_OTHER_UNITS}\b)(?!\s*{unit})",
                         text)
        timely = name != "max_eta_minutes" or re.search(r"\bmin|wait|\btime\b|\blate\b|hour|ghant|\bder\b", text)
        if said and timely:
            found[name] = value
    return found
