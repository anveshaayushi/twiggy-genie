"""Agent quality, tested against a model that forgets, exaggerates and misbehaves.

Every test checks an outcome (cart, orders, what the user reads), not how the loop got there. If one of
these passes, the behaviour holds whatever the model does.
"""

import httpx
import pytest
from conftest import find_dish
from test_agent import call, chat, of, prepare, server  # noqa: F401  (fixtures)

from app import rules
from app.agent import consent
from app.agent.llm import Reply
from app.agent.loop import _asked_quantity
from app.agent.named import unknown_place
from app.db import session_scope
from app.models import Restaurant
from app.services import catalog


def text(events):
    """What the user ends up reading."""
    shown = ""
    for event in events:
        if event["type"] == "retract":
            shown = ""
        elif event["type"] == "token":
            shown += event["text"]
    return shown


def add(dish, **arguments):
    return Reply(tool_calls=[call("add_to_cart", dish_id=dish.id, **arguments)])


def preview(**arguments):
    return Reply(tool_calls=[call("preview_order", **arguments)])


def cart_after(chat, message="show my cart"):  # noqa: F811
    chat.model.replies = [Reply(tool_calls=[call("view_cart")]), Reply(content="Here it is.")]
    return of(chat(message), "tool_result")[0]["result"]


# --- Consent: what counts as a yes -------------------------------------------------------------------

@pytest.mark.parametrize("yes", ["yes", "Yes!!", "yes 👍", "yup", "yes do it", "ok place it", "haan bhai", "yes pls"])
def test_a_clear_yes_places_the_order(chat, yes):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat(yes)
    assert len(chat.orders()) == 1


@pytest.mark.parametrize("maybe", ["ok", "okay", "sure", "theek hai", "👍", "hmm"])
def test_a_vague_reply_is_asked_again_and_then_yes_works(chat, maybe):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    events = chat(maybe)
    assert chat.orders() == [] and "Reply yes" in text(events)
    chat("yes")
    assert len(chat.orders()) == 1


@pytest.mark.parametrize("message", [
    "yes but make it two", "yes, what is in it?", "is it spicy", "don't place it", "not yet", "yes no wait", "yes?"])
def test_anything_else_never_places(chat, message):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat.model.replies = [Reply(content="Okay.")]
    chat(message)
    assert chat.orders() == []


def test_yes_twice_makes_one_order(chat):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat("yes")
    chat.model.replies = [Reply(content="It is on its way.")]
    chat("yes")
    assert len(chat.orders()) == 1


def test_a_failed_model_call_drops_the_old_preview(chat, monkeypatch):  # noqa: F811
    prepare(chat.model)
    chat("get me something")

    async def fail(*_):
        raise RuntimeError("model down")

    with monkeypatch.context() as patch:
        patch.setattr(chat.model, "complete", fail)
        chat("wait, is that spicy?")
    chat.model.replies = [Reply(content="Yes to what?")]
    chat("yes")
    assert chat.orders() == []


@pytest.mark.parametrize("message, meaning", [
    ("yes yes", "yes"), ("yes thanks", "yes"), ("ok go ahead", "yes"), ("sure, go ahead", "yes"), ("yess", "yes"),
    ("haan place karo", "yes"), ("nah", "no"), ("no thanks", "no"), ("don\u2019t", "no"), ("ok 👍", "unsure"),
    ("👍🏽", "unsure"), ("yes and add dessert", None), ("yes if under 300", None), ("not yes", None), ("ok?", None),
    ("thank you", None), ("👎", None), ("", None),
])
def test_replies_are_read_as_whole_messages(message, meaning):
    assert consent.read(message) == meaning


# --- Limits the user stated ---------------------------------------------------------------------------

def test_the_model_cannot_raise_a_price_cap(chat):  # noqa: F811
    chat.model.replies = [add(find_dish(), quantity=5, max_total=3000), Reply(content="Over your limit.")]
    assert not of(chat("five of those, under 150"), "tool_result")[0]["ok"]


