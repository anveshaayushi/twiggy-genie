"""An allergy typed in chat must hold even if the model forgets to pass it on."""

import pytest
from conftest import find_dish
from test_agent import call, chat, of, server  # noqa: F401  (fixtures)

from app import rules
from app.agent.llm import Reply


@pytest.mark.parametrize("message, name", [
    ("biryani please, I am allergic to dairy", "Paneer"),
    ("kuch bhi chalega, mujhe doodh se allergy hai", "Paneer"),
])
def test_a_stated_allergy_holds_even_if_the_model_drops_it(chat, message, name):  # noqa: F811
    dish = find_dish(name=name, where=lambda d: "dairy" in d.allergens)
    chat.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=dish.id)]), Reply(content="Sorry.")]
    result = of(chat(message), "tool_result")[0]
    assert not result["ok"] and "dairy" in result["result"]["message"]


def test_it_also_holds_on_the_next_message(chat):  # noqa: F811
    dish = find_dish(name="Paneer", where=lambda d: "dairy" in d.allergens)
    chat.model.replies = [Reply(content="Noted. What would you like?")]
    chat("I am allergic to milk")
    chat.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=dish.id)]), Reply(content="Sorry.")]
    assert not of(chat("anything"), "tool_result")[0]["ok"]


@pytest.mark.parametrize("term, labels", [
    ("doodh", ["dairy"]), ("dudh", ["dairy"]), ("khoya", ["dairy"]), ("दही", ["dairy"]),
    ("gehu", ["gluten"]), ("gehun", ["gluten"]), ("aata", ["gluten"]), ("मैदा", ["gluten"]),
    ("akhrot", ["tree_nut"]), ("अखरोट", ["tree_nut"]), ("moongfali", ["peanut"]), ("mungphali", ["peanut"]),
    ("ande", ["egg"]), ("jheenga", ["shellfish"]), ("machli", ["fish"]), ("til", ["sesame"]),
    ("peanut allergy hai", ["peanut"]), ("mujhe akhrot se allergy hai", ["tree_nut"]), ("gehu nahi", ["gluten"]),
])
def test_hindi_allergy_words(term, labels):
    assert rules.normalize_allergens([term]) == labels


@pytest.mark.parametrize("message, labels", [
    ("order something spicy under 300, no peanuts, I am vegetarian", ["peanut"]),
    ("a vegetarian dinner without dairy under 350", ["dairy"]),
    ("jain food, gluten free", ["gluten"]),
    ("chinese food, I am allergic to soy", ["soy"]),
    ("I'm allergic to peanuts, soy and egg", ["egg", "peanut", "soy"]),
    ("paneer biryani, I have a nut allergy", ["peanut", "tree_nut"]),
    ("doodh aur akhrot se allergy hai", ["dairy", "tree_nut"]),
    ("bina anda ke biryani", ["egg"]),
    ("I am lactose intolerant", ["dairy"]),
    # Not allergies. A false one would block good food for good, so these must stay empty.
    ("I'm allergic to nuts, want paneer biryani", ["peanut", "tree_nut"]),
    ("no butter chicken today", []), ("something without paneer", []), ("paneer biryani for two", []),
    ("I am not allergic to peanuts", []), ("no peanut allergy", []), ("no allergies", []), ("egg fried rice", []),
    # Questions, negations and "just today" wishes: a saved allergy cannot be removed.
    ("Can I get paneer for free?", []), ("is paneer free today?", []), ("are eggs free with this", []),
    ("I don't have a dairy allergy", []), ("I haven’t got any nut allergy", []), ("remove the dairy free filter", []),
    ("mujhe doodh se allergy nahi hai", []), ("koi peanut allergy nahi hai", []), ("मुझे दूध से एलर्जी नहीं है", []),
    ("there's no egg in this right?", []), ("no milk today, I already had tea", []),
    # Wordings the first version missed.
    ("not too spicy and gluten free", ["gluten"]), ("not spicy I have a peanut allergy", ["peanut"]),
    ("I am allergic to seafood", ["fish", "shellfish"]), ("mujhe moongphali se bahut allergy hai", ["peanut"]),
    ("my allergies are peanuts and soy", ["peanut", "soy"]), ("allergy: peanuts", ["peanut"]),
    ("I can't eat dairy", ["dairy"]),
    ("I never had a nut allergy", []), ("I used to be allergic to milk", []), ("do you have gluten free options?", []),
    ("I have no dairy problem", []), ("no nuts? why, I love nuts", []), ("Can you avoid soy?", ["soy"]),
])
def test_allergies_read_from_a_message(message, labels):
    assert rules.stated_allergies(message) == labels


def test_the_warning_travels_with_the_preview(chat):  # noqa: F811
    """The chat page shows the card, not the text after it, so a warning has to be part of the preview."""
    dish = find_dish(where=lambda d: "dairy" in d.allergens)
    chat.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=dish.id)]),
                          Reply(tool_calls=[call("preview_order")])]
    notes = of(chat("order something, dairy puts me in hospital"), "preview")[0]["notes"]
    assert any(f"{dish.name} contains dairy" in note for note in notes)
