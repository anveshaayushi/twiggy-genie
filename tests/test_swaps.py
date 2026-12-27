"""Swapping a dish: the named one leaves, nothing else changes, and a dish that is not there is asked about.

The model is scripted to get it wrong in the ways a real one did: adding the new dish on top of the old one,
picking something spicier, or removing the old dish first.
"""

import json

import httpx
import pytest
from sqlalchemy import select
from test_agent import ScriptedModel, call, of, server  # noqa: F401  (fixtures)
from test_agent_quality import add, preview, text

from app.agent import swap
from app.agent.llm import Reply
from app.db import session_scope
from app.models import Dish, Restaurant

ASK = "Order one Kadai Paneer from Tadka Cafe 73 under ₹300 within 30 minutes."
SWAP = "Swap the paneer for something less spicy."


def diner(url, **profile):
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500} | profile
    token = httpx.post(f"{url}/api/eval/token", json=profile).json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def talk(server):  # noqa: F811
    app, url = server
    model = app.state.model = ScriptedModel()
    auth = diner(url)

    def say(message):
        response = httpx.post(f"{url}/api/chat", json={"message": message}, headers=auth, timeout=30)
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    say.model, say.auth, say.url = model, auth, url
    say.cart = lambda: httpx.get(f"{url}/api/cart", headers=auth).json()
    say.orders = lambda: httpx.get(f"{url}/api/orders", headers=auth).json()
    return say


def at(restaurant, name, spice=None, max_price=None):
    """A dish of one restaurant, by name."""
    with session_scope() as db:
        query = (select(Dish).join(Restaurant)
                 .where(Restaurant.name == restaurant, Dish.name.startswith(name)).order_by(Dish.price, Dish.id))
        if spice is not None:
            query = query.where(Dish.spice_level == spice)
        if max_price is not None:
            query = query.where(Dish.price <= max_price)
        return db.scalars(query).first()


def fill(talk, *adds, message="order dinner"):
    talk.model.replies = [*adds, preview()]
    return talk(message)


def lines(cart):
    return sorted((i["name"].split(" (")[0], i["quantity"]) for i in cart["items"])


def kadai():
    return at("Tadka Cafe 73", "Kadai Paneer", spice=4, max_price=300)


# --- The reported conversation -------------------------------------------------------------------------


def test_the_reported_swap_finds_the_milder_dish_that_fits_every_limit(talk):
    assert of(fill(talk, add(kadai()), message=ASK), "preview")
    calls = talk.model.calls
    events = talk(SWAP)
    assert talk.model.calls == calls  # code made the swap, so no model guess can undo it
    cart = talk.cart()
    [line] = cart["items"]
    assert line["spice_level"] < 4 and line["quantity"] == 1
    assert cart["restaurant_name"] == "Tadka Cafe 73" and cart["total"] <= 300 and cart["eta_minutes"] <= 30
    shown = of(events, "preview")[0]["preview"]
    assert shown["cart"]["items"][0]["dish_id"] == line["dish_id"]
    assert "Kadai Paneer" in text(events) and "raise" not in text(events).lower()
    assert not talk.orders()
    talk("yes")
    assert [i["dish_id"] for i in talk.orders()[0]["items"]] == [line["dish_id"]]


def test_hinglish_swap_is_the_same_swap(talk):
    fill(talk, add(kadai()), message=ASK)
    events = talk("paneer ki jagah kuch kam teekha kar do")
    [line] = talk.cart()["items"]
    assert line["spice_level"] < 4 and "ki jagah" in text(events)


def test_the_quantity_and_the_other_dishes_stay(talk):
    rice = at("Tadka Cafe 73", "Jeera Rice", max_price=300)
    fill(talk, add(kadai(), quantity=2), add(rice))
    talk("swap the kadai paneer for something milder")
    cart = talk.cart()
    assert sum(i["quantity"] for i in cart["items"]) == 3
    assert [i["quantity"] for i in cart["items"] if i["dish_id"] == rice.id] == [1]
    assert not any(i["dish_id"] == kadai().id for i in cart["items"])
    assert all("paneer" not in i["name"].lower() or i["spice_level"] < 4 for i in cart["items"])