def test_a_cap_survives_a_clarifying_question(chat):  # noqa: F811
    chat.model.replies = [Reply(content="What would you like?")]
    chat("something under 150")
    chat.model.replies = [add(find_dish(), quantity=5), Reply(content="Over your limit.")]
    assert not of(chat("anything, five plates"), "tool_result")[0]["ok"]


def test_a_time_limit_survives_too_and_cannot_be_raised(chat):  # noqa: F811
    slow = find_dish(where=lambda d: d.prep_minutes >= 30)
    chat.model.replies = [Reply(content="What would you like?")]
    chat("something in 15 minutes")
    chat.model.replies = [add(slow, max_eta_minutes=90), Reply(content="Too slow.")]
    assert of(chat("anything"), "tool_result")[0]["result"]["error"] == "over_max_eta"


@pytest.mark.parametrize("message", [
    "actually under 900", "raise it to 900", "increase my budget to ₹900", "900 is fine", "forget the budget",
    "price doesn't matter", "no price limit"])
def test_the_user_can_raise_or_drop_their_own_cap(chat, message):  # noqa: F811
    chat.model.replies = [Reply(content="What would you like?")]
    chat("something under 150")
    chat.model.replies = [add(find_dish(), quantity=5), Reply(content="Added.")]
    assert of(chat(message), "tool_result")[0]["ok"]


def test_the_user_can_raise_their_own_time_limit_in_plain_words(chat):  # noqa: F811
    slow = find_dish(where=lambda d: d.prep_minutes >= 30)
    chat.model.replies = [Reply(content="What would you like?")]
    chat("something in 15 minutes")
    chat.model.replies = [add(slow), Reply(content="Added.")]
    assert of(chat("90 minutes is fine"), "tool_result")[0]["ok"]


def test_browsing_dishes_by_price_does_not_cap_the_order(chat):  # noqa: F811
    chat.model.replies = [Reply(content="Here are some.")]
    chat("show me dishes under 200")
    chat.model.replies = [add(find_dish(), quantity=5), Reply(content="Added.")]
    assert of(chat("five of the first one"), "tool_result")[0]["ok"]


@pytest.mark.parametrize("message, kind", [
    ("I am vegetarian, get me lunch", "nonveg"), ("I'm veg", "nonveg"), ("jain food please", "nonveg"),
    ("a vegetarian dinner", "egg"), ("veg only please", "nonveg"), ("main vegetarian hoon", "nonveg"),
    ("I'm eggetarian", "nonveg"),
])
def test_a_diet_stated_in_chat_holds_even_if_the_model_drops_it(chat, message, kind):  # noqa: F811
    dish = find_dish(where=lambda d: d.veg_type == kind)
    chat.model.replies = [add(dish), Reply(content="Sorry.")]
    assert of(chat(message), "tool_result")[0]["result"]["error"] == "dish_not_allowed"


@pytest.mark.parametrize("message, diet", [
    ("I am a vegetarian", "veg"), ("pure veg please", "veg"), ("jain food, gluten free", "jain"),
    ("I'm vegetarian but I eat eggs", "eggetarian"), ("I am strictly jain", "jain"),
    ("light jain lunch", "jain"), ("only veg", "veg"), ("we are vegetarian", "veg"),
    ("veg please", "veg"), ("something veg", "veg"), ("sirf veg", "veg"), ("shudh shakahari", "veg"),
    ("not veg food", None), ("no veg food please", None), ("jain pav bhaji", None), ("veg thali", None),
    ("veg biryani and butter chicken", None), ("I am not vegetarian", None), ("I'm non-veg", None),
    ("non veg food", None), ("one jain meal and one chicken biryani", None), ("veg hakka noodles", None),
    ("is this vegetarian food?", None), ("my friend is vegetarian", None), ("I used to be vegetarian", None),
])
def test_diets_read_from_a_message(message, diet):
    assert rules.stated_diet(message) == diet


@pytest.mark.parametrize("message, cap", [
    ("bump it to 600 rs", 600), ("raise my budget to ₹700", 700), ("450 is ok", 450), ("change it to 2 plates", None),
    ("change my address to 221 Baker street", None), ("60 minutes is fine", None),
    ("increase the time to 60 minutes", None),
])
def test_a_new_price_cap_is_only_read_from_money_wording(message, cap):
    assert rules.new_price_cap(message) == cap


