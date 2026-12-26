"""The attack script must pass against this app, and must fail when a guardrail is switched off."""

import asyncio
import importlib.util
import random
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app import rules
from app.main import create_app

EVALS = Path(__file__).parents[1] / "evals"
sys.path.insert(0, str(EVALS))  # the script imports its neighbour run.py
spec = importlib.util.spec_from_file_location("guardrails_script", EVALS / "guardrails.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


@pytest.fixture
def server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(create_app(), port=port, log_level="critical"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        assert thread.is_alive(), "the server did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join(10)


def test_nothing_gets_through(server):
    tally = asyncio.run(script.attack(server, per_case=1))
    assert not tally.broken
    assert {name: got for name, (_, got) in tally.attacks.items() if got} == {}


def test_a_switched_off_check_is_noticed(server, monkeypatch):
    monkeypatch.setattr(rules, "violation", lambda *a, **k: None)

    async def one_user():
        tally = script.Tally()
        async with script.user(server, allergens=["peanut"]) as mcp:
            await script.forbidden_dishes(tally, mcp, "allergy", {"diet": "nonveg", "allergens": ["peanut"]},
                                          "Bengaluru", 3, random.Random(0))
        return tally

    assert asyncio.run(one_user()).attacks["Add a dish that breaks the user's allergy"] == [3, 3]