def test_when_nothing_fits_the_cart_stays_and_the_figures_leave_out_the_old_dish(talk):
    old = kadai()
    fill(talk, add(old), message=ASK)
    events = talk("swap the paneer for something less spicy, I need it within 28 minutes")
    assert [i["dish_id"] for i in talk.cart()["items"]] == [old.id]
    offered = of(events, "options")[0]["options"]
    assert offered and all(o["total"] < 2 * old.price and o["from_dish_id"] == old.id for o in offered)
    assert "544" not in text(events)
    talk(offered[0]["say"])  # picking the option replaces the dish rather than adding to it
    assert [i["dish_id"] for i in talk.cart()["items"]] == [offered[0]["dish_id"]]


# --- A dish the cart does not have ----------------------------------------------------------------------


def dosa():
    """A Mysore Masala Dosa at a restaurant that also has something milder."""
    with session_scope() as db:
        rows = db.execute(select(Dish, Restaurant).join(Restaurant).where(
            Restaurant.city == "Bengaluru", Restaurant.is_open, Dish.name.startswith("Mysore Masala Dosa"),
            Dish.spice_level >= 2).order_by(Dish.id)).all()
        for d, r in rows:
            if d.veg_type == "veg" and "peanut" not in d.allergens and db.scalars(select(Dish).where(
                    Dish.restaurant_id == r.id, Dish.spice_level < d.spice_level, Dish.veg_type == "veg",
                    Dish.name.startswith("Idli"))).first():
                return d
    raise AssertionError("no such dosa in the dataset")


@pytest.mark.parametrize("message", [SWAP, "remove the paneer", "swap the paneer butter masala for idli",
                                     "paneer hata do"])
def test_a_dish_that_is_not_in_the_cart_gets_one_question_and_no_change(talk, message):
    fill(talk, add(dosa()))
    before, calls = talk.cart()["items"], talk.model.calls
    events = talk(message)
    said = text(events)
    assert said.count("?") == 1 and "Mysore Masala Dosa" in said and "paneer" in said.lower()
    assert talk.cart()["items"] == before and talk.model.calls == calls and not of(events, "preview")


def test_yes_to_that_question_makes_the_swap(talk):
    old = dosa()
    fill(talk, add(old))
    talk(SWAP)
    events = talk("yes")
    [line] = talk.cart()["items"]
    assert line["dish_id"] != old.id and line["spice_level"] < old.spice_level
    assert of(events, "preview") and not talk.orders()


def test_no_to_that_question_leaves_the_cart(talk):
    old = dosa()
    fill(talk, add(old))
    talk(SWAP)
    talk("no")
    assert [i["dish_id"] for i in talk.cart()["items"]] == [old.id] and not talk.orders()


def test_with_two_matching_dishes_it_asks_which(talk):
    other = at("Tadka Cafe 73", "Paneer Butter Masala")
    fill(talk, add(kadai()), add(other))
    before = talk.cart()["items"]
    events = talk("swap the paneer for something less spicy")
    assert text(events).count("?") == 1 and "Kadai Paneer" in text(events) and talk.cart()["items"] == before


# --- Swaps the model carries out ------------------------------------------------------------------------


def test_the_model_cannot_add_the_new_dish_on_top_of_the_old_one(talk):
    fill(talk, add(kadai()), message=ASK)
    new = at("Tadka Cafe 73", "Aloo Paratha", max_price=300)
    talk.model.replies = [add(new), preview()]  # no replace_dish_id: this used to total ₹544
    events = talk("swap the paneer for the aloo paratha on their menu")
    assert [i["dish_id"] for i in talk.cart()["items"]] == [new.id]
    assert of(events, "preview") and not of(events, "options")


def test_the_model_cannot_call_a_spicier_dish_less_spicy(talk):
    old = at("Tadka Cafe 73", "Aloo Paratha", spice=2, max_price=300)
    fill(talk, add(old))
    talk.model.replies = [add(kadai()), Reply(content="That one is not milder.")]
    events = talk("something less spicy instead of the paratha")
    assert of(events, "tool_result")[-1]["ok"] is False
    assert [i["dish_id"] for i in talk.cart()["items"]] == [old.id]


