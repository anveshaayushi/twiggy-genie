"""Limits that change mid-chat, filters the user never asked for, and ways out of an order that cannot fit.

The model here is scripted to do the wrong thing: add a cuisine nobody asked for, repeat a limit the user has
replaced, pass the profile budget as a hard limit. Each test checks what the user ends up with.
"""

import httpx
import pytest
from conftest import find_dish
from test_agent import call, chat, of, server  # noqa: F401  (fixtures)
from test_agent_quality import add, preview, text

from app import rules
from app.agent import grounding, options
from app.agent.llm import Reply

BOTH = {"max_total": 350, "max_eta_minutes": 5}


def cart_after(chat):  # noqa: F811
    """The cart read straight from the API: a chat message would answer or drop what Genie has just asked."""
    url = chat.base
    return httpx.get(f"{url}/api/cart", headers=chat.auth).json()


def search(**arguments):
    return Reply(tool_calls=[call("search_restaurants", **arguments)])


def arguments_of(events, name="search_restaurants"):
    return [e["arguments"] for e in of(events, "tool_call") if e["name"] == name]


def limits(events_or_cart):
    return events_or_cart["max_total"], events_or_cart["max_eta_minutes"]


# --- Reading a change ---------------------------------------------------------------------------------


@pytest.mark.parametrize("message, changed", [
    ("I can wait 30 minutes instead", {"max_eta_minutes": 30}),
    ("actually 45 minutes", {"max_eta_minutes": 45}),
    ("half an hour is fine", {"max_eta_minutes": 30}),
    ("30 min tak ruk jaunga", {"max_eta_minutes": 30}),
    ("aadha ghanta chalega", {"max_eta_minutes": 30}),
    ("change the delivery time to 40", {"max_eta_minutes": 40}),
    ("give it 10 more minutes", {"max_eta_minutes": 15}),
    ("another 10 minutes is ok", {"max_eta_minutes": 15}),
    ("i can't wait more than 20 minutes", {"max_eta_minutes": 20}),
    ("make my budget 500", {"max_total": 500}),
    ("I can go up to 600", {"max_total": 600}),
    ("400 kar do", {"max_total": 400}),
    ("actually 450", {"max_total": 450}),
    ("not 350, 450", {"max_total": 450}),
    ("raise the budget from 350 to 450", {"max_total": 450}),
    ("50 more is fine", {"max_total": 400}),
    ("₹100 extra", {"max_total": 450}),
    ("reduce the budget by 50", {"max_total": 300}),
    ("I can wait 40 minutes and spend 500", {"max_eta_minutes": 40, "max_total": 500}),
])
def test_a_changed_limit_is_read_and_the_other_one_is_left_alone(message, changed):
    assert rules.limit_changes(message, BOTH) == (changed, "")


@pytest.mark.parametrize("message", [
    "add 2 more", "2 more dosas please", "one more please", "it has been 40 minutes", "is 40 minutes ok?",
    "40 minutes is too long", "40 minutes nahi chalega", "order from Dosa Cafe 21 instead", "450 calories is fine",
    "I have 3 friends", "make it spicy", "make it two", "find cheaper", "less spicy", "I'll be 10 minutes late",
    "I can pay by card", "10 paneer biryanis",
])
def test_other_figures_change_nothing(message):
    assert rules.limit_changes(message, BOTH) == ({}, "")


@pytest.mark.parametrize("message, ask", [
    ("I can wait a bit longer", "max_eta_minutes"), ("thoda aur wait kar lunga", "max_eta_minutes"),
    ("I can spend a bit more", "max_total"), ("budget thoda badha do", "max_total"), ("make it 60", "which:60"),
])
def test_a_change_without_a_figure_is_asked_about(message, ask):
    assert rules.limit_changes(message, BOTH) == ({}, ask)


def test_nothing_is_asked_when_no_limit_is_set():
    assert rules.limit_changes("I can wait a bit longer", {}) == ({}, "")


# --- In the conversation ------------------------------------------------------------------------------


def test_waiting_longer_replaces_the_old_time_limit_even_if_the_model_repeats_it(chat):  # noqa: F811
    chat.model.replies = [search(dish="masala dosa", max_eta_minutes=5), Reply(content="Nothing that fast.")]
    chat("I need a masala dosa in 5 minutes under ₹350")
    assert limits(cart_after(chat)) == (None, None) or cart_after(chat)["max_eta_minutes"] == 5
    dosa = find_dish(name="masala dosa")
    chat.model.replies = [
        search(dish="masala dosa", max_eta_minutes=5),  # stale: the user has just said 60
        Reply(tool_calls=[call("add_to_cart", dish_id=dosa.id, max_eta_minutes=5, max_total=350)]),
        preview(),
    ]
    events = chat("I can wait 60 minutes instead")
    assert arguments_of(events)[0]["max_eta_minutes"] == 60
    assert of(events, "preview")
    assert limits(cart_after(chat)) == (350, 60)


