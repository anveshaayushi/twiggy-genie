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
