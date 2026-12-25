"""Road distance for delivery estimates, from the table saved in data/road_km.json (scripts/road_distances.py)."""

import json
from functools import lru_cache
from pathlib import Path

from app import rules
from app.config import get_settings

TABLE = Path(__file__).resolve().parent.parent / "data" / "road_km.json"


@lru_cache(maxsize=1)
def _table() -> dict | None:
    return json.loads(TABLE.read_text()) if TABLE.exists() else None


def travel_km(lat: float, lng: float, restaurant) -> float:
    """By road from the restaurant to (lat, lng). Straight line when there is no table or it is switched off."""
    straight = rules.distance_km(lat, lng, restaurant.lat, restaurant.lng)
    table = _table()
    if not get_settings().road_distance or not table:
        return straight
    city = table["cities"].get(restaurant.city)
    if city and restaurant.id in city["km"] and rules.distance_km(lat, lng, city["lat"], city["lng"]) < 0.05:
        return city["km"][restaurant.id]
    return straight * table["detour"]  # an address the table does not cover: the typical detour seen in it
