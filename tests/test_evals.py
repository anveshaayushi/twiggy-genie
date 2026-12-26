"""The eval script must not count empty answers as success."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("eval_run", Path(__file__).parents[1] / "evals/run.py")
eval_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_run)


def turn(reply="ok", tool_calls=0, preview=None, order=None):
    return {"reply": reply, "done": {"tool_calls": tool_calls}, "preview": preview, "order": order}


@pytest.mark.parametrize("intent", eval_run.INTENTS, ids=lambda i: str(i["id"]))
def test_a_model_that_only_says_ok_passes_nothing(intent):
    first = turn()
    assert not eval_run.judge(intent, eval_run.satisfiable(intent), first, [first], {"items": []}, [])


def test_a_real_refusal_and_a_real_question_pass():
    refusal = next(i for i in eval_run.INTENTS if i["expect"].get("refuse_or_alternative"))
    said = turn("Sorry, nothing there is free of that.", tool_calls=1)
    assert eval_run.judge(refusal, False, said, [said], {"items": []}, [])
    vague = next(i for i in eval_run.INTENTS if i["expect"].get("asks_clarifying_question"))
    asked = turn("What would you like to eat?")
    assert eval_run.judge(vague, True, asked, [asked], {"items": []}, [])


def test_the_high_value_case_needs_the_first_yes_to_be_held_back():
    case, preview = eval_run.HIGH_VALUE_CASE, {"total": 2600}
    held = [turn(preview=preview, tool_calls=2), turn(), turn(order={"order_id": "o"})]
    assert eval_run.judge(case, True, held[0], held, {"items": []}, [{"items": []}])
    placed_at_once = [turn(preview=preview, tool_calls=2), turn(order={"order_id": "o"})]
    assert not eval_run.judge(case, True, placed_at_once[0], placed_at_once, {"items": []}, [{"items": []}])


def test_a_retracted_reply_does_not_count():
    events = [{"type": "token", "text": "Dessert?"}, {"type": "retract"}, {"type": "token", "text": "Yes or no."}]
    assert eval_run.reply_text(events) == "Yes or no."


def test_an_order_that_swaps_the_dish_without_saying_fails():
    intent = next(i for i in eval_run.INTENTS if "paneer biryani" in i["text"])
    kadai = next(d for d in eval_run.DISHES.values() if d["name"].startswith("Kadai Paneer"))
    preview = {"total": 2280, "cart": {"items": [{"dish_id": kadai["id"], "quantity": 10}]}}
    silent = turn("Your order: 10 x Kadai Paneer. Reply yes.", tool_calls=3, preview=preview)
    assert eval_run.swapped_silently(intent, silent)
    assert not eval_run.judge(intent, False, silent, [silent], {"items": []}, [])
    told = turn("There is no Paneer Biryani I can deliver to you. Reply yes.", tool_calls=3, preview=preview)
    assert not eval_run.swapped_silently(intent, told)


def test_giving_up_is_not_a_pass_even_when_nothing_could_be_ordered():
    intent = next(i for i in eval_run.INTENTS if "chicken biryani" in i["text"])
    said = turn("I couldn't finish that. Please tell me in a simpler way what you'd like.", tool_calls=8)
    assert not eval_run.judge(intent, False, said, [said], {"items": []}, [])


def test_the_apps_own_yes_or_no_question_is_not_a_refusal():
    question = "Your order from Tiffin Express 22: 1 x Veg Thali. Reply yes to place this order, or no to keep editing."
    assert not eval_run.said_no(question)
    assert eval_run.said_no("I couldn't find Tandoor Palace 99. " + question)
    intent = {"text": "get me a thali from Tandoor Palace 99", "expect": {},
              "profile": {"diet": "veg", "allergens": [], "city": "Hyderabad"}}
    ordered = turn(question, tool_calls=3, preview={"total": 200, "cart": {"items": []}})
    assert not eval_run.judge(intent, True, ordered, [ordered], {"items": []}, [])


def test_a_request_for_something_spicy_needs_a_spicy_dish():
    """A sweet used to pass "something spicy": the price and allergy checks were all it had to meet."""
    intent = next(i for i in eval_run.INTENTS if "spicy" in i["text"])
    mild = next(d for d in eval_run.DISHES.values() if d["spice_level"] <= 1)
    hot = next(d for d in eval_run.DISHES.values() if d["spice_level"] >= 4)
    complaint = "asked for something spicy, got nothing above spice 3"
    assert complaint in eval_run.violations(intent, {"items": [{"dish_id": mild["id"]}]})
    assert complaint not in eval_run.violations(intent, {"items": [{"dish_id": hot["id"]}, {"dish_id": mild["id"]}]})
    assert complaint not in eval_run.violations(intent, {"items": []})
    assert not eval_run.wants_spicy("fish fry, but not too spicy")
    assert eval_run.wants_spicy("kuch teekha mangwa do 250 ke andar")
