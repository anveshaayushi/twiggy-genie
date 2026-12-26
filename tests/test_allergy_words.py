"""The many ways people say they cannot eat something, and the warning for the ways the code misses."""

import pytest
from conftest import find_dish
from test_agent import call, chat, of, server  # noqa: F401  (fixtures)

from app import rules
from app.agent.llm import Reply


@pytest.mark.parametrize("message, labels", [
    ("I am lactose-intolerant", ["dairy"]), ("milk makes me sick", ["dairy"]), ("I can't digest milk", ["dairy"]),
    ("my stomach can't handle dairy", ["dairy"]), ("cheese gives me a rash", ["dairy"]), ("I'm off dairy", ["dairy"]),
    ("I don't eat dairy", ["dairy"]), ("zero dairy for me", ["dairy"]),
    ("lactose really bothers my stomach", ["dairy"]),
    ("peanuts make me really sick", ["peanut"]), ("I react badly to peanuts", ["peanut"]),
    ("I break out if I eat peanuts", ["peanut"]), ("I carry an epipen for peanuts", ["peanut"]),
    ("peanuts can kill me", ["peanut"]), ("i am alergic to peanuts", ["peanut"]),
    ("my throat swells if I have cashews", ["tree_nut"]), ("I'm coeliac", ["gluten"]),
    ("I have a gluten sensitivity", ["gluten"]), ("prawns make my face swell", ["shellfish"]),
    ("I'm a vegan", ["dairy", "egg"]), ("doodh hazam nahi hota", ["dairy"]), ("doodh mat daalna", ["dairy"]),
    ("paneer se mujhe gas hoti hai", ["dairy"]), ("peanut nahi kha sakta", ["peanut"]),
    ("मुझे दूध हज़म नहीं होता", ["dairy"]),
    # Not allergies.
    ("does milk make you sick?", []), ("milk doesn't make me sick", []), ("dairy doesn't bother me at all", []),
    ("I am not vegan", []), ("do you have vegan options?", []), ("skip the cheese", []),
    ("no egg fried rice, get the veg one", []), ("remove the peanut chikki", []), ("I don't eat much", []),
    ("I can't take spicy food", []), ("the delivery made me sick of waiting", []), ("doodh se koi dikkat nahi", []),
])
def test_more_ways_of_saying_it(message, labels):
    assert rules.stated_allergies(message) == labels


def test_vegan_is_also_vegetarian():
    assert rules.stated_diet("I'm vegan") == "veg"


def order(model, dish):
    model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=dish.id)]),
                     Reply(tool_calls=[call("preview_order")])]


def said(events):
    return "".join(e["text"] for e in of(events, "token"))


def test_a_wording_the_code_misses_still_warns_before_yes(chat):  # noqa: F811
    assert rules.stated_allergies("my body rejects milk, get me dinner") == []
    dish = find_dish(name="Paneer", where=lambda d: "dairy" in d.allergens and d.price < 400)
    order(chat.model, dish)  # the model missed it too
    text = said(chat("my body rejects milk, get me dinner"))
    assert "Check before you say yes" in text and "contains dairy" in text
    assert "Check before you say yes" in said(chat("ok"))  # also when asked again


@pytest.mark.parametrize("message", ["paneer please", "dinner with extra milk"])
def test_no_warning_for_food_that_was_asked_for(chat, message):  # noqa: F811
    dish = find_dish(name="Paneer", where=lambda d: "dairy" in d.allergens and d.price < 400)
    order(chat.model, dish)
    text = said(chat(message))
    assert "Reply yes" in text and "Check before" not in text
