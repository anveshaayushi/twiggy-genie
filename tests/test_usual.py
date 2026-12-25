"""'Your usual': taken from the user's own past orders, and never a shortcut around a check or a yes."""

import httpx
from conftest import find_dish
from sqlalchemy import select
from test_agent import ScriptedModel, chat, of, prepare, server  # noqa: F401  (fixtures)

from app.db import session_scope
from app.models import Restaurant
from app.schemas import ProfileIn
from app.services import cart, orders, users
from app.services.usual import usual_orders


def order(user, dish_id, quantity=1):
    with session_scope() as db:
        cart.add_to_cart(db, user, dish_id, quantity=quantity)
    with session_scope() as db:
        preview = orders.preview_order(db, user)
    with session_scope() as db:
        return orders.place_order(db, user, preview.confirmation_id)


def usual(user):
    with session_scope() as db:
        return usual_orders(db, user)


def test_the_most_repeated_order_comes_first_and_cancelled_ones_do_not_count(make_user):
    _, user = make_user()
    assert usual(user) == []
    often = find_dish()
    once = find_dish(where=lambda d: d.restaurant_id != often.restaurant_id)
    order(user, often.id)
    order(user, often.id)
    order(user, once.id)
    first, second = usual(user)
    assert (first.items[0].dish_id, first.times_ordered) == (often.id, 2)
    assert (second.items[0].dish_id, second.times_ordered) == (once.id, 1)

    cancelled = order(user, once.id, quantity=2)
    with session_scope() as db:
        orders.cancel_order(db, user, cancelled.order_id)
    assert [u.items[0].quantity for u in usual(user)] == [1, 1]


def test_a_new_allergy_removes_the_usual_that_contains_it(make_user):
    token, user = make_user()
    dairy = find_dish(where=lambda d: "dairy" in d.allergens)
    order(user, dairy.id)
    assert usual(user)
    with session_scope() as db:
        users.update_profile(db, user.id, ProfileIn(diet="nonveg", allergens=["dairy"], city=user.city))
    with session_scope() as db:
        assert usual_orders(db, users.authenticate(db, token)) == []


def test_each_user_sees_only_their_own_and_must_be_signed_in(server, make_user):  # noqa: F811
    _, url = server
    token, user = make_user()
    other, _ = make_user()
    order(user, find_dish().id)
    get = lambda t: httpx.get(f"{url}/api/usual", headers={"Authorization": f"Bearer {t}"})  # noqa: E731
    assert len(get(token).json()) == 1
    assert get(other).json() == []
    assert httpx.get(f"{url}/api/usual").status_code == 401


def test_asking_for_the_usual_tells_the_model_what_it_is_and_places_nothing(chat):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat("yes")
    prepare(chat.model)
    events = chat("get me my usual")
    system = chat.model.last_messages[0]["content"]
    assert find_dish().id in system and "past orders" in system
    assert of(events, "preview") and len(chat.orders()) == 1  # still waiting for a yes
    chat.model.replies = []


def test_a_usual_asked_from_one_restaurant_never_offers_another(chat):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat("yes")
    mine = find_dish().restaurant.name
    with session_scope() as db:
        other = db.scalars(select(Restaurant.name).where(Restaurant.name != mine).order_by(Restaurant.id)).first()

    for asked, expected in ((mine, True), (other, False)):
        prepare(chat.model)
        chat(f"my usual from {asked}")
        system = chat.model.last_messages[0]["content"]
        assert (find_dish().id in system) is expected
        assert ("This user has no past order from" in system) is not expected
    assert len(chat.orders()) == 1