def test_a_raised_budget_is_not_pulled_back_down(chat):  # noqa: F811
    dish = find_dish(where=lambda d: d.price > 200)
    chat.model.replies = [search(max_total=200), Reply(content="Not under that.")]
    chat(f"get me {dish.name} under 200")
    chat.model.replies = [
        Reply(tool_calls=[call("add_to_cart", dish_id=dish.id, max_total=200)]),
        preview(),
    ]
    events = chat("make my budget 500")
    assert of(events, "preview") and cart_after(chat)["max_total"] == 500


def test_the_profile_budget_does_not_become_a_limit_on_the_order(chat):  # noqa: F811
    dish = find_dish(where=lambda d: 250 <= d.price <= 300)
    chat.model.replies = [
        Reply(tool_calls=[call("add_to_cart", dish_id=dish.id, quantity=2, max_total=500)]),  # profile budget 500
        preview(),
    ]
    events = chat(f"two {dish.name}")
    assert of(events, "preview") and cart_after(chat)["max_total"] is None
    assert "over your budget of ₹500" in text(events)


def test_a_limit_for_this_order_above_the_profile_budget_is_told_apart(chat):  # noqa: F811
    dish = find_dish(where=lambda d: 250 <= d.price <= 300)
    chat.model.replies = [add(dish, quantity=2), preview()]
    said = text(chat(f"two {dish.name} under 700"))
    assert "within your ₹700 limit for this order" in said and "₹500 is the usual budget in your profile" in said


def test_a_vague_change_is_asked_about_once_and_the_answer_applied(chat):  # noqa: F811
    chat.model.replies = [search(), Reply(content="Here are some.")]
    chat("something in 20 minutes")
    calls = chat.model.calls
    events = chat("I can wait a bit longer")
    assert "How many minutes can you wait? Your limit is 20 minutes now." in text(events)
    assert chat.model.calls == calls and cart_after(chat)["max_eta_minutes"] in (None, 20)
    chat.model.replies = [search(), Reply(content="More choice now.")]
    events = chat("45")
    assert arguments_of(events)[0]["max_eta_minutes"] == 45


def test_a_figure_that_could_be_either_is_asked_about(chat):  # noqa: F811
    chat.model.replies = [search(), Reply(content="Here are some.")]
    chat("something under 300 in 20 minutes")
    assert "Do you mean 60 minutes or ₹60?" in text(chat("make it 60"))
    chat.model.replies = [search(), Reply(content="Done.")]
    events = chat("minutes")
    assert arguments_of(events)[0]["max_eta_minutes"] == 60 and arguments_of(events)[0]["max_price"] == 300


# --- Filters nobody asked for -------------------------------------------------------------------------


@pytest.mark.parametrize("cuisine", ["Healthy", "North Indian"])
def test_a_cuisine_nobody_asked_for_is_not_used(chat, cuisine):  # noqa: F811
    chat.model.replies = [search(cuisine=cuisine, min_spice=4), Reply(content="These are spicy.")]
    events = chat("something vegetarian and spicy")
    assert "cuisine" not in arguments_of(events)[0] and arguments_of(events)[0]["min_spice"] == 4


@pytest.mark.parametrize("message, cuisine", [
    ("some chinese food", "Chinese"), ("a light lunch", "Healthy"), ("kuch meetha", "Desserts"),
    ("north indian dinner please", "North Indian"), ("I want a masala dosa", "South Indian"),
    ("डोसा चाहिए", "South Indian"), ("chaat for the evening", "Street Food"),
])
def test_a_cuisine_the_user_points_to_is_kept(message, cuisine):
    history = [{"role": "user", "content": message}]
    assert grounding.ground_search({"cuisine": cuisine}, history) == {"cuisine": cuisine}


def test_an_earlier_cuisine_still_counts(chat):  # noqa: F811
    chat.model.replies = [search(cuisine="Chinese"), Reply(content="Chinese options.")]
    chat("what chinese food is there?")
    chat.model.replies = [search(cuisine="Chinese", min_spice=4), Reply(content="Spicy ones.")]
    assert arguments_of(chat("something spicier, what is there?"))[0]["cuisine"] == "Chinese"


