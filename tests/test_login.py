"""Password guessing is limited, and logging out ends the token."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PROFILE = {"diet": "veg", "allergens": [], "city": "Mumbai", "budget": 500}


@pytest.fixture
def client():
    with TestClient(create_app()) as client:  # a fresh app: its MCP server can only be started once
        yield client


def signed_up(client) -> dict:
    account = {"email": f"{uuid.uuid4().hex[:10]}@example.com", "password": "correct-horse-1"}
    assert client.post("/api/auth/signup", json=account | {"profile": PROFILE}).status_code == 200
    return account


def login(client, account, password=None):
    return client.post("/api/auth/login", json=account | ({"password": password} if password else {}))


def test_wrong_passwords_are_limited_even_when_sent_together(client):
    account, other = signed_up(client), signed_up(client)
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda i: login(client, account, f"wrong-pass-{i}").status_code, range(40)))
    assert codes.count(401) == 10 and codes.count(429) == 30
    assert login(client, account).status_code == 429  # the right password waits too
    assert login(client, other).status_code == 200  # other accounts are not affected


def test_a_right_password_clears_the_count(client):
    account = signed_up(client)
    for _ in range(3):
        for i in range(9):
            assert login(client, account, f"wrong-pass-{i}").status_code == 401
        assert login(client, account).status_code == 200


def test_logout_ends_that_token_and_no_other(client):
    account = signed_up(client)
    first, second = (login(client, account).json()["token"] for _ in range(2))

    def auth(token):
        return {"Authorization": f"Bearer {token}"}

    assert client.post("/api/auth/logout", headers=auth(first)).status_code == 204
    assert client.get("/api/profile", headers=auth(first)).status_code == 401
    assert client.post("/mcp", headers=auth(first), json={}).status_code == 401
    assert client.get("/api/profile", headers=auth(second)).status_code == 200
    assert client.post("/api/auth/logout").status_code == 401
