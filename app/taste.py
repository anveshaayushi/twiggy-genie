"""How sweet and how tangy a dish usually is: 0 not at all, 1 a little, 2 clearly, 3 very.

The dataset has no such field, so these are judged by hand from the dish name. They are estimates of taste,
not a sugar measurement, and nothing that keeps a user safe may depend on them.
"""

import re

_SIZE = re.compile(r"\s*\((?:combo|large|regular|special)\)\s*$")

_LEVELS = {  # name: (sweet, tangy)
    "aloo paratha": (0, 0),
    "bhel puri": (1, 2),
    "butter chicken": (1, 1),
    "chettinad chicken": (0, 1),
    "chicken kathi roll": (0, 1),
    "chilli paneer": (0, 1),
    "chocolate brownie": (3, 0),
    "chole bhature": (0, 1),
    "crab masala": (0, 1),
    "dabeli": (2, 2),
    "dal makhani": (0, 0),
    "egg biryani": (0, 0),
    "egg fried rice": (0, 0),
    "fish fry": (0, 1),
    "fruit custard": (2, 0),
    "grilled chicken bowl": (0, 0),
    "gulab jamun": (3, 0),
    "hyderabadi chicken biryani": (0, 0),
    "idli sambar": (0, 2),
    "jeera rice": (0, 0),
    "kadai paneer": (0, 1),
    "kung pao chicken": (1, 2),
    "lemon rice": (0, 3),
    "masala dosa": (0, 1),
    "medu vada": (0, 1),
    "millet khichdi": (0, 0),
    "mutton biryani": (0, 0),
    "mysore masala dosa": (0, 1),
    "paneer biryani": (0, 0),
    "paneer butter masala": (1, 1),
    "paneer tikka salad": (0, 1),
    "pani puri": (1, 3),
    "pav bhaji": (0, 2),
    "peanut chikki": (3, 0),
    "prawn curry": (0, 2),
    "quinoa salad": (0, 1),
    "rasmalai": (3, 0),
    "rava upma": (0, 0),
    "rogan josh": (0, 1),
    "schezwan fried rice": (0, 1),
    "sprouts chaat": (0, 2),
    "vada pav": (1, 1),
    "veg dum biryani": (0, 0),
    "veg hakka noodles": (0, 0),
    "veg manchurian": (1, 1),
    "veg thali (coastal)": (0, 1),
}


def levels(name: str) -> tuple[int | None, int | None]:
    """(sweet, tangy) for a dish name; (None, None) for a dish nobody has rated."""
    return _LEVELS.get(_SIZE.sub("", name.strip().lower()), (None, None))


def sweeter_than(name: str, limit: int | None) -> bool:
    sweet = levels(name)[0]
    return limit is not None and sweet is not None and sweet > limit
