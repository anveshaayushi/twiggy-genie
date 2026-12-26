"""A refusal says why: an allergy or the diet, not just "not available"."""

from app.agent import loop

# On menus in Chennai, and every version of it carries shellfish.
PRAWN = "prawn curry"


def test_an_allergy_is_named(make_user):
    token, _ = make_user(allergens=["shellfish"], city="Chennai")
    sentence, words = loop._why_not(token, PRAWN)
    assert "Prawn Curry" in sentence and "shellfish" in sentence and words == ["shellfish"]
    note, must_say, _ = loop._ask_first(token, "order a prawn curry")
    assert note.startswith("Not added") and must_say == sentence


def test_the_diet_is_named(make_user):
    token, _ = make_user(diet="veg", city="Chennai")
    sentence, _ = loop._why_not(token, PRAWN)
    assert "your veg diet" in sentence


def test_no_reason_is_invented(make_user):
    token, _ = make_user(city="Chennai")
    assert loop._why_not(token, PRAWN) == ("", [])
    assert loop._why_not(token, "sushi") == ("", [])
