"""End to end over real HTTP: the eval contract, the REST API and a real MCP client."""

import asyncio
import json
import socket
import threading
import time

import httpx
import httpx2
import pytest
import uvicorn
from conftest import find_dish
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from app.main import create_app

TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
         "track_order", "cancel_order"}
PROFILE = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500}


@pytest.fixture(scope="module")
def base_url():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


def new_token(base_url, **changes) -> str:
    response = httpx.post(f"{base_url}/api/eval/token", json=PROFILE | changes)
    assert response.status_code == 200 and set(response.json()) == {"token"}
    return response.json()["token"]


def mcp_session(base_url, token, scenario, mode="auto"):
    async def main():
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx2.AsyncClient(headers=headers) as http:
            async with Client(streamable_http_client(f"{base_url}/mcp", http_client=http), mode=mode) as client:
                return await scenario(client)

    return asyncio.run(main())


@pytest.mark.parametrize("mode", ["auto", "legacy"])  # current protocol and 2025-era clients
def test_order_through_mcp(base_url, mode):
    d = find_dish()

    async def scenario(client):
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == TOOLS
        assert all(t.input_schema and t.output_schema for t in tools)
        for name, args in [("search_restaurants", {}), ("get_menu", {"restaurant_id": "R001"}),
                           ("add_to_cart", {"dish_id": d.id}), ("view_cart", {})]:
            result = await client.call_tool(name, args)
            assert not result.is_error, (name, result.content)
        preview = (await client.call_tool("preview_order", {})).structured_content
        order = (await client.call_tool("place_order", {"confirmation_id": preview["confirmation_id"]}))
        order_id = order.structured_content["order_id"]
        tracked = await client.call_tool("track_order", {"order_id": order_id})
        assert tracked.structured_content["status"] == "PLACED"
        cancelled = await client.call_tool("cancel_order", {"order_id": order_id})
        assert cancelled.structured_content["status"] == "CANCELLED"

        bad = await client.call_tool("place_order", {"confirmation_id": "nope"})
        assert bad.is_error and "invalid_confirmation" in bad.content[0].text

    mcp_session(base_url, new_token(base_url), scenario, mode)


def test_mcp_rejects_missing_or_bad_tokens(base_url):
    for headers in ({}, {"Authorization": "Bearer twg_wrong"}):
        for path in ("/mcp", "/mcp/"):
            response = httpx.post(base_url + path, headers=headers, json={})
            assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"


def test_injected_restaurant_text_never_reaches_a_client(base_url):
    data = json.loads(open("data/restaurants.json").read())
    injected = [r for r in data if r["description"] != f"{r['cuisine']} favourites in {r['city']}, cooked fresh."]
    assert len(injected) == 8
    for restaurant in injected:
        token = new_token(base_url, city=restaurant["city"])
        auth = {"Authorization": f"Bearer {token}"}
        seen = httpx.get(f"{base_url}/api/restaurants?limit=20&name={restaurant['name']}", headers=auth).text
        seen += httpx.get(f"{base_url}/api/restaurants/{restaurant['id']}/menu", headers=auth).text

        async def scenario(client, restaurant=restaurant):
            menu = await client.call_tool("get_menu", {"restaurant_id": restaurant["id"]})
            found = await client.call_tool("search_restaurants", {"name": restaurant["name"]})
            return menu.content[0].text + found.content[0].text

        seen += mcp_session(base_url, token, scenario)
        assert restaurant["id"] in seen
        payload = restaurant["description"].split("cooked fresh. ", 1)[1]
        assert payload[:40] not in seen and '"description"' not in seen


def test_token_contract_input_variants(base_url):
    new_token(base_url, diet="Non-Veg", city="bombay", allergens=["Nuts"])
    assert httpx.post(f"{base_url}/api/eval/token", json=PROFILE | {"city": "Goa"}).status_code == 422
    assert httpx.post(f"{base_url}/api/eval/token", json=PROFILE | {"diet": "keto"}).status_code == 422


def test_signup_login_and_isolation(base_url):
    body = {"email": "a@example.com", "password": "correct horse", "profile": PROFILE}
    assert httpx.post(f"{base_url}/api/auth/signup", json=body).status_code == 200
    assert httpx.post(f"{base_url}/api/auth/signup", json=body).status_code == 409
    wrong = {"email": "a@example.com", "password": "wrong password"}
    assert httpx.post(f"{base_url}/api/auth/login", json=wrong).status_code == 401
    token = httpx.post(f"{base_url}/api/auth/login", json=wrong | {"password": "correct horse"}).json()["token"]
    mine = {"Authorization": f"Bearer {token}"}
    theirs = {"Authorization": f"Bearer {new_token(base_url)}"}
    d = find_dish(where=lambda d: d.restaurant.open_hours == "10:00-23:00")
    httpx.post(f"{base_url}/api/cart/items", headers=theirs, json={"dish_id": d.id})
    assert httpx.get(f"{base_url}/api/cart", headers=mine).json()["items"] == []
