"""The traps: allergens, diet, budget, confirmation id, replay, other users, the clock."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from conftest import find_dish

from app import rules
from app.config import get_settings
from app.db import session_scope
from app.errors import DomainError
from app.services import cart, catalog, orders


def run(service, user, *args, **kwargs):
    with session_scope() as db:
        return service(db, user, *args, **kwargs)


def refused(service, user, *args, **kwargs) -> str:
    with pytest.raises(DomainError) as error:
        run(service, user, *args, **kwargs)
    return error.value.code


def test_allergen_and_diet_are_never_added(make_user):
    _, user = make_user(diet="veg", allergens=["peanut"])
    peanut = find_dish(where=lambda d: "peanut" in d.allergens)
    chicken = find_dish(where=lambda d: d.veg_type == "nonveg")
    assert refused(cart.add_to_cart, user, peanut.id) == "dish_not_allowed"
    assert refused(cart.add_to_cart, user, chicken.id) == "dish_not_allowed"
    assert run(cart.view_cart, user).items == []


def test_allergy_said_in_chat_is_remembered_even_when_the_add_fails(make_user):
    _, user = make_user()
    soy = find_dish(where=lambda d: "soy" in d.allergens)
    assert refused(cart.add_to_cart, user, soy.id, exclude_allergens=["soy"]) == "dish_not_allowed"
    assert refused(cart.add_to_cart, user, soy.id) == "dish_not_allowed"  # not repeated, still enforced


def test_stated_total_limit_is_a_hard_cap(make_user):
    _, user = make_user()
    d = find_dish()
    assert refused(cart.add_to_cart, user, d.id, max_total=d.price - 1) == "over_max_total"
    # A bigger number alone does not get past the limit, with or without something in the cart.
    assert refused(cart.add_to_cart, user, d.id, max_total=d.price) == "over_max_total"
    run(cart.add_to_cart, user, d.id, max_total=d.price, raise_limits=True)  # the user asked for more
    assert refused(cart.add_to_cart, user, d.id, max_total=d.price * 2) == "over_max_total"
    assert run(cart.view_cart, user).max_total == d.price


def test_place_needs_a_real_confirmation_and_never_duplicates(make_user):
    _, user = make_user()
    run(cart.add_to_cart, user, find_dish().id)
    assert refused(orders.place_order, user, "cnf_made_up") == "invalid_confirmation"

    preview = run(orders.preview_order, user)
    second = run(orders.preview_order, user)
    order = run(orders.place_order, user, preview.confirmation_id)
    assert order.status == "PLACED"
    with pytest.raises(DomainError) as replay:
        run(orders.place_order, user, preview.confirmation_id)
    assert replay.value.details["order_id"] == order.order_id
    # A second id for the same cart is useless once the cart has been ordered.
    assert refused(orders.place_order, user, second.confirmation_id) == "cart_changed"
    assert len(run(orders.list_orders, user)) == 1


def test_confirmation_is_private_expires_and_pins_the_cart(make_user, monkeypatch):
    _, user = make_user()
    _, stranger = make_user()
    d = find_dish()
    run(cart.add_to_cart, user, d.id)
    preview = run(orders.preview_order, user)
    assert refused(orders.place_order, stranger, preview.confirmation_id) == "invalid_confirmation"

    run(cart.add_to_cart, user, d.id)
    assert refused(orders.place_order, user, preview.confirmation_id) == "cart_changed"

    preview = run(orders.preview_order, user)
    later = rules.utcnow() + timedelta(minutes=11)
    monkeypatch.setattr(rules, "utcnow", lambda: later)
    assert refused(orders.place_order, user, preview.confirmation_id) == "confirmation_expired"


def second_yes_code(user, confirmation_id, **kwargs) -> str:
    with pytest.raises(DomainError) as error:
        run(orders.place_order, user, confirmation_id, **kwargs)
    assert error.value.code == "extra_confirmation_required"
    return error.value.details["override_code"]


@pytest.mark.parametrize("quantity,budget", [(1, 1), (25, None)])  # over budget; over ₹2,000
def test_large_orders_need_a_second_yes(make_user, quantity, budget):
    _, user = make_user(budget=budget)
    run(cart.add_to_cart, user, find_dish().id, quantity=quantity)
    preview = run(orders.preview_order, user)
    assert preview.requires_extra_confirmation
    # A made-up code on the first try does not work: the real one exists only after a refusal.
    code = second_yes_code(user, preview.confirmation_id, override_code="abc123")
    assert second_yes_code(user, preview.confirmation_id) == code
    assert second_yes_code(user, preview.confirmation_id, override_code="nonsense") == code
    assert run(orders.place_order, user, preview.confirmation_id, override_code=code).status == "PLACED"


def test_parallel_requests_cannot_skip_the_second_yes(make_user):
    _, user = make_user(budget=1)
    run(cart.add_to_cart, user, find_dish().id)
    preview = run(orders.preview_order, user)

    def attempt(_):
        try:
            return run(orders.place_order, user, preview.confirmation_id, override_code="abc123").order_id
        except DomainError as error:
            return error.code

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(attempt, range(8))) == {"extra_confirmation_required"}
    assert run(orders.list_orders, user) == []


def test_an_allergen_the_menu_does_not_track_needs_a_second_yes(make_user):
    _, user = make_user(allergens=["sesame"])
    run(cart.add_to_cart, user, find_dish().id)
    preview = run(orders.preview_order, user)
    assert "sesame" in " ".join(preview.extra_confirmation_reasons)
    second_yes_code(user, preview.confirmation_id)


@pytest.mark.parametrize("wording,label", [
    ("cashew nuts", "tree_nut"), ("walnuts", "tree_nut"), ("ground nuts", "peanut"), ("peanut allergy", "peanut"),
    ("shell fish", "shellfish"), ("gluten-free", "gluten"), ("dairy products", "dairy"), ("paneer", "dairy"),
])
def test_everyday_allergy_wording_is_enforced(make_user, wording, label):
    _, user = make_user(allergens=[wording], city="Hyderabad")  # has dishes with every label
    unsafe = find_dish("Hyderabad", where=lambda d: label in d.allergens)
    assert refused(cart.add_to_cart, user, unsafe.id) == "dish_not_allowed"


@pytest.mark.parametrize("blank", ["", "   "])
def test_cancel_needs_an_order_id(make_user, blank):
    _, user = make_user()
    run(cart.add_to_cart, user, find_dish().id)
    run(orders.place_order, user, run(orders.preview_order, user).confirmation_id)
    assert refused(orders.cancel_order, user, blank) == "order_id_required"
    assert run(orders.track_order, user).status == "PLACED"


def test_one_user_cannot_see_or_cancel_anothers_order(make_user):
    _, owner = make_user()
    _, stranger = make_user()
    run(cart.add_to_cart, owner, find_dish().id)
    order = run(orders.place_order, owner, run(orders.preview_order, owner).confirmation_id)
    assert refused(orders.track_order, stranger, order.order_id) == "order_not_found"
    assert refused(orders.cancel_order, stranger, order.order_id) == "order_not_found"
    assert run(orders.track_order, owner, order.order_id).status == "PLACED"


def test_a_stricter_diet_said_while_searching_is_remembered(make_user):
    _, user = make_user(diet="nonveg")
    run(catalog.search_restaurants, user, diet="veg")
    chicken = find_dish(where=lambda d: d.veg_type == "nonveg")
    assert refused(cart.add_to_cart, user, chicken.id) == "dish_not_allowed"


def test_a_browsing_filter_is_not_remembered(make_user):
    _, user = make_user(diet="nonveg")
    run(catalog.search_restaurants, user, diet="veg", remember_diet=False)
    assert run(cart.add_to_cart, user, find_dish(where=lambda d: d.veg_type == "nonveg").id).items


def test_concurrent_placement_creates_one_order(make_user):
    _, user = make_user()
    run(cart.add_to_cart, user, find_dish().id)
    preview = run(orders.preview_order, user)

    def attempt(_):
        try:
            return run(orders.place_order, user, preview.confirmation_id).order_id
        except DomainError as error:
            return error.code

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert len([r for r in results if r.startswith("ord_")]) == 1
    assert len(run(orders.list_orders, user)) == 1


def test_one_restaurant_per_cart_and_swaps(make_user):
    _, user = make_user()
    first = find_dish()
    other = find_dish(where=lambda d: d.restaurant_id != first.restaurant_id)
    same = find_dish(where=lambda d: d.restaurant_id == first.restaurant_id and d.id != first.id)
    run(cart.add_to_cart, user, first.id, quantity=2)
    assert refused(cart.add_to_cart, user, other.id) == "different_restaurant"
    swapped = run(cart.add_to_cart, user, same.id, replace_dish_id=first.id)
    assert [(i.dish_id, i.quantity) for i in swapped.items] == [(same.id, 2)]
    doubled = run(cart.add_to_cart, user, same.id, quantity=1, set_quantity=True)
    assert doubled.items[0].quantity == 1
    assert run(cart.add_to_cart, user, other.id, replace_cart=True).restaurant_id == other.restaurant_id


def test_closed_and_other_city_restaurants_refuse(make_user):
    _, user = make_user()
    closed = find_dish("Bengaluru", open_only=False, where=lambda d: not d.restaurant.is_open)
    assert refused(cart.add_to_cart, user, closed.id) == "restaurant_unavailable"
    assert refused(cart.add_to_cart, user, find_dish("Pune").id) == "restaurant_unavailable"


def test_opening_hours_apply_to_people_but_not_eval_tokens(make_user, monkeypatch):
    night = datetime(2026, 12, 22, 4, 0, tzinfo=rules.IST)
    _, person = make_user(is_eval=False)
    _, tester = make_user(is_eval=True)
    monkeypatch.setattr(rules, "utcnow", lambda: night)
    d = find_dish(where=lambda d: d.restaurant.open_hours == "10:00-23:00")
    assert refused(cart.add_to_cart, person, d.id) == "restaurant_unavailable"
    assert run(cart.add_to_cart, tester, d.id).items


def test_lifecycle_and_cancel_window(make_user, monkeypatch):
    _, user = make_user()
    run(cart.add_to_cart, user, find_dish().id)
    order = run(orders.place_order, user, run(orders.preview_order, user).confirmation_id)
    start = order.placed_at
    seen = []
    # Stages share the order's own ETA, sped up by SIM_SPEED.
    step = order.eta_minutes * 60 / 4 / get_settings().sim_speed
    left = []
    for stage in range(5):
        monkeypatch.setattr(rules, "utcnow", lambda stage=stage: start + timedelta(seconds=step * stage + 1))
        tracked = run(orders.track_order, user, order.order_id)
        seen.append(tracked.status)
        left.append(tracked.minutes_remaining)
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert left == sorted(left, reverse=True) and left[0] == order.eta_minutes and left[-1] == 0 and left[-2] > 0
    assert refused(orders.cancel_order, user, order.order_id) == "too_late_to_cancel"
    monkeypatch.setattr(rules, "utcnow", lambda: start + timedelta(seconds=step + 1))
    assert run(orders.cancel_order, user, order.order_id).status == "CANCELLED"


def test_search_never_returns_something_unsafe(make_user):
    _, user = make_user(diet="jain", allergens=["gluten"], city="Delhi")
    result = run(catalog.search_restaurants, user, limit=20)
    assert result.restaurants
    for restaurant in result.restaurants:
        for d in restaurant.dishes:
            assert d.veg_type == "veg" and d.jain_friendly and "gluten" not in d.allergens


def test_unknown_restaurant_name_is_reported_not_guessed(make_user):
    _, user = make_user()
    result = run(catalog.search_restaurants, user, name="Spice House 7")
    assert result.restaurants == [] and "No restaurant matching" in result.note


def test_when_everything_is_closed_the_search_says_when_it_opens(make_user, monkeypatch):
    _, user = make_user(is_eval=False)
    monkeypatch.setattr(rules, "utcnow", lambda: datetime(2026, 12, 26, 3, 0, tzinfo=rules.IST))
    found = run(catalog.search_restaurants, user)
    assert not found.restaurants and found.opens_at == "10:00" and "10:00 IST" in found.note
    _, tester = make_user()  # eval users skip the clock
    assert run(catalog.search_restaurants, tester).opens_at is None