def test_an_empty_search_is_run_again_with_only_what_the_user_asked(chat):  # noqa: F811
    chat.model.replies = [search(min_rating=5, min_spice=5, dish="lasagne"), Reply(content="Found some.")]
    events = chat("something vegetarian")
    first, second = arguments_of(events)
    assert {"min_rating", "min_spice", "dish"} <= set(first) and set(second) == set()
    assert of(events, "tool_result")[1]["result"]["restaurants"]


def test_the_second_search_keeps_every_limit_the_user_gave(chat):  # noqa: F811
    chat.model.replies = [search(dish="lasagne"), Reply(content="Nothing.")]
    events = chat("something spicy under 60 in 15 minutes")
    for arguments in arguments_of(events):
        assert arguments["max_price"] == 60 and arguments["max_eta_minutes"] == 15


# --- When it cannot fit -------------------------------------------------------------------------------


@pytest.fixture
def short_for_two(chat):  # noqa: F811
    """Two masala dosas under a limit that only one fits."""
    dosa = find_dish(name="masala dosa", where=lambda d: d.name == "Masala Dosa")
    cap = dosa.price + 10
    chat.model.replies = [
        Reply(tool_calls=[call("add_to_cart", dish_id=dosa.id, quantity=2)]),
        Reply(content="should not be needed"),
    ]
    events = chat(f"two masala dosas under {cap}")
    return chat, dosa, cap, events


def test_options_keep_the_dish_and_change_one_thing(short_for_two):
    chat, dosa, cap, events = short_for_two  # noqa: F811
    offered = of(events, "options")[0]["options"]
    assert not cart_after(chat)["items"] and not of(events, "preview")
    assert [o["change"] for o in offered][:2] == ["price", "quantity"]
    price, fewer = offered[0], offered[1]
    assert price["quantity"] == 2 and price["name"].split(" (")[0] == "Masala Dosa" and price["max_total"] > cap
    assert fewer["quantity"] == 1 and fewer["total"] <= cap and "max_total" not in fewer
    assert all(o["total"] <= cap for o in offered if o["change"] != "price")
    assert "so I changed nothing" in text(events)


@pytest.mark.parametrize("pick", ["say", "1"])
def test_picking_an_option_applies_exactly_it_and_still_asks_for_the_yes(short_for_two, pick):
    chat, dosa, cap, events = short_for_two  # noqa: F811
    option = of(events, "options")[0]["options"][0]
    calls = chat.model.calls
    events = chat(option["say"] if pick == "say" else "1")
    cart = cart_after(chat)
    assert chat.model.calls == calls  # no model: the button does what it says
    assert [(i["dish_id"], i["quantity"]) for i in cart["items"]] == [(option["dish_id"], 2)]
    assert cart["max_total"] == option["max_total"] and of(events, "preview") and not chat.orders()
    chat("yes")
    if option["total"] > 500:  # over the profile budget: the usual second yes still applies
        assert not chat.orders()
        chat("yes")
    assert [o["total"] for o in chat.orders()] == [option["total"]]


def test_taking_fewer_keeps_the_limit(short_for_two):
    chat, dosa, cap, events = short_for_two  # noqa: F811
    fewer = of(events, "options")[0]["options"][1]
    chat(fewer["say"])
    cart = cart_after(chat)
    assert cart["max_total"] == cap and cart["items"][0]["quantity"] == 1


def test_make_it_two_over_the_limit_offers_the_same_dish(chat):  # noqa: F811
    dosa = find_dish(name="masala dosa", where=lambda d: d.name == "Masala Dosa")
    chat.model.replies = [add(dosa), preview()]
    chat(f"one masala dosa under {dosa.price + 10}")
    events = chat("make it two")
    offered = of(events, "options")[0]["options"]
    assert cart_after(chat)["items"][0]["quantity"] == 1
    assert offered[0]["name"].split(" (")[0] == "Masala Dosa" and offered[0]["quantity"] == 2


def test_no_option_breaks_the_diet_or_an_allergy(chat):  # noqa: F811
    chat.model.replies = [search(dish="masala dosa", max_total=60), Reply(content="Nothing that cheap.")]
    events = chat("two masala dosas under 60, I am vegetarian and allergic to dairy")
    offered = of(events, "options")[0]["options"] if of(events, "options") else []
    assert offered
    from app.db import session_scope
    from app.models import Dish
    with session_scope() as db:
        for option in offered:
            dish = db.get(Dish, option["dish_id"])
            assert dish.veg_type == "veg" and "dairy" not in dish.allergens


