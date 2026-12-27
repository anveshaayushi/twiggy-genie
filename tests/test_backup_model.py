"""When the main model is at its rate limit, a second one answers. The client is faked: no network."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import httpx2
import pytest
from conftest import find_dish
from openai import APIConnectionError, APITimeoutError, AuthenticationError, InternalServerError, RateLimitError
from test_agent import server  # noqa: F401  (fixture)

from app.agent import llm


def limited() -> RateLimitError:
    request = httpx2.Request("POST", "https://example.invalid/chat/completions")
    return RateLimitError("limit", response=httpx2.Response(429, request=request), body=None)


def failure(kind):
    request = httpx2.Request("POST", "https://example.invalid/chat/completions")
    if kind is APITimeoutError:
        return APITimeoutError(request=request)
    if kind is APIConnectionError:
        return APIConnectionError(request=request)
    status = 401 if kind is AuthenticationError else 503
    return kind("failed", response=httpx2.Response(status, request=request), body=None)


class FakeClient:
    def __init__(self, limited_models=(), failing=None):
        self.limited, self.asked = set(limited_models), []
        self.failing, self.retries = dict(failing or {}), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def with_options(self, *, max_retries):
        self.retries.append(max_retries)
        return self

    async def create(self, *, model, messages, **_):
        self.asked.append((model, messages))
        if model in self.limited:
            raise limited()
        if model in self.failing:
            raise failure(self.failing[model])

        async def stream():
            function = SimpleNamespace(name="search_restaurants", arguments="{}")
            part = SimpleNamespace(index=0, id="call_1", function=function,
                                   model_extra={"extra_content": {"google": {"thought_signature": model}}})
            delta = SimpleNamespace(content=None, tool_calls=[part])
            yield SimpleNamespace(usage=None, choices=[SimpleNamespace(delta=delta)])

        return stream()


def make(limited_models=(), fallback="backup") -> llm.OpenAICompatModel:
    model = llm.OpenAICompatModel("key", "https://example.invalid/v1/", "main", fallback)
    model.client = FakeClient(limited_models)
    return model


def complete(model, history):
    async def on_text(_):
        pass

    return asyncio.run(model.complete(history, [], on_text))


ASK = [{"role": "user", "content": "dinner"}]


def names(model) -> list[str]:
    return [name for name, _ in model.client.asked]


def test_main_model_answers_when_it_can():
    model = make()
    reply = complete(model, ASK)
    assert names(model) == ["main"] and not reply.fallback


def test_backup_takes_over_and_the_main_one_rests():
    model = make({"main"})
    assert complete(model, ASK).fallback
    assert complete(model, ASK).fallback
    assert names(model) == ["main", "backup", "backup"]  # the second message did not wait on the limited model


def test_both_limited_reports_the_limit():
    with pytest.raises(RateLimitError):
        complete(make({"main", "backup"}), ASK)


def test_without_a_backup_the_limit_is_reported():
    model = make({"main"}, fallback="")
    with pytest.raises(RateLimitError):
        complete(model, ASK)
    assert names(model) == ["main"]


def test_each_model_gets_only_its_own_signature():
    model = make({"main"})
    history = [*ASK, complete(make(), ASK).as_message()]  # a tool call made by the main model
    history.append({"role": "tool", "tool_call_id": "call_1", "content": "{}"})
    complete(model, history)
    sent = model.client.asked[-1][1][1]["tool_calls"][0]  # what the backup received
    assert sent["extra_content"] == llm.SKIP_SIGNATURE and "model" not in sent
    assert history[1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "main"  # kept as it was
    own = llm._for("main", "main", history)[1]["tool_calls"][0]
    assert own["extra_content"]["google"]["thought_signature"] == "main" and "model" not in own


@pytest.mark.parametrize("kind", [InternalServerError, APIConnectionError, APITimeoutError])
def test_backup_takes_over_when_the_main_model_is_failing(kind):
    model = make()
    model.client = FakeClient(failing={"main": kind})
    assert complete(model, ASK).fallback
    assert names(model) == ["main", "backup"]


def test_a_rejected_key_is_not_tried_on_the_backup():
    model = make()
    model.client = FakeClient(failing={"main": AuthenticationError})
    with pytest.raises(AuthenticationError):
        complete(model, ASK)
    assert names(model) == ["main"]


def test_the_first_try_never_sleeps_before_switching():
    model = make({"main"})
    complete(model, ASK)
    assert model.client.retries == [0, 2]


# --- The app without the AI ----------------------------------------------------------------------------


def test_a_provider_outage_leaves_manual_ordering_working(server):  # noqa: F811
    """Every model call fails; the chat says so plainly and ordering by hand still goes through."""
    app, url = server

    class Down:
        async def complete(self, messages, tools, on_text):
            raise failure(InternalServerError)

    app.state.model = Down()
    token = httpx.post(f"{url}/api/eval/token",
                       json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    said = httpx.post(f"{url}/api/chat", json={"message": "get me dinner"}, headers=auth, timeout=30).text
    events = [json.loads(line[6:]) for line in said.splitlines() if line.startswith("data: ")]
    [problem] = [e for e in events if e["type"] == "error"]
    assert "You can still order from Restaurants." in problem["message"]

    dish = find_dish()
    assert httpx.post(f"{url}/api/cart/items", json={"dish_id": dish.id}, headers=auth).status_code == 200
    shown = httpx.post(f"{url}/api/orders/preview", json={}, headers=auth).json()
    placed = httpx.post(f"{url}/api/orders", json={"confirmation_id": shown["confirmation_id"]}, headers=auth)
    assert placed.status_code == 200 and placed.json()["total"] == dish.price
