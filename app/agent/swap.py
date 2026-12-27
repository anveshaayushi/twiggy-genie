"""Changing one dish in the cart, read from the user's own words.

The model may choose what comes in, but not which dish leaves: that is whatever the user named. If they name
something that is not in the cart, nothing changes and Genie asks one question.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from app.agent.named import dish_names, named_dishes

_SWAP = re.compile(r"\b(?:swap|replace|switch|exchange|change)\s+(?:out\s+)?(?!(?:to|from|over)\b)"
                   r"(?P<out>[a-z0-9][a-z0-9'() -]{0,50}?)\s+(?:for|with|to|into|by)\b(?P<in>.*)")
_REMOVE = re.compile(r"\b(?:remove|delete|drop|take out)\s+(?P<out>[a-z][a-z'() -]{0,50})"
                     r"|\btake\s+(?P<out2>[a-z][a-z' -]{0,50}?)\s+out\b")
_INSTEAD = re.compile(r"\binstead of\s+(?P<out>[a-z][a-z' -]{0,50})")
_JAGAH = re.compile(r"(?P<out>[a-z][a-z' -]{0,50}?)\s+(?:ki jagah|ke badle)\b(?P<in>.*)")
_HATAO = re.compile(r"(?P<out>[a-z][a-z' -]{0,50}?)\s+(?:ko\s+)?(?:hata|nikal|nikaal)\w*")
_MAKE_IT = re.compile(r"\bmake (?:it|that) (?:a bit |a little )?(?:less|not so|more) (?:spicy|hot)\b"
                      r"|\bmake (?:it|that) (?:milder|spicier)\b")

_PRONOUNS = {"it", "that", "this", "that one", "this one", "isko", "ise", "usko", "the dish", "that dish"}
_SKIP = {"the", "my", "your", "that", "this", "those", "these", "any", "a", "an", "one", "some", "of", "out", "ko",
         "wala", "wali"}
# Words in dish names that say nothing about which dish is meant.
_NOT_FOOD = {"veg", "special", "regular", "large", "combo", "coastal"}

_MILDER = re.compile(r"\b(?:less|not so|not as|not too|not very)\s+(?:spicy|hot|teekha|tikha)\b|\bmild(?:er)?\b"
                     r"|\bkam\s+(?:teekha|tikha|teekhi|spicy|mirch\w*)\b|कम\s*(?:तीखा|तीखी|मिर्च)", re.I)
_SPICIER = re.compile(r"\bspicier\b|\bmore (?:spicy|hot)\b|\bzyada\s+(?:teekha|tikha|spicy)\b"
                      r"|(?:ज़्यादा|ज्यादा) तीखा", re.I)

# What may follow "for" when the user leaves the choice to Genie ("something less spicy, under 300").
_OPEN = set("""something anything some a an any the one dish item option food thing else other another bit little
    slightly much less not so too very more as mild milder spicy spicier hot teekha tikha kam zyada mirch please pls
    plz instead with that is which and me can you could kuch koi aur kar do dena dijiye wala under below within in
    rs rupees min mins minutes i need it want my budget time limit delivery deliver get keep but must only
    max""".split())

_AND = re.compile(r"\b(?:and|also|plus|aur)\b|&", re.I)
# A figure the user gave for how many. Prices and minutes are not counts.
QUANTITY_SAID = re.compile(
    r"(?<![₹\d])\b(?:[1-9]|1\d|20|two|three|four|five|six|seven|eight|nine|ten|teen|chaar?|paanch)\b"
    r"(?!\s*(?:min|mins|minutes|hours?|rs|rupees?|₹|/-))|\b(?:one|ek|do)\s+(?:plates?|portions?)\b"
    r"|\bfor (?:just |only )?(?:one|ek|a single)\b(?!\s+(?:that|which|of)\b)", re.I)


def _one(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


@lru_cache(maxsize=1)
def _food() -> frozenset[str]:
    """Every word that helps name a dish on some menu."""
    words = {_one(w) for name in dish_names() for w in re.findall(r"[a-z]+", name.lower())}
    return frozenset(words - _NOT_FOOD)


def name_words(name: str) -> set[str]:
    return {_one(w) for w in re.findall(r"[a-z]+", name.lower())}


@dataclass
class Change:
    kind: str  # "swap" or "remove"
    words: set[str]  # the food words naming the dish that leaves; empty for "it"
    phrase: str  # that dish as the user wrote it
    incoming: str | None = None  # what follows "for"; None when the sentence does not put it there


def _named(segment: str, *, from_end: bool = False, run: bool = False) -> tuple[set[str], str] | None:
    """The dish words in a stretch of the message, ({}, "it") for a pronoun, or None if it is not about a dish."""
    tokens = segment.split()
    if " ".join(tokens) in _PRONOUNS:
        return set(), "it"
    if "and" in tokens and not run:
        return None  # two dishes at once: the model reads that
    if from_end:
        tokens = tokens[::-1]
    picked = []
    for token in tokens:
        if _one(token) in _food():
            picked.append(token)
        elif run and (picked or token not in _SKIP):
            break
    if not picked:
        return None
    if from_end:
        picked = picked[::-1]
    return {_one(t) for t in picked}, " ".join(picked)


def read(message: str) -> Change | None:
    """What the message asks to take out of the cart, if it names a dish (or "it")."""
    text = " ".join(message.lower().replace("\u2019", "'").replace("biriyani", "biryani").split()).strip(" .!?।")
    if m := _SWAP.search(text):
        if found := _named(m["out"]):
            return Change("swap", *found, incoming=m["in"])
    if m := _JAGAH.search(text):
        if found := _named(m["out"], from_end=True, run=True):
            return Change("swap", *found, incoming=m["in"])
    if m := _INSTEAD.search(text):
        if found := _named(m["out"], run=True):
            return Change("swap", *found)
    if _MAKE_IT.search(text):
        return Change("swap", set(), "it", incoming="")
    if m := _HATAO.search(text):
        if found := _named(m["out"], from_end=True, run=True):
            return Change("remove", *found)
    if m := _REMOVE.search(text):
        if found := _named(m["out"] or m["out2"], run=True):
            return Change("remove", *found)
    return None


def matching(change: Change, items: list[dict]) -> list[dict]:
    """The cart lines the change could mean. A pronoun can mean any of them."""
    return [i for i in items if change.words <= name_words(i["name"])]


def spice_direction(message: str) -> int:
    """-1 when the message asks for something milder, 1 for something spicier, 0 otherwise."""
    return -1 if _MILDER.search(message) else 1 if _SPICIER.search(message) else 0


def left_to_genie(change: Change) -> bool:
    """True when nothing after "for" asks for more than code can check: a dish by name, or nothing particular."""
    if change.incoming is None:
        return False
    asked = {word for dish in named_dishes(change.incoming) for word in name_words(dish)}
    words = re.findall(r"[a-z]+", change.incoming.replace("'", ""))
    return all(w in _OPEN or _one(w) in asked for w in words)


def is_the_extra(message: str, dish_name: str) -> bool:
    """"Swap the paneer for a dal and add a rice": the rice is named only after "and", so it replaces nothing."""
    parts = _AND.split(message.lower(), maxsplit=1)
    if len(parts) < 2:
        return False
    named = [any(all(w in dish_name.lower() for w in n.split()) for n in named_dishes(part)) for part in parts]
    return named[1] and not named[0]