def test_a_search_that_finds_nothing_offers_buttons_and_changes_nothing(chat):  # noqa: F811
    chat.model.replies = [search(dish="masala dosa"), Reply(content="None under that. Raise it?")]
    events = chat("a masala dosa under 60")
    offered = of(events, "options")[0]["options"]
    assert offered and not cart_after(chat)["items"] and cart_after(chat)["max_total"] == 60
    events = chat(offered[0]["say"])
    assert of(events, "preview") and cart_after(chat)["items"][0]["dish_id"] == offered[0]["dish_id"]


@pytest.mark.parametrize("message, quantity", [
    ("two masala dosas under 100", 2), ("masala dosa for 3", 3), ("2 plate idli sambar", 2),
    ("can you do a masala dosa", 1), ("do masala dosa", 2), ("a masala dosa in 30 minutes", 1),
])
def test_how_many_were_asked_for(message, quantity):
    assert options.requested_quantity(message) == quantity


# --- The failing conversation as reported, and wordings only the model understands ----------------------


def test_the_reported_conversation_moves_the_time_limit_from_5_to_30(chat):  # noqa: F811
    dosa = find_dish(name="masala dosa", where=lambda d: d.price <= 350)
    chat.model.replies = [search(dish="masala dosa"), Reply(content="Nothing arrives that fast.")]
    chat("I need a masala dosa in 5 minutes under ₹350")
    assert limits(cart_after(chat)) == (350, 5)
    chat.model.replies = [search(dish="masala dosa", max_eta_minutes=5), Reply(content="Here are some.")]
    events = chat("I can wait 30 minutes instead")
    assert arguments_of(events)[0]["max_eta_minutes"] == 30 and limits(cart_after(chat)) == (350, 30)
    assert dosa  # the budget stayed: only the time moved


def _start_with_limits(chat):  # noqa: F811
    chat.model.replies = [search(), Reply(content="Here are some.")]
    chat("something under 300 in 20 minutes")


@pytest.mark.parametrize("message, arguments, after", [
    ("you can take 50 minutes", {"max_eta_minutes": 50}, (300, 50)),
    ("alright, 550 it is", {"max_total": 550}, (550, 20)),
])
def test_the_model_may_raise_a_limit_to_a_figure_the_user_just_wrote(chat, message, arguments, after):  # noqa: F811
    _start_with_limits(chat)
    chat.model.replies = [search(**arguments), Reply(content="More choice now.")]
    chat(message)
    assert limits(cart_after(chat)) == after


@pytest.mark.parametrize("message, arguments", [
    ("show me more", {"max_eta_minutes": 90}),  # a figure the user never wrote
    ("show me more", {"max_total": 2000}),
    ("50 minutes is too long", {"max_eta_minutes": 50}),
    ("40 min nahi chalega", {"max_eta_minutes": 40}),
    ("can you take 50 minutes?", {"max_eta_minutes": 50}),
    ("add 2 plates of the 500 ml drink", {"max_total": 500}),
    ("deliver to flat 45", {"max_eta_minutes": 45}),
])
def test_the_model_cannot_raise_a_limit_the_user_did_not(chat, message, arguments):  # noqa: F811
    _start_with_limits(chat)
    chat.model.replies = [search(**arguments), Reply(content="Here.")]
    chat(message)
    assert limits(cart_after(chat)) == (300, 20)


def test_a_figure_from_an_earlier_message_cannot_raise_a_limit(chat):  # noqa: F811
    chat.model.replies = [search(), Reply(content="Here.")]
    chat("I had lunch for 900 yesterday. Something under 300 today")
    chat.model.replies = [search(max_total=900), Reply(content="Here.")]
    chat("show me more")
    assert cart_after(chat)["max_total"] == 300


def test_a_bare_yes_does_not_take_an_option_the_reply_never_put_to_the_user(chat):  # noqa: F811
    chat.model.replies = [search(dish="masala dosa"), Reply(content="No match. Shall I look for something else?")]
    events = chat("masala dosa under 100")
    offered = next(e["options"] for e in events if e["type"] == "options")
    assert len(offered) == 1  # the case that matters: only one thing a yes could seem to mean
    chat.model.replies = [Reply(content="Sure, what would you like instead?")]
    chat("yes")
    assert cart_after(chat)["max_total"] == 100 and not cart_after(chat)["items"]


def test_a_number_picks_only_from_a_list_the_reply_showed(chat):  # noqa: F811
    chat.model.replies = [search(dish="masala dosa"), Reply(content="No match. Shall I look for something else?")]
    events = chat("masala dosa under 100")
    say = next(e["options"] for e in events if e["type"] == "options")[0]["say"]
    chat.model.replies = [Reply(content="One of what?")]
    chat("1")
    assert cart_after(chat)["max_total"] == 100 and not cart_after(chat)["items"]
    assert options.picked([{"say": say}], "1") is None and options.picked([{"say": say}], say)
