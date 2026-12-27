"""Which limits carry from a search to the order, checked the way an outside assistant would: over MCP.

A search filter is not an order limit (browsing must not restrict the cart); a limit passed to add_to_cart or
preview_order is, and nothing later can loosen it without saying so.
"""

from conftest import find_dish
from test_http import base_url, mcp_session, new_token  # noqa: F401  (fixtures)

from app.db import session_scope
from app.models import Restaurant
from app.services import catalog, users


def times(token):
    """(a quick dish, a slow one from the same kitchen, the quick one's delivery time for this user)."""
    quick = find_dish(where=lambda d: d.prep_minutes <= 12)
    slow = find_dish(where=lambda d: d.restaurant_id == quick.restaurant_id and d.prep_minutes >= 25)
    with session_scope() as db:
        user = users.authenticate(db, token)
        return quick, slow, catalog.eta_for(user, db.get(Restaurant, quick.restaurant_id), quick.prep_minutes)


def test_the_server_says_which_limits_carry(base_url):  # noqa: F811
    async def scenario(client):
        return client.instructions, {t.name: t for t in (await client.list_tools()).tools}

    instructions, tools = mcp_session(base_url, new_token(base_url), scenario)
    assert "Search filters are not order limits" in instructions
    search = tools["search_restaurants"].input_schema["properties"]
    assert "this search only" in search["max_price"]["description"]
    assert "this search only" in search["max_eta_minutes"]["description"]
    for name in ("add_to_cart", "preview_order"):
        properties = tools[name].input_schema["properties"]
        assert "whole order" in properties["max_total"]["description"]
        assert "does not bind" in properties["max_eta_minutes"]["description"]


def test_a_search_filter_alone_does_not_restrict_the_order(base_url):  # noqa: F811
    token = new_token(base_url)
    quick, slow, limit = times(token)

    async def scenario(client):
        await client.call_tool("search_restaurants", {"max_eta_minutes": limit, "max_price": quick.price})
        added = await client.call_tool("add_to_cart", {"dish_id": slow.id})
        assert not added.is_error, added.content
        return added.structured_content

    cart = mcp_session(base_url, token, scenario)
    assert cart["max_total"] is None and cart["max_eta_minutes"] is None and cart["eta_minutes"] > limit


def test_limits_passed_to_the_order_hold_from_there_on(base_url):  # noqa: F811
    token = new_token(base_url)
    quick, slow, limit = times(token)

    async def scenario(client):
        first = await client.call_tool("add_to_cart", {"dish_id": quick.id, "max_eta_minutes": limit,
                                                       "max_total": quick.price + slow.price - 1})
        assert not first.is_error, first.content
        late = await client.call_tool("add_to_cart", {"dish_id": slow.id})  # says nothing about limits
        assert late.is_error and ("over_max" in late.content[0].text)
        dear = await client.call_tool("add_to_cart", {"dish_id": quick.id, "quantity": 49})
        assert dear.is_error and "over_max_total" in dear.content[0].text
        loose = await client.call_tool("preview_order", {"max_eta_minutes": 500, "max_total": 100000})
        assert not loose.is_error, loose.content
        return loose.structured_content

    preview = mcp_session(base_url, token, scenario)
    assert preview["cart"]["max_eta_minutes"] == limit
    assert preview["cart"]["max_total"] == quick.price + slow.price - 1
    assert [i["dish_id"] for i in preview["cart"]["items"]] == [quick.id]
    assert any("was not applied" in w for w in preview["cart"]["warnings"])


def test_a_limit_first_stated_at_preview_is_checked(base_url):  # noqa: F811
    token = new_token(base_url)
    quick, slow, limit = times(token)

    async def scenario(client):
        await client.call_tool("add_to_cart", {"dish_id": slow.id})
        refused = await client.call_tool("preview_order", {"max_eta_minutes": limit})
        assert refused.is_error and "over_max_eta" in refused.content[0].text
        again = await client.call_tool("preview_order", {})  # the limit is remembered
        assert again.is_error

    mcp_session(base_url, token, scenario)