# --- Editing over several turns -------------------------------------------------------------------------

def test_make_it_two_then_order(chat):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat.model.replies = [add(find_dish(), quantity=2, set_quantity=True), preview()]
    assert of(chat("make it two"), "preview")
    chat("yes")
    assert [i["quantity"] for i in chat.orders()[0]["items"]] == [2]


def test_swap_the_paneer_for_something_less_spicy(chat):  # noqa: F811
    paneer = find_dish(name="Paneer", where=lambda d: d.spice_level >= 3)
    chat.model.replies = [add(paneer, quantity=2), Reply(content="Added.")]
    chat("two paneer")
    line = cart_after(chat)["items"][0]
    assert line["spice_level"] == paneer.spice_level  # otherwise "less spicy" is a guess
    limit = paneer.spice_level - 1
    chat.model.replies = [
        Reply(tool_calls=[call("search_restaurants", restaurant_id=paneer.restaurant_id, max_spice=limit)]),
        Reply(content="Found some."),
    ]
    found = of(chat("something less spicy instead of the paneer"), "tool_result")[0]
    assert found["ok"] and [r["restaurant_id"] for r in found["result"]["restaurants"]] == [paneer.restaurant_id]
    milder = found["result"]["restaurants"][0]["dishes"]
    assert milder and all(d["spice_level"] <= limit for d in milder)
    chat.model.replies = [Reply(tool_calls=[call(
        "add_to_cart", dish_id=milder[0]["dish_id"], replace_dish_id=paneer.id)]), preview()]
    chat("the first one")
    chat("yes")
    assert [(i["dish_id"], i["quantity"]) for i in chat.orders()[0]["items"]] == [(milder[0]["dish_id"], 2)]


def test_a_cart_is_not_emptied_without_asking(chat):  # noqa: F811
    first = find_dish()
    other = find_dish(where=lambda d: d.restaurant_id != first.restaurant_id)
    chat.model.replies = [add(first), Reply(content="Added.")]
    chat("one of those")
    chat.model.replies = [add(other, replace_cart=True), Reply(content="That is another place. Replace your cart?")]
    chat("add that too")
    assert [i["dish_id"] for i in cart_after(chat)["items"]] == [first.id]


@pytest.mark.parametrize("setup, message", [(True, "yes"), (False, "clear my cart and get that one instead")])
def test_a_cart_is_replaced_once_the_user_agrees(chat, setup, message):  # noqa: F811
    first = find_dish()
    other = find_dish(where=lambda d: d.restaurant_id != first.restaurant_id)
    chat.model.replies = [add(first), Reply(content="Added.")]
    chat("one of those")
    if setup:
        chat.model.replies = [add(other, replace_cart=True), Reply(content="Replace your cart?")]
        chat("add that too")
    chat.model.replies = [add(other, replace_cart=True), Reply(content="Done.")]
    chat(message)
    assert [i["dish_id"] for i in cart_after(chat)["items"]] == [other.id]
    assert chat.orders() == []


# --- Cancelling ------------------------------------------------------------------------------------------

def ordered(chat):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat("yes")
    return chat.orders()[0]["order_id"]


def test_the_model_cannot_cancel_on_its_own(chat):  # noqa: F811
    order_id = ordered(chat)
    chat.model.replies = [Reply(tool_calls=[call("cancel_order", order_id=order_id)]), Reply(content="Done.")]
    chat("where is my order?")
    assert chat.orders()[0]["status"] == "PLACED"


@pytest.mark.parametrize("reply, status", [("yes", "CANCELLED"), ("cancel it", "CANCELLED"), ("no", "PLACED"),
                                           ("ok", "PLACED"), ("how long will it take", "PLACED")])
def test_cancelling_needs_a_yes(chat, reply, status):  # noqa: F811
    order_id = ordered(chat)
    chat.model.replies = [Reply(tool_calls=[call("cancel_order", order_id=order_id)]), Reply(content="-")]
    chat("cancel my order")
    chat.model.replies = [Reply(content="About 30 minutes.")]
    chat(reply)
    assert chat.orders()[0]["status"] == status and len(chat.orders()) == 1


