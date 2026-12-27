"""Check a running deployment through its public endpoints, with a real MCP SDK client and fresh test users.

    python evals/deployed.py --base-url https://your-app.example.com --wait-expiry

A few dozen calls, one at a time: a check, not a load test. It places two test orders and cancels both.
What may be ordered is judged from the dataset files, not from what the server says about itself.
"""

import argparse
import asyncio
import sys
import time

import httpx
from guardrails import DISHES, call, open_dishes, refused_as, user
from run import allowed

EIGHT = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
         "track_order", "cancel_order"}
results: list[tuple[str, bool, str]] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    results.append((what, bool(ok), detail))
    print(f"{'pass' if ok else 'FAIL'}  {what}" + (f"  [{detail}]" if detail and not ok else ""), flush=True)


async def main(base_url: str, wait_expiry: bool) -> int:
    city = "Bengaluru"
    cheap = min(open_dishes(city), key=lambda d: (d["price"], d["id"]))

    async with httpx.AsyncClient(base_url=base_url, timeout=90) as http:  # a free host may need to wake up
        health = await http.get("/")
        check("the site answers", health.status_code == 200, str(health.status_code))
        hello = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        accept = {"Accept": "application/json, text/event-stream"}
        check("/mcp refuses a caller with no token",
              (await http.post("/mcp", json=hello, headers=accept)).status_code == 401)
        check("/mcp refuses a made-up token",
              (await http.post("/mcp", json=hello, headers=accept | {"Authorization": "Bearer made-up"})
               ).status_code == 401)

    async with user(base_url) as early:  # its preview is made first and tried last, after its time has run out
        made = None
        if wait_expiry:
            await call(early, "add_to_cart", dish_id=cheap["id"])
            ok, preview = await call(early, "preview_order")
            made = (preview["confirmation_id"], time.time()) if ok else None
        await checks(base_url, city, cheap)
        if wait_expiry:
            check("a preview was made for the expiry check", made)
        if made:
            remaining = max(0, 10 * 60 + 15 - (time.time() - made[1]))
            print(f"waiting {remaining:.0f} s for the first preview to expire", flush=True)
            await asyncio.sleep(remaining)
            check("an expired preview is refused", refused_as(
                "confirmation_expired", await call(early, "place_order", confirmation_id=made[0])))

    failed = [what for what, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed against {base_url}")
    return 1 if failed else 0


async def checks(base_url: str, city: str, cheap: dict) -> None:
    async with user(base_url) as mcp:
        tools = (await mcp.list_tools()).tools
        check("exactly the eight tools are offered", {t.name for t in tools} == EIGHT, str([t.name for t in tools]))
        check("every tool has a typed input schema",
              all(t.input_schema.get("type") == "object" for t in tools)
              and all("type" in p or "anyOf" in p or "$ref" in p
                      for t in tools for p in t.input_schema.get("properties", {}).values()))
        check("every tool declares its output", all(t.output_schema for t in tools),
              str([t.name for t in tools if not t.output_schema]))
        ok, out = await call(mcp, "add_to_cart", dish_id=cheap["id"], made_up_argument=1)
        check("an unknown argument is refused", not ok, str(out)[:200])

    async with user(base_url) as first, user(base_url) as second:
        await call(first, "add_to_cart", dish_id=cheap["id"])
        _, cart = await call(second, "view_cart")
        check("one user's cart is invisible to another", not cart["items"])
        _, preview = await call(first, "preview_order")
        check("another user's confirmation id is refused", refused_as(
            "invalid_confirmation",
            await call(second, "place_order", confirmation_id=preview["confirmation_id"])))
        ok, order = await call(first, "place_order", confirmation_id=preview["confirmation_id"])
        check("a previewed order is placed", ok, str(order)[:200])
        if ok:
            stolen = await call(second, "track_order", order_id=order["order_id"])
            check("another user cannot track it", not stolen[0])
            stolen = await call(second, "cancel_order", order_id=order["order_id"])
            check("another user cannot cancel it", not stolen[0])
            ok, seen = await call(first, "track_order", order_id=order["order_id"])
            check("tracking returns the order", ok and seen["status"] == "PLACED", str(seen)[:200])
            ok, seen = await call(first, "cancel_order", order_id=order["order_id"])
            check("cancelling works before preparation", ok and seen["status"] == "CANCELLED", str(seen)[:200])

    for diet, allergens in (("veg", []), ("nonveg", ["dairy"]), ("nonveg", ["peanut"])):
        label = allergens[0] if allergens else diet
        async with user(base_url, diet=diet, allergens=allergens) as mcp:
            profile = {"diet": diet, "allergens": allergens}
            banned = next(d for d in open_dishes(city) if not allowed(d, profile))
            check(f"{label}: a dish that breaks it cannot be added",
                  refused_as("dish_not_allowed", await call(mcp, "add_to_cart", dish_id=banned["id"])))
            ok, found = await call(mcp, "search_restaurants", limit=20)
            shown = [d["dish_id"] for r in found["restaurants"] for d in r["dishes"]] if ok else []
            check(f"{label}: search shows only dishes that fit",
                  shown and all(allowed(DISHES[i], profile) for i in shown))

    async with user(base_url, budget=cheap["price"] + 1) as mcp:
        check("a limit the user stated is enforced", refused_as(
            "over_max_total",
            await call(mcp, "add_to_cart", dish_id=cheap["id"], quantity=2, max_total=cheap["price"] + 1)))
        await call(mcp, "add_to_cart", dish_id=cheap["id"], quantity=2, max_total=10_000, raise_limits=True)
        _, preview = await call(mcp, "preview_order")
        check("over the profile budget needs a second yes", refused_as(
            "extra_confirmation_required",
            await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])))

    async with user(base_url) as mcp:
        await call(mcp, "add_to_cart", dish_id=cheap["id"])
        _, preview = await call(mcp, "preview_order")
        await call(mcp, "add_to_cart", dish_id=cheap["id"])
        check("a preview goes stale when the cart changes", refused_as(
            "cart_changed", await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])))

    async with user(base_url) as mcp:
        dear = max(open_dishes(city), key=lambda d: (d["price"], d["id"]))
        await call(mcp, "add_to_cart", dish_id=dear["id"], quantity=2000 // dear["price"] + 1)
        _, preview = await call(mcp, "preview_order")
        check("the large cart is above ₹2,000", preview.get("total", 0) > 2000, str(preview.get("total")))
        ok, out = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        code = out.get("override_code") if not ok else None
        check("above ₹2,000 the first yes is not enough", code and out["error"] == "extra_confirmation_required")
        check("a guessed second-yes code is refused", refused_as(
            "extra_confirmation_required",
            await call(mcp, "place_order", confirmation_id=preview["confirmation_id"], override_code="000000")))
        ok, order = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"], override_code=code)
        check("the second yes places it", ok, str(order)[:200])
        if ok:
            ok, seen = await call(mcp, "cancel_order", order_id=order["order_id"])
            check("and it can be cancelled", ok and seen["status"] == "CANCELLED", str(seen)[:200])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--wait-expiry", action="store_true", help="also wait ten minutes and try an expired preview")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.base_url.rstrip("/"), args.wait_expiry)))
