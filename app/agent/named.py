"""Which dishes a message asks for by name, so the app can say when an order does not have them.

The names come from the menus themselves. A model may put something else in the cart and not mention it;
this check is what makes sure the user hears about it before saying yes.
"""

import re
from functools import lru_cache

from sqlalchemy import select

from app.db import session_scope
from app.models import Dish, Restaurant

_BRACKETS = re.compile(r"\s*\([^)]*\)")
# Said just before a dish, these mean the user is not asking for it.
_NOT_WANTED = re.compile(
    r"\b(?:no|not|without|instead of|other than|remove|drop|swap|replace|except|cancel|had|hate|"
    r"allergic to|don'?t (?:want|like|add))\b[^,.;!?]{0,20}$", re.I)
_NOT_WANTED_AFTER = re.compile(r"^\s*(?:nahi|nahin|mat)\b", re.I)

# "from Tandoor Palace 99" / "Tandoor Palace 99 se". Every restaurant here is a few words and a number, and the
# words between are never ones like "under" or "the" ("from somewhere under 200" names no restaurant).
_WORD = (r"(?:(?!(?:under|below|over|for|in|on|at|to|of|till|within|around|and|or|with|max|upto|than|a|an|the|any|some|"
         r"my|your|this|that|another|last|next|sector|block|phase|cart|order)\b)[a-z']+)")
_FROM_PLACE = re.compile(rf"\bfrom\s+((?:{_WORD}\s+){{1,3}}\d+)\b(?!\s*(?:pm|am|min|rs|rupee))")
_PLACE_SE = re.compile(rf"\b((?:{_WORD}\s+){{0,2}}(?:cafe|co|corner|express|hub|darbar|house|point|kitchen|junction|"
                       r"palace|dhaba|restaurant)\s+\d+)\s+se\b")


@lru_cache(maxsize=1)
def _places() -> tuple[str, ...]:
    """Restaurant names, with and without their number. "Dosa Cafe 21" does not ask for a dosa."""
    with session_scope() as db:
        names = {n.lower() for n in db.scalars(select(Restaurant.name).distinct())}
    return tuple(sorted(names | {re.sub(r"\s*\d+$", "", n) for n in names}, key=len, reverse=True))


@lru_cache(maxsize=1)
def _phrases() -> tuple[str, ...]:
    """Dish names, their last two words ("chicken biryani") and a few words that name a dish on their own."""
    with session_scope() as db:
        names = {_BRACKETS.sub("", n).strip().lower() for n in db.scalars(select(Dish.name).distinct())}
    tails = {" ".join(n.split()[-2:]) for n in names if len(n.split()) > 2}
    heads = {word for word in ("biryani", "dosa") if any(word in n.split() for n in names)}
    return tuple(sorted(names | tails | heads, key=lambda p: (-len(p), p)))


@lru_cache(maxsize=1)
def dish_names() -> tuple[str, ...]:
    """Every dish on any menu, without sizes: what the model is allowed to mention."""
    with session_scope() as db:
        return tuple(sorted({_BRACKETS.sub("", n).strip() for n in db.scalars(select(Dish.name).distinct())}))


def unknown_place(message: str) -> str:
    """A restaurant the message orders from that does not exist, or an empty string."""
    text = " ".join(message.lower().split())
    numbered = [n for n in _places() if n[-1:].isdigit()]
    for match in [*_FROM_PLACE.finditer(text), *_PLACE_SE.finditer(text)]:
        asked = match.group(1)
        if not any(asked.endswith(name) for name in numbered) and not _NOT_WANTED.search(text[:match.start()]):
            return asked
    return ""


def other_place(message: str, ordered_from: str) -> str:
    """The restaurant the message asks for, when the order is from a different one. Empty when it is not."""
    text = " ".join(message.lower().split())
    asked = []
    for name in _places():
        lead = "" if name[-1:].isdigit() else r"(?<=from )"  # "sweet corner" alone may not mean the restaurant
        for match in re.finditer(rf"{lead}\b{re.escape(name)}\b", text):
            if not _NOT_WANTED.search(text[:match.start()].removesuffix("from ")):
                asked.append(name)
        text = re.sub(rf"\b{re.escape(name)}\b", "#", text)
    ordered = ordered_from.lower()
    if not asked or any(ordered == a or ordered.startswith(a + " ") for a in asked):
        return ""
    return asked[0]


def named_dishes(message: str) -> list[str]:
    text = message.lower().replace("\u2019", "'").replace("biriyani", "biryani")
    for place in _places():
        text = text.replace(place, "#")
    found = []
    for phrase in _phrases():
        for match in reversed(list(re.finditer(rf"\b{re.escape(phrase)}(?:s|es)?\b", text))):
            wanted = not (_NOT_WANTED.search(text[:match.start()]) or _NOT_WANTED_AFTER.match(text[match.end():]))
            if wanted and phrase not in found:
                found.append(phrase)
            # Blank it out, so a shorter name inside it is not counted a second time.
            text = text[:match.start()] + "#" * len(match.group()) + text[match.end():]
    return found