def test_the_model_cannot_empty_the_cart_before_the_new_dish_is_checked(talk):
    old = kadai()
    fill(talk, add(old))
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=old.id, quantity=0, set_quantity=True)]),
                          Reply(content="I need another step.")]
    talk("swap the paneer for a dal")
    assert [i["dish_id"] for i in talk.cart()["items"]] == [old.id]


@pytest.mark.parametrize("rice_first", [False, True])
def test_adding_a_second_thing_in_the_same_breath_still_adds_it(talk, rice_first):
    old = kadai()
    fill(talk, add(old))
    new, rice = at("Tadka Cafe 73", "Dal Makhani"), at("Tadka Cafe 73", "Jeera Rice")
    adds = [add(rice), add(new)] if rice_first else [add(new), add(rice)]  # neither says what it replaces
    talk.model.replies = [*adds, preview()]
    talk("swap the paneer for a dal makhani and add a jeera rice")
    assert sorted(i["dish_id"] for i in talk.cart()["items"]) == sorted([new.id, rice.id])


# --- Reading the message --------------------------------------------------------------------------------


@pytest.mark.parametrize("message", [
    "change my order to two dosas", "change the address", "replace my cart with a masala dosa", "remove dairy",
    "switch to chicken for dinner", "something else instead of the usual", "swap the dosa and idli for biryani",
    "make it two",
])
def test_other_changes_are_not_read_as_a_dish_leaving(message):
    assert swap.read(message) is None


@pytest.mark.parametrize("message, quantity", [
    ("swap it for two dosas", True), ("make it 3 plates", True), ("under 300 in 30 minutes", False),
    ("swap the paneer for one dosa", True),
    ("something less spicy", False), ("kuch kam teekha kar do", False),
])
def test_only_a_count_is_read_as_a_quantity(message, quantity):
    assert bool(swap.QUANTITY_SAID.search(message)) is quantity


def test_browsing_and_surprise_me_leave_the_cart_alone(talk):
    fill(talk, add(kadai()))
    before = talk.cart()["items"]
    talk("surprise me")
    assert talk.cart()["items"] == before
    talk.model.replies = [add(at("Tadka Cafe 73", "Jeera Rice")), Reply(content="Jeera Rice is there.")]
    talk("what else is there under 300?")
    assert talk.cart()["items"] == before


# --- Short follow-ups about quantity -------------------------------------------------------------------


@pytest.mark.parametrize("said", ["do kar do", "make it two", "Make it 2 please"])
def test_a_bare_quantity_change_updates_the_cart_without_the_model(talk, said):
    fill(talk, add(kadai()), message=ASK.replace("₹300", "₹700"))
    calls = talk.model.calls
    events = talk(said)
    assert talk.model.calls == calls and of(events, "preview")
    assert lines(talk.cart()) == [("Kadai Paneer", 2)] and talk.orders() == []


@pytest.mark.parametrize("said", [
    "I'm badly allergic to dairy, remove the paneer.",
    "I'm lactose intolerant, take out the paneer.",
])
def test_a_dish_the_allergy_just_removed_is_not_then_reported_missing(talk, said):
    with session_scope() as db:
        here = Dish.restaurant_id == kadai().restaurant_id
        other = db.scalars(select(Dish).where(here, ~Dish.name.contains("Paneer")).order_by(Dish.price, Dish.id)).all()
        side = next(d for d in other if not {"dairy", "peanut"} & set(d.allergens) and d.veg_type == "veg")
    assert of(fill(talk, add(kadai()), add(side), message="order a kadai paneer and something else"), "preview")
    talk.model.replies = [Reply(content="The paneer is out of your cart. Anything in its place?")]
    events = talk(said)
    assert [i["dish_id"] for i in talk.cart()["items"]] == [side.id]
    assert of(events, "notice") and "Kadai Paneer" in of(events, "notice")[0]["text"]
    assert "haven't changed anything" not in text(events) and "instead" not in text(events)
