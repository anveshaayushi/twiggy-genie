"""The caps on model-backed chat messages."""

import httpx
import pytest
from test_agent import chat, of, prepare, server  # noqa: F401  (fixtures)

from app.agent import limits
from app.agent.llm import Reply
from app.config import get_settings


@pytest.fixture(autouse=True)
def fresh_counts():
    limits.clear()
    yield
    limits.clear()


def cap(monkeypatch, per_user=100, per_day=100):
    monkeypatch.setattr(get_settings(), "chat_per_user_per_hour", per_user)
    monkeypatch.setattr(get_settings(), "chat_per_day", per_day)


def talk(model, turns=1):
    model.replies = [Reply(content="Noted.") for _ in range(turns)]


def test_a_user_over_the_hourly_cap_never_reaches_the_model(chat, monkeypatch):  # noqa: F811
    cap(monkeypatch, per_user=2)
    talk(chat.model, 2)
    chat("one")
    chat("two")
    events = chat("three")
    assert "this hour" in of(events, "error")[0]["message"] and chat.model.calls == 2


def test_the_daily_cap_covers_every_account(chat, server, monkeypatch):  # noqa: F811
    cap(monkeypatch, per_day=1)
    talk(chat.model)
    chat("one")
    _, url = server
    token = httpx.post(f"{url}/api/eval/token",
                       json={"diet": "veg", "allergens": [], "city": "Pune"}).json()["token"]
    reply = httpx.post(f"{url}/api/chat", json={"message": "hello"}, headers={"Authorization": f"Bearer {token}"})
    assert "limit for today" in reply.text and chat.model.calls == 1


def test_the_hour_moves_on(chat, monkeypatch):  # noqa: F811
    cap(monkeypatch, per_user=1)
    now = [1000.0]
    monkeypatch.setattr(limits, "_clock", lambda: now[0])
    talk(chat.model, 2)
    chat("one")
    assert of(chat("two"), "error")
    now[0] += limits.HOUR
    assert not of(chat("three"), "error") and chat.model.calls == 2


def test_a_yes_still_places_the_order_at_the_cap(chat, monkeypatch):  # noqa: F811
    cap(monkeypatch, per_user=1)
    prepare(chat.model)
    chat("get me something")
    assert of(chat("yes"), "order") and len(chat.orders()) == 1


def test_a_refused_message_still_cancels_the_waiting_preview(chat, monkeypatch):  # noqa: F811
    cap(monkeypatch, per_user=1)
    prepare(chat.model)
    chat("get me something")
    assert of(chat("make it two"), "error")
    chat("yes")
    assert chat.orders() == []