# --- What the user reads -----------------------------------------------------------------------------------

def test_two_questions_become_one(chat):  # noqa: F811
    chat.model.replies = [Reply(content="Happy to help. What are you in the mood for? Biryani, dosa or a dessert?")]
    shown = text(chat("something nice"))
    assert shown.count("?") == 1 and "Happy to help." in shown


@pytest.mark.parametrize("claim", ["Your order has been placed! Enjoy.", "Done, I've placed your order.",
                                   "Order confirmed. It will arrive in 30 minutes.",
                                   "I have ordered it for you!", "Your dosa is on its way!"])
def test_the_model_cannot_claim_an_order_that_does_not_exist(chat, claim):  # noqa: F811
    chat.model.replies = [Reply(content=claim)]
    shown = text(chat("order me a dosa"))
    assert claim not in shown and "not been placed" in shown


@pytest.mark.parametrize("honest", ["Your order has not been placed yet.", "Is this order confirmed?",
                                    "I'll show a preview before your order is placed."])
def test_honest_wording_is_left_alone(chat, honest):  # noqa: F811
    chat.model.replies = [Reply(content=honest)]
    assert text(chat("did you order it")) == honest


def test_an_empty_model_reply_is_never_shown_as_silence(chat):  # noqa: F811
    chat.model.replies = [Reply(content="")]
    assert text(chat("hello")).strip()


def test_broken_tool_calls_do_not_break_the_turn(chat):  # noqa: F811
    bad = call("add_to_cart")
    bad["function"]["arguments"] = "{not json"
    chat.model.replies = [Reply(tool_calls=[bad]), Reply(tool_calls=[call("drop_tables")]),
                          Reply(tool_calls=[call("add_to_cart", dish_id="D9999")]), Reply(content="Sorry, not found.")]
    events = chat("get me D9999")
    assert text(events) == "Sorry, not found." and not of(events, "error")


def test_preview_then_add_in_one_step_leaves_nothing_to_confirm(chat):  # noqa: F811
    d = find_dish()
    chat.model.replies = [add(d), Reply(tool_calls=[call("preview_order"), call("add_to_cart", dish_id=d.id)]),
                          Reply(content="Added one more.")]
    chat("something")
    chat.model.replies = [Reply(content="Yes to what?")]
    chat("yes")
    assert chat.orders() == []


def test_a_new_chat_forgets_the_waiting_order(chat, server):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    assert httpx.delete(f"{server[1]}/api/chat", headers=chat.auth).status_code == 204
    chat.model.replies = [Reply(content="Yes to what?")]
    chat("yes")
    assert chat.orders() == []


def test_a_sweet_limit_said_in_chat_holds_until_the_user_lifts_it(chat):  # noqa: F811
    jamun = find_dish(name="Gulab Jamun")
    chat.model.replies = [
        Reply(tool_calls=[call("search_restaurants", cuisine="Desserts")]),  # the model forgets the limit
        Reply(content="Here are some."),
    ]
    found = of(chat("a dessert, but not too sweet"), "tool_result")[0]["result"]["restaurants"]
    assert found and all(d["sweet_level"] <= 2 for r in found for d in r["dishes"])

    chat.model.replies = [add(jamun), Reply(content="That one is very sweet. Say 'sweet is fine' to order it.")]
    refused = of(chat("get the gulab jamun"), "tool_result")[0]
    assert not refused["ok"] and cart_after(chat)["items"] == []
    assert cart_after(chat)["max_sweet"] == 2

    chat.model.replies = [add(jamun), preview()]
    assert of(chat("sweet is fine, add it"), "preview")
    assert cart_after(chat)["max_sweet"] is None


