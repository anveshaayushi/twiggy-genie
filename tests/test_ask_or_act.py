"""When the model only asks "shall I add it?", it is told once to add the dish. Asking stays where it is right."""

import pytest
from conftest import find_dish
from test_agent import ScriptedModel, call, chat, of, server  # noqa: F401  (pytest fixtures)

from app.agent.act import only_needs_adding
from app.agent.browse import is_browsing
from app.agent.llm import Reply
from app.agent.vague import is_vague

MAY_I = "The Chilli Paneer at Chaat Darbar is rated 4.7. Shall I add it to your cart?"


@pytest.mark.parametrize("message, reply", [
    ("something chinese, I can't eat gluten", MAY_I),
    ("lunch under 300", "I picked the Veg Thali. Would you like me to add it?"),
    ("a light dinner", "Shall I add the Millet Khichdi to your cart?"),
    ("kuch meetha mangwa do", "Gulab Jamun mil raha hai. Cart mein add kar doon?"),
])
def test_a_request_for_food_is_acted_on(message, reply):
    assert only_needs_adding(message, reply)


@pytest.mark.parametrize("message, reply", [
    # The user asked to hear about food, not for it to be added.
    ("what chinese food can I get?", MAY_I),
    ("suggest a chinese dish", MAY_I),
    ("kuch batao chinese mein", MAY_I),
    # The reply says what it found is not what was asked: the user decides.
    ("get me some sushi", "We don't have sushi. Shall I add the Veg Manchurian to your cart?"),
    ("get me some sushi", "There is no sushi here. Shall I add it instead?"),
    ("butter chicken under 200", "The cheapest is over your limit. Shall I add it?"),
    ("butter chicken", "I could not find it, but Kadai Paneer is good. Shall I add it?"),
    # A real choice between dishes.
    ("something spicy", "Shall I add the Vada Pav or the Dabeli to your cart?"),
    ("something spicy", "Which one would you like?"),
])
def test_a_real_question_stands(message, reply):
    assert not only_needs_adding(message, reply)


def searched_then_asked(model):
    model.replies = [
        Reply(tool_calls=[call("search_restaurants", cuisine="North Indian")]),
        Reply(content=MAY_I),
    ]


def test_the_order_is_shown_without_an_extra_turn_and_still_waits_for_yes(chat):  # noqa: F811
    searched_then_asked(chat.model)
    chat.model.replies += [Reply(tool_calls=[call("add_to_cart", dish_id=find_dish().id)]),
                           Reply(tool_calls=[call("preview_order")])]
    events = chat("get me a north indian dinner")
    assert of(events, "preview") and not chat.orders()
    assert of(events, "retract")  # the question the user would have seen is taken back
    assert chat.model.calls == 4


def test_the_model_is_told_only_once(chat):  # noqa: F811
    searched_then_asked(chat.model)
    chat.model.replies += [Reply(content=MAY_I)]
    events = chat("get me a north indian dinner")
    assert not of(events, "preview") and chat.model.calls == 3
    assert MAY_I in "".join(e["text"] for e in of(events, "token"))


def test_a_question_about_what_there_is_adds_nothing(chat):  # noqa: F811
    searched_then_asked(chat.model)
    events = chat("what north indian food can I get?")
    assert chat.model.calls == 2 and not of(events, "preview")
    assert not chat.orders()


def test_without_a_search_the_question_stands(chat):  # noqa: F811
    chat.model.replies = [Reply(content=MAY_I)]
    events = chat("get me that thing")
    assert chat.model.calls == 1 and not of(events, "preview")


def test_not_on_the_menu_is_only_said_after_looking(chat):  # noqa: F811
    chat.model.replies = [
        Reply(content="I'm sorry, but I don't have sushi on the menu. Would you like something else?"),
        Reply(tool_calls=[call("search_restaurants", dish="sushi")]),
        Reply(content="No restaurant here lists sushi. Shall I find you something Chinese instead?"),
    ]
    events = chat("order me some sushi")
    assert of(events, "retract") and chat.model.calls == 3
    assert [e["name"] for e in of(events, "tool_call")] == ["search_restaurants"]


@pytest.mark.parametrize("message, browsing", [
    ("suggest a good chinese dish, no shellfish", True),
    ("can you suggest something with paneer", True),
    ("what do you recommend for dinner?", True),
    ("kuch chinese suggest karo", True),
    ("suggest a biryani and order it", False),
    ("order from Spice House 7, whatever they recommend", False),
    ("get me whatever you recommend", False),
    ("something chinese, I can't eat gluten", False),
])
def test_asking_for_an_idea_is_not_an_order(message, browsing):
    assert is_browsing(message) is browsing


@pytest.mark.parametrize("message, vague", [
    ("surprise me", True),
    ("surprise me with something", True),
    ("surprise me with something sweet", False),
    ("clear my cart and surprise me", False),
])
def test_surprise_me_alone_gets_a_question(message, vague):
    assert is_vague(message) is vague
