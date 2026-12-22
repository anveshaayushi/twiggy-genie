from datetime import datetime
from types import SimpleNamespace

import pytest

from app import rules


def dish(name="Dish", veg_type="veg", jain=False, allergens=()):
    return SimpleNamespace(name=name, veg_type=veg_type, jain_friendly=jain, allergens=list(allergens))


def test_diet_ladder():
    egg, chicken, potato = dish(veg_type="egg"), dish(veg_type="nonveg"), dish(jain=False)
    assert rules.violation(egg, "veg", []) and rules.violation(egg, "jain", [])
    assert rules.violation(egg, "eggetarian", []) is None
    assert rules.violation(chicken, "eggetarian", [])
    assert rules.violation(potato, "jain", []) and rules.violation(potato, "veg", []) is None
    assert rules.stricter_diet("veg", None, "nonveg") == "veg"


def test_allergen_words_are_normalised():
    assert rules.normalize_allergens(["Peanuts", "tree nuts", "Milk", "eggs"]) == ["dairy", "egg", "peanut", "tree_nut"]
    assert rules.normalize_allergens(["nuts"]) == ["peanut", "tree_nut"]


def test_unlisted_allergen_is_matched_on_the_name():
    assert rules.violation(dish("Fish Fry", "nonveg"), "nonveg", ["fish"])
    assert rules.violation(dish("Jeera Rice"), "nonveg", ["fish"]) is None


def test_opening_hours_wrap_past_midnight():
    def at(hour):
        return datetime(2026, 12, 22, hour, 0, tzinfo=rules.IST)

    assert rules.within_hours("18:00-02:00", at(23)) and rules.within_hours("18:00-02:00", at(1))
    assert not rules.within_hours("18:00-02:00", at(12))
    assert not rules.within_hours("10:00-23:00", at(3))


def test_city_aliases():
    assert rules.normalize_city(" bombay ") == "Mumbai"
    assert rules.normalize_city("Goa") is None


def test_limits_written_in_the_message():
    spicy = rules.stated_limits("spicy under 300 that arrives in 30 minutes")
    assert spicy == {"max_total": 300, "max_eta_minutes": 30}
    assert rules.stated_limits("a dessert below ₹150") == {"max_total": 150}
    assert rules.stated_limits("something within 20 mins") == {"max_eta_minutes": 20}
    assert rules.stated_limits("10 paneer biryanis for the office") == {}


@pytest.mark.parametrize("terms,labels", [
    (["peanut butter"], ["peanut"]),
    (["I am allergic to shellfish and fish"], ["fish", "shellfish"]),
    (["peanuts, cashews and milk"], ["dairy", "peanut", "tree_nut"]),
    (["lactose intolerant"], ["dairy"]),
    (["none", "no allergies", ""], []),
    (["sesame seeds"], ["sesame"]),
    (["coconut"], ["coconut"]),  # not a tree nut just because it ends in "nut"
])
def test_free_text_allergies(terms, labels):
    assert rules.normalize_allergens(terms) == labels
    assert rules.normalize_allergens(labels) == labels  # stored labels stay the same if read again


@pytest.mark.parametrize("message,limits", [
    ("something within 30-40 minutes", {"max_eta_minutes": 40}),
    ("delivered within 24 hours", {}),
    ("food for less than 10 people", {}),
    ("under 300 each", {}),
    ("under 400 calories", {}),
    ("within 500 meters", {}),
    ("in half an hour", {"max_eta_minutes": 30}),
    ("dinner under 45 mts", {"max_eta_minutes": 45}),
    ("within 500", {"max_total": 500}),
    ("budget is 1,500", {"max_total": 1500}),
    ("kuch spicy, 300 ke andar", {"max_total": 300}),
])
def test_limits_are_read_only_when_clear(message, limits):
    assert rules.stated_limits(message) == limits