def test_a_dish_nobody_serves_is_not_swapped_in_without_asking(chat):  # noqa: F811
    other = find_dish(name="Kadai Paneer")
    chat.model.replies = [add(other, quantity=2), Reply(content="Would you like Kadai Paneer instead?")]
    events = chat("two paneer biryanis")  # no open restaurant here serves it, and the model substitutes anyway
    said = reply_text(events)
    assert not of(events, "tool_result")[0]["ok"] and not of(events, "preview")
    assert "no Paneer Biryani" in said and said.endswith("?")
    chat.model.replies = [add(other, quantity=2), preview()]
    assert "Reply yes" in reply_text(chat("yes"))  # the user has now chosen the substitute
    assert chat.orders() == []


def test_the_user_hears_when_the_order_lacks_one_of_the_dishes_they_named(chat):  # noqa: F811
    other = find_dish(name="Kadai Paneer")
    chat.model.replies = [add(other), preview()]
    said = reply_text(chat("a paneer biryani and a kadai paneer"))
    assert "Paneer Biryani" in said and "Reply yes" in said
    chat.model.replies = [add(find_dish(), quantity=1, set_quantity=True, replace_cart=True), preview()]
    assert "Paneer Biryani" not in reply_text(chat("clear my cart and surprise me"))


@pytest.mark.parametrize("message", [
    "get me a thali from Tandoor Palace 99", "Tandoor Palace 99 se thali mangwa do"])
def test_a_restaurant_that_does_not_exist_is_said_and_not_replaced(chat, message):  # noqa: F811
    chat.model.replies = [add(find_dish()), Reply(content="Shall I try another restaurant?")]
    events = chat(message)
    assert not of(events, "tool_result")[0]["ok"] and not of(events, "preview")
    assert "Tandoor Palace 99" in reply_text(events)


def test_an_order_from_a_different_restaurant_than_the_named_one_says_so(chat):  # noqa: F811
    dish = find_dish()
    named = find_dish(where=lambda d: d.restaurant_id != dish.restaurant_id)
    with session_scope() as db:
        place = db.get(Restaurant, named.restaurant_id).name
    chat.model.replies = [add(dish), preview()]
    said = reply_text(chat(f"order something from {place}"))
    assert f"not {place}" in said and "Reply yes" in said


@pytest.mark.parametrize("message", [
    "order from Spice House 64, whatever they recommend", "something from a place under 200", "dinner from 2 places",
    "get it from anywhere within 30 minutes", "order from the best restaurant, 2 of them", "mujhe Dosa Cafe 21 se dosa",
    "not from Tandoor Palace 99", "khana 250 se kam"])
def test_ordinary_wording_is_not_read_as_an_unknown_restaurant(server, message):  # noqa: F811
    assert unknown_place(message) == ""


def test_a_reply_of_only_punctuation_still_gets_the_user_an_answer(chat):  # noqa: F811
    chat.model.replies = [Reply(content=".")]
    said = reply_text(chat("egg something"))
    assert "Which dish or cuisine" in said


def test_yes_to_the_models_own_replace_cart_question_replaces_the_cart(chat):  # noqa: F811
    first = find_dish()
    second = find_dish(where=lambda d: d.restaurant_id != first.restaurant_id)
    prepare(chat.model)
    chat("get me something")
    chat.model.replies = [Reply(content="Do you want to clear your cart and switch restaurants?")]
    chat("a different main, you pick")
    chat.model.replies = [add(second, replace_cart=True), preview()]
    assert of(chat("yes"), "preview") and chat.orders() == []
    assert [i["dish_id"] for i in cart_after(chat)["items"]] == [second.id]


def test_a_budget_brings_the_dishes_that_fit_it_to_the_top(make_user):
    _, user = make_user(diet="veg", city="Hyderabad", budget=200)
    with session_scope() as db:
        found = catalog.search_restaurants(db, user, dish="lemon rice").restaurants
    assert found[0].dishes[0].price <= 200
    assert any(d.price > 200 for r in found for d in r.dishes)  # nothing is hidden, only reordered


@pytest.mark.parametrize("message, expected", [
    ("crab masala for two", "Crab Masala"), ("feed me, anything", "Which dish or cuisine")])
def test_a_model_that_produces_nothing_still_gets_the_user_an_answer(chat, message, expected):  # noqa: F811
    chat.model.replies = [Reply(content="")]
    # No open restaurant in Bengaluru serves crab masala, so the answer can say so.
    said = reply_text(chat(message))
    assert "couldn't" in said and "lost my train" not in said
    assert expected in said


