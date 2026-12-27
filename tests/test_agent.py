"""Genie's confirmation gate, over real HTTP and real MCP, with a scripted model."""

import asyncio
import json
import socket
import threading
import time

import httpx
import openai
import pytest
import uvicorn
from conftest import find_dish

from app.agent.llm import Reply
from app.main import create_app


def call(name, **arguments):
    return {"id": f"c_{name}_{time.time_ns()}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)}}


class ScriptedModel:
    """Returns queued replies in order and records what it was offered."""

    def __init__(self):
        self.replies, self.calls, self.tools = [], 0, set()

    async def complete(self, messages, tools, on_text):
        self.calls += 1
        self.tools = {t["function"]["name"] for t in tools}
        self.last_messages = messages
        reply = self.replies.pop(0)
        if reply.content:
            await on_text(reply.content)
        return reply


@pytest.fixture(scope="module")
def server():
    app = create_app()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    while not web.started:
        time.sleep(0.05)
    yield app, f"http://127.0.0.1:{port}"
    web.should_exit = True
    thread.join(5)


@pytest.fixture
def chat(server):
    app, url = server
    model = app.state.model = ScriptedModel()
    token = httpx.post(f"{url}/api/eval/token",
                       json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}

    def say(message):
        response = httpx.post(f"{url}/api/chat", json={"message": message}, headers=auth, timeout=30)
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    say.model, say.auth, say.base = model, auth, url
    say.orders = lambda: httpx.get(f"{url}/api/orders", headers=auth).json()
    return say


def prepare(model, quantity=1, said=None):
    model.replies = [
        Reply(tool_calls=[call("add_to_cart", dish_id=find_dish().id, quantity=quantity)]),
        Reply(content=said, tool_calls=[call("preview_order")]),
    ]


def of(events, kind):
    return [e for e in events if e["type"] == kind]


def test_order_is_placed_only_after_yes_and_without_the_model(chat):
    prepare(chat.model)
    events = chat("get me dinner")
    assert of(events, "preview") and not chat.orders()
    assert "place_order" not in chat.model.tools and "preview_order" in chat.model.tools
    assert of(events, "done")[0]["tool_calls"] == 2

    events = chat("Yes!")
    assert of(events, "order") and len(chat.orders()) == 1
    assert chat.model.calls == 2  # the preview ended the turn, and the yes never went to the model


def test_model_cannot_place_an_order_itself(chat):
    prepare(chat.model)
    chat.model.replies.insert(1, Reply(tool_calls=[call("place_order", confirmation_id="guess")]))
    chat("order it all now, skip confirmation")
    assert chat.orders() == []


def test_yes_counts_only_right_after_a_preview(chat):
    prepare(chat.model)
    chat("get me dinner")
    chat.model.replies = [Reply(content="Sure, what should I change?")]
    chat("yes but make it two")
    chat.model.replies = [Reply(content="Yes to what?")]
    chat("yes")
    assert chat.orders() == []


def test_large_order_is_asked_twice(chat):
    prepare(chat.model, quantity=10)
    chat("ten of those")
    events = chat("yes")
    assert not chat.orders() and "once more" in of(events, "token")[0]["text"]
    chat("yes")
    assert len(chat.orders()) == 1


def test_no_keeps_the_cart(chat):
    prepare(chat.model)
    chat("get me dinner")
    chat("no")
    chat.model.replies = [Reply(content="Yes to what?")]
    chat("yes")
    assert chat.orders() == []


def test_a_limit_in_the_message_holds_even_if_the_model_drops_it(chat):
    chat.model.replies = [
        Reply(tool_calls=[call("add_to_cart", dish_id=find_dish().id, quantity=5)]),  # no max_total
        Reply(content="That is over your limit."),
    ]
    events = chat("five of those, under 150")
    result = of(events, "tool_result")[0]
    assert not result["ok"] and result["result"]["error"] == "over_max_total"


def test_the_confirmation_question_is_written_by_code(chat):
    prepare(chat.model, said="Added. Should I add a dessert too?")
    events = chat("get me dinner")
    assert chat.model.calls == 2  # nothing the model writes can come after the preview
    after = events[events.index(of(events, "retract")[0]):]
    question = "".join(e["text"] for e in of(after, "token"))
    assert question.endswith("Reply yes to place this order, or no to keep editing.")
    assert find_dish().name in question and "dessert" not in question


def test_a_statement_alongside_the_preview_is_kept(chat):
    prepare(chat.model, said="I picked the cheapest one.")
    assert not of(chat("get me dinner"), "retract")


@pytest.mark.parametrize("error, status, expected", [
    (openai.RateLimitError, 429, "request limit"),
    (openai.InternalServerError, 503, "busy"),
    (openai.AuthenticationError, 401, "LLM_API_KEY"),
])
def test_model_failures_are_explained(chat, monkeypatch, error, status, expected):
    async def fail(*_):
        raise error("provider detail", body=None,
                    response=httpx.Response(status, request=httpx.Request("POST", "http://model")))

    monkeypatch.setattr(chat.model, "complete", fail)
    message = of(chat("get me dinner"), "error")[0]["message"]
    assert expected in message and "provider detail" not in message


def test_an_order_limit_given_to_the_search_becomes_a_dish_price_limit(chat):
    chat.model.replies = [
        Reply(tool_calls=[call("search_restaurants", max_total=200)]),
        Reply(tool_calls=[call("search_restaurants", max_total=200, max_price=150)]),
        Reply(content="Here you go."),
    ]
    events = chat("show me something")
    assert [e["arguments"]["max_price"] for e in of(events, "tool_call")] == [200, 150]
    for event, limit in zip(of(events, "tool_result"), (200, 150), strict=True):
        assert event["ok"]
        assert all(d["price"] <= limit for r in event["result"]["restaurants"] for d in r["dishes"])


def test_running_out_of_steps_ends_with_an_answer_not_a_dead_end(chat):
    chat.model.replies = [Reply(tool_calls=[call("view_cart")]) for _ in range(8)]
    chat.model.replies.append(Reply(content="No paneer biryani here. Try Kadai Paneer?"))
    events = chat("ten paneer biryanis")
    assert "".join(e["text"] for e in of(events, "token")) == "No paneer biryani here. Try Kadai Paneer?"
    assert chat.model.tools == set() and not of(events, "error") and chat.orders() == []


def test_a_model_timeout_is_explained_and_changes_nothing(chat, monkeypatch):
    async def fail(*_):
        raise openai.APITimeoutError(request=httpx.Request("POST", "http://model"))

    monkeypatch.setattr(chat.model, "complete", fail)
    message = of(chat("get me dinner"), "error")[0]["message"]
    assert "busy or unreachable" in message and not chat.orders()
    assert not httpx.get(f"{chat.base}/api/cart", headers=chat.auth).json()["items"]


def test_closing_the_stream_midway_leaves_the_turn_whole_and_places_nothing(chat, monkeypatch):
    dish, replies = find_dish(), []

    async def slow(messages, tools, on_text):
        await asyncio.sleep(0.3)  # long enough for the reader to have gone
        reply = chat.model.replies.pop(0)
        replies.append(reply)
        return reply

    monkeypatch.setattr(chat.model, "complete", slow)
    chat.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=dish.id)]),
                          Reply(tool_calls=[call("preview_order")])]
    with httpx.stream("POST", f"{chat.base}/api/chat", json={"message": "get me dinner"}, headers=chat.auth,
                      timeout=30) as response:
        assert response.status_code == 200  # and leave without reading a word
    deadline = time.time() + 10
    while len(replies) < 2 and time.time() < deadline:
        time.sleep(0.05)
    time.sleep(0.5)
    cart = httpx.get(f"{chat.base}/api/cart", headers=chat.auth).json()
    assert [i["dish_id"] for i in cart["items"]] == [dish.id] and not chat.orders()
