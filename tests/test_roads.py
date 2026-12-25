"""Road distance is off by default. Switched on, it comes from a saved table and never needs a map service."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import roads, rules
from app.config import Settings, get_settings

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import road_distances  # noqa: E402

PLACE = SimpleNamespace(id="R001", city="Bengaluru", lat=13.00, lng=77.60)


@pytest.fixture
def table(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "road_distance", True)

    def write(content):
        path = tmp_path / "road_km.json"
        if content is not None:
            path.write_text(json.dumps(content))
        monkeypatch.setattr(roads, "TABLE", path)
        roads._table.cache_clear()

    yield write
    roads._table.cache_clear()


SAVED = {"detour": 1.4, "cities": {"Bengaluru": {"lat": 12.97, "lng": 77.59, "km": {"R001": 7.5}}}}


def test_straight_line_is_the_default():
    assert Settings.model_fields["road_distance"].default is False


def test_the_saved_road_distance_is_used_from_the_delivery_point(table):
    table(SAVED)
    assert roads.travel_km(12.97, 77.59, PLACE) == 7.5


def test_another_address_gets_the_typical_detour(table):
    table(SAVED)
    straight = rules.distance_km(12.90, 77.50, PLACE.lat, PLACE.lng)
    assert roads.travel_km(12.90, 77.50, PLACE) == pytest.approx(straight * 1.4)


def test_without_a_table_or_switched_off_it_is_the_straight_line(table, monkeypatch):
    straight = rules.distance_km(12.97, 77.59, PLACE.lat, PLACE.lng)
    table(None)
    assert roads.travel_km(12.97, 77.59, PLACE) == pytest.approx(straight)
    table(SAVED)
    monkeypatch.setattr(get_settings(), "road_distance", False)
    assert roads.travel_km(12.97, 77.59, PLACE) == pytest.approx(straight)


def test_the_fetch_script_asks_once_per_city_and_drops_impossible_routes():
    places = [{"id": "R1", "city": "Pune", "lat": 18.50, "lng": 73.80},
              {"id": "R2", "city": "Pune", "lat": 18.60, "lng": 73.90},
              {"id": "R3", "city": "Pune", "lat": 18.40, "lng": 73.90}]
    asked = []

    def answer(url):
        asked.append(url)
        return {"code": "Ok", "distances": [[15000], [None], [10]]}

    built = road_distances.build(places, get=answer, pause=0)
    assert len(asked) == 1 and "sources=1;2;3&destinations=0" in asked[0]
    assert built["cities"]["Pune"]["km"] == {"R1": 15.0} and built["detour"] > 1
