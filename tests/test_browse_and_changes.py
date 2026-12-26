"""Questions are not orders, a new diet or allergy clears what it rules out, and "not available" follows a search."""

import pytest
from conftest import find_dish
from test_agent import call, chat, of, server  # noqa: F401  (fixtures)
from test_agent_quality import add, cart_after, preview, text

from app.agent.browse import is_browsing
from app.agent.llm import Reply

# --- "What can I get?" -------------------------------------------------------------------------------


@pytest.mark.parametrize("message", [
    "What is in the North Indian places that I can get under 200 rupees?", "what can i get under 200?",
    "What can I order in 30 minutes?", "which restaurants serve biryani?", "show me the menu of Dosa House 41",
    "do you have paneer biryani?", "Is there any sushi?", "kya milega 200 ke andar", "what desserts are there"])
def test_a_question_about_what_there_is_counts_as_browsing(message):
    assert is_browsing(message)


@pytest.mark.parametrize("message", [
    "order me some sushi", "Can I get a masala dosa?", "Is there paneer biryani? Order one.",
    "do you have chicken biryani, send me two", "get me a north indian dinner", "kuch teekha mangwa do",
    "two masala dosas", "Order something spicy under 300", "something nice",
    "what is there for dinner, get something under 200", "do you have dosa? if so send one"])
def test_an_order_is_not_mistaken_for_a_question(message):
    assert not is_browsing(message)


def test_a_browsing_question_cannot_fill_the_cart_or_start_an_order(chat):  # noqa: F811
    chat.model.replies = [
        add(find_dish()),
        preview(),
        Reply(content="Dal Tadka is the pick. Shall I add it?"),
    ]
    events = chat("What can I get under 200 rupees?")
    assert "add_to_cart" not in chat.model.tools and "preview_order" not in chat.model.tools
    assert "search_restaurants" in chat.model.tools
    assert not of(events, "preview") and not of(events, "tool_call")
    assert not cart_after(chat)["items"]
    chat.model.replies = [Reply(content="What would you like?")]
    chat("yes")
    assert not chat.orders()


def test_the_next_order_can_add_again(chat):  # noqa: F811
    chat.model.replies = [Reply(content="Plenty. Any cuisine?")]
    chat("what can i get tonight?")
    chat.model.replies = [add(find_dish()), preview()]
    assert of(chat("add the cheapest one"), "preview")
    assert "add_to_cart" in chat.model.tools


# --- A diet or allergy stated after something is in the cart -----------------------------------------


@pytest.mark.parametrize("dish, message, reason", [
    ({"where": lambda d: d.veg_type == "nonveg"}, "actually I am vegetarian", "not vegetarian"),
    ({"where": lambda d: "dairy" in d.allergens}, "I am allergic to dairy", "contains dairy"),
])
def test_what_a_new_diet_or_allergy_rules_out_leaves_the_cart(chat, dish, message, reason):  # noqa: F811
    chosen = find_dish(**dish)
    chat.model.replies = [add(chosen), preview()]
    chat("get me dinner")
    chat.model.replies = [Reply(content="Noted. What would you like instead?")]
    events = chat(message)
    notice = of(events, "notice")[0]["text"]
    assert notice.startswith(f"I took {chosen.name} out of your cart because it ") and reason in notice
    assert "Do not add it back" in chat.model.last_messages[0]["content"]
    assert not cart_after(chat)["items"]
    chat.model.replies = [Reply(content="What would you like?")]
    chat("yes")
    assert not chat.orders()


def test_two_ruled_out_dishes_are_both_named(chat):  # noqa: F811
    first = find_dish(where=lambda d: "dairy" in d.allergens)
    second = find_dish(where=lambda d: "dairy" in d.allergens and d.restaurant_id == first.restaurant_id
                       and d.id != first.id)
    chat.model.replies = [add(first), add(second), preview()]
    chat("get me dinner")
    chat.model.replies = [Reply(content="Noted.")]
    notice = of(chat("dairy puts me in hospital"), "notice")[0]["text"]
    assert notice.startswith(f"I took {first.name} and {second.name} out of your cart: ")
    assert not cart_after(chat)["items"]


def test_another_kitchen_needs_no_extra_question_once_the_cart_is_cleared(chat):  # noqa: F811
    meat = find_dish(where=lambda d: d.veg_type == "nonveg")
    veg = find_dish(where=lambda d: d.veg_type == "veg" and d.restaurant_id != meat.restaurant_id)
    chat.model.replies = [add(meat), preview()]
    chat("get me dinner")
    chat.model.replies = [add(veg), preview()]
    events = chat("actually I am vegetarian, get me something else")
    shown = of(events, "preview")[0]["preview"]["cart"]["items"]
    assert [i["dish_id"] for i in shown] == [veg.id]


@pytest.mark.parametrize("message", ["make it two", "and a coke please", "is this veg?"])
def test_an_ordinary_message_takes_nothing_out(chat, message):  # noqa: F811
    meat = find_dish(where=lambda d: d.veg_type == "nonveg")
    chat.model.replies = [add(meat), preview()]
    chat("get me dinner")
    chat.model.replies = [Reply(content="Sure.")]
    assert not of(chat(message), "notice")
    assert [i["dish_id"] for i in cart_after(chat)["items"]] == [meat.id]


# --- "Not available" comes after a search ------------------------------------------------------------


def search():
    return Reply(tool_calls=[call("search_restaurants", cuisine="Chinese")])


def test_the_model_is_sent_back_to_search_before_it_says_no(chat):  # noqa: F811
    chat.model.replies = [
        Reply(content="We don't have sushi. Try Chinese?"),
        search(),
        Reply(content="We don't have sushi, but there is Chinese food nearby. Shall I pick one?"),
    ]
    events = chat("order me some sushi")
    assert [e["name"] for e in of(events, "tool_call")] == ["search_restaurants"]
    assert text(events) == "We don't have sushi, but there is Chinese food nearby. Shall I pick one?"


def test_it_is_sent_back_only_once(chat):  # noqa: F811
    chat.model.replies = [Reply(content="We don't have sushi."), Reply(content="We don't have sushi.")]
    events = chat("order me some sushi")
    assert text(events) == "We don't have sushi." and not chat.model.replies


def test_no_after_a_search_is_left_alone(chat):  # noqa: F811
    chat.model.replies = [search(), Reply(content="There is no sushi here. Some noodles instead?")]
    events = chat("order me some sushi")
    assert not of(events, "retract") and not chat.model.replies