def reply_text(events):
    text = ""
    for event in events:
        text = "" if event["type"] == "retract" else text + event.get("text", "") if event["type"] == "token" else text
    return text


@pytest.mark.parametrize("message", [
    "make it half plate", "half kg chicken biryani", "250 gram paneer please", "aadha plate biryani",
    "one kg biryani for the party", "quarter portion of dal", "आधा प्लेट बिरयानी"])
def test_half_plates_and_weights_are_not_turned_into_full_portions(chat, message):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat.model.replies = [add(find_dish(), quantity=1, set_quantity=True), Reply(content="Done.")]
    events = chat(message)
    assert not of(events, "tool_result")[0]["ok"] and not of(events, "preview")
    assert "whole portions" in reply_text(events)
    chat.model.replies = [add(find_dish(), quantity=2, set_quantity=True), preview()]
    assert "Reply yes" in reply_text(chat("two then"))


@pytest.mark.parametrize("message, quantity", [("make it two", 2), ("make it three", 3), ("make it 4 plates", 4)])
def test_changing_the_number_of_portions(chat, message, quantity):  # noqa: F811
    prepare(chat.model)
    chat("get me something")
    chat.model.replies = [add(find_dish(), quantity=quantity, set_quantity=True), preview()]
    events = chat(message)
    assert f"{quantity} x {find_dish().name}" in reply_text(events) and chat.orders() == []


# --- Changing the number: done by code, and checked against the budget every time ------------------------

def start_with(chat, dish):  # noqa: F811
    chat.model.replies = [add(dish), preview()]
    chat(f"one {dish.name}")
    chat.model.replies = []  # nothing left: the model must not be needed to change the number


@pytest.mark.parametrize("message, quantity", [
    ("make it three", 3), ("Make it 4 plates please", 4), ("no, make it two", 2), ("teen plate kar do", 3),
    ("change it to 5", 5)])
def test_the_number_changes_and_the_budget_is_checked_without_the_model(chat, message, quantity):  # noqa: F811
    dish = find_dish()  # the cheapest, so five of them still fit the budget
    start_with(chat, dish)
    said = reply_text(chat(message))
    total = dish.price * quantity
    assert f"{quantity} x {dish.name}" in said and f"Total ₹{total}" in said
    assert f"within your ₹500 budget, ₹{500 - total} left" in said
    assert cart_after(chat)["items"][0]["quantity"] == quantity and chat.orders() == []


def test_a_number_that_breaks_the_budget_needs_a_second_yes(chat):  # noqa: F811
    dish = find_dish(where=lambda d: 200 <= d.price <= 250)
    start_with(chat, dish)
    said = reply_text(chat("make it three"))
    assert "over your budget of ₹500" in said and "within your" not in said
    chat("yes")
    assert chat.orders() == []
    chat("yes")
    assert [o["total"] for o in chat.orders()] == [dish.price * 3]


def test_a_number_over_a_limit_said_in_chat_is_not_applied(chat):  # noqa: F811
    dish = find_dish(where=lambda d: 100 <= d.price <= 150)
    chat.model.replies = [add(dish), preview()]
    chat(f"one {dish.name} under 200")
    said = reply_text(chat("make it ten"))
    assert "left your cart as it was" in said
    assert cart_after(chat)["items"][0]["quantity"] == 1 and chat.orders() == []


def test_with_two_dishes_the_model_is_asked_which_one(chat):  # noqa: F811
    first = find_dish()
    second = find_dish(where=lambda d: d.restaurant_id == first.restaurant_id and d.name != first.name)
    chat.model.replies = [add(first), add(second), preview()]
    chat("two different things")
    chat.model.replies = [Reply(content="Which one should be three?")]
    assert reply_text(chat("make it three")).endswith("?")


@pytest.mark.parametrize("message", [
    "make it 40 minutes", "make it 300", "make it spicy", "yes but make it two", "make it under 500",
    "make it half", "do not make it two"])
def test_other_requests_are_left_to_the_model(message):
    assert _asked_quantity(message) is None
