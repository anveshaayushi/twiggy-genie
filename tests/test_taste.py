"""Sweet and tangy levels, the search filters that use them, and the sweet limit a user states."""

import json
from pathlib import Path

import pytest

from app import rules, taste
from app.db import session_scope
from app.errors import DomainError
from app.services import cart as cart_service
from app.services import catalog, orders
from tests.conftest import find_dish

DISHES = json.loads((Path(__file__).resolve().parent.parent / "data" / "dishes.json").read_text())


def test_every_dish_in_the_dataset_is_rated():
    assert [d["name"] for d in DISHES if None in taste.levels(d["name"])] == []
    assert all(0 <= level <= 3 for d in DISHES for level in taste.levels(d["name"]))


def test_size_suffixes_share_one_rating():
    assert taste.levels("Gulab Jamun (Combo)") == taste.levels("gulab jamun") == (3, 0)
    assert taste.levels("Something New") == (None, None)


@pytest.mark.parametrize("message,limit", [
    ("no sugar please", 0), ("something sugar free", 0), ("no sweets", 1), ("nothing sweet", 1),
    ("meetha nahi chahiye", 1), ("dinner, but not too sweet", 2), ("keep me away from a sugar rush", 2),
    ("no sugar rush please", 2), ("less sugar", 2), ("kam meetha", 2), ("set a sweet limit", 2),
    ("something sweet", None), ("swap it for something less sweet", None), ("how sweet is it?", None),
    ("sweet is fine", None), ("remove the sweet limit", None), ("no sweet limit", None),
])
def test_reading_a_sweet_limit(message, limit):
    assert rules.stated_sweet_limit(message) == limit


@pytest.mark.parametrize("message,lifted", [
    ("sweet is fine", True), ("desserts are ok now", True), ("meetha chalega", True),
    ("remove the sweet limit", True), ("I don't care about a sugar rush", True),
    ("is something sweet ok?", False), ("sweet is not fine", False), ("not too sweet", False),
])
def test_lifting_a_sweet_limit(message, lifted):
    assert rules.drops_sweet_limit(message) is lifted


def search(user, **filters):
    with session_scope() as db:
        found = catalog.search_restaurants(db, user, limit=20, **filters)
    return [d for r in found.restaurants for d in r.dishes]


def test_search_filters_by_taste(make_user):
    _, user = make_user()
    assert {d.sweet_level for d in search(user, cuisine="Desserts")} >= {3}
    mild = search(user, cuisine="Desserts", max_sweet=2)
    assert mild and all(d.sweet_level <= 2 for d in mild)
    assert search(user, cuisine="Desserts", max_sweet=1) == []
    tangy = search(user, min_tangy=2)
    assert tangy and all(d.tangy_level >= 2 for d in tangy)
    gentle = search(user, max_tangy=0)
    assert gentle and all(d.tangy_level == 0 for d in gentle)


def test_the_saved_sweet_limit_holds_at_add_and_preview(make_user):
    _, user = make_user()
    sweet = find_dish(name="Gulab Jamun")
    with session_scope() as db:
        cart_service.add_to_cart(db, user, sweet.id)
    with session_scope() as db:
        cart_service.lock_cart(db, user.id).max_sweet = 2  # said after the dish was already in
    with session_scope() as db:
        assert any("sweeter" in w for w in cart_service.view_cart(db, user).warnings)
    with pytest.raises(DomainError) as refused, session_scope() as db:
        orders.preview_order(db, user)
    assert refused.value.code == "too_sweet"
    with pytest.raises(DomainError) as refused, session_scope() as db:
        cart_service.add_to_cart(db, user, sweet.id)
    assert refused.value.code == "too_sweet"
    with session_scope() as db:
        cleared = cart_service.clear_cart(db, user)
    assert cleared.max_sweet is None
