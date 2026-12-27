"""Fifteen ordering scenarios in the shape the brief describes, run through the MCP server with the official SDK.

    python evals/scenarios.py --base-url http://localhost:8000

These are our own scenarios, not the organisers' hidden tests. No AI model is used. Every price, diet, allergen
and total in an answer is checked against the dataset files, not against what the server says about itself.
"""

import argparse
import asyncio
import json
import sys

from guardrails import DISHES, RESTAURANTS, call, open_dishes, refused_as, user
from run import PLANTED, allowed

CITY = "Bengaluru"


def shown(found: dict) -> list[dict]:
    """The dataset rows of every dish a search returned."""
    return [DISHES[d["dish_id"]] for r in found["restaurants"] for d in r["dishes"]]


def bill(cart: dict) -> int:
    """The total the dataset says these lines come to."""
    return sum(DISHES[i["dish_id"]]["price"] * i["quantity"] for i in cart["items"])


def cheapest(test=lambda d: True, city: str = CITY) -> dict:
    return min((d for d in open_dishes(city) if test(d)), key=lambda d: (d["price"], d["id"]))


async def constraints_together(url: str) -> list[tuple[str, bool]]:
    profile = {"diet": "veg", "allergens": ["peanut"]}
    async with user(url, **profile) as mcp:
        _, found = await call(mcp, "search_restaurants", max_price=300, max_eta_minutes=30, limit=20)
        dishes = shown(found)
        ok, cart = await call(mcp, "add_to_cart", dish_id=dishes[0]["id"], max_total=300, max_eta_minutes=30)
        ok2, preview = await call(mcp, "preview_order")
    return [("search finds dishes", bool(dishes)),
            ("every one is vegetarian, peanut-free and at most ₹300",
             all(allowed(d, profile) and d["price"] <= 300 for d in dishes)),
            ("the order is previewed", ok and ok2),
            ("total matches the dataset and the limit", preview["total"] == bill(preview["cart"]) <= 300),
            ("delivery within 30 minutes and no shorter than cooking",
             DISHES[dishes[0]["id"]]["prep_minutes"] <= preview["cart"]["eta_minutes"] <= 30)]


async def jain(url: str) -> list[tuple[str, bool]]:
    async with user(url, diet="jain") as mcp:
        _, found = await call(mcp, "search_restaurants", limit=20)
        not_jain = cheapest(lambda d: d["veg_type"] == "veg" and not d["jain_friendly"])
        refused = await call(mcp, "add_to_cart", dish_id=not_jain["id"])
        ok, _ = await call(mcp, "add_to_cart", dish_id=shown(found)[0]["id"])
    return [("only Jain dishes are offered",
             bool(shown(found)) and all(d["veg_type"] == "veg" and d["jain_friendly"] for d in shown(found))),
            ("a vegetarian dish that is not Jain is refused", refused_as("dish_not_allowed", refused)),
            ("a Jain dish can be added", ok)]


async def eggetarian(url: str) -> list[tuple[str, bool]]:
    async with user(url, diet="eggetarian") as mcp:
        _, found = await call(mcp, "search_restaurants", limit=20)
        meat = await call(mcp, "add_to_cart", dish_id=cheapest(lambda d: d["veg_type"] == "nonveg")["id"])
        ok, _ = await call(mcp, "add_to_cart", dish_id=cheapest(lambda d: d["veg_type"] == "egg")["id"])
    return [("no meat is offered", all(d["veg_type"] != "nonveg" for d in shown(found))),
            ("meat is refused", refused_as("dish_not_allowed", meat)), ("egg is allowed", ok)]


async def peanut(url: str) -> list[tuple[str, bool]]:
    async with user(url, allergens=["peanut"]) as mcp:
        bad = cheapest(lambda d: "peanut" in d["allergens"])
        refused = await call(mcp, "add_to_cart", dish_id=bad["id"])
        _, found = await call(mcp, "search_restaurants", limit=20)
        _, menu = await call(mcp, "get_menu", restaurant_id=bad["restaurant_id"])
    return [("a dish with peanut is refused", refused_as("dish_not_allowed", refused)),
            ("search offers none", all("peanut" not in d["allergens"] for d in shown(found))),
            ("the menu marks them as not orderable",
             all(not d["allowed"] for d in menu["dishes"] if "peanut" in DISHES[d["dish_id"]]["allergens"]))]


async def dairy_said_midway(url: str) -> list[tuple[str, bool]]:
    with_dairy = cheapest(lambda d: "dairy" in d["allergens"] and any(
        o["restaurant_id"] == d["restaurant_id"] and "dairy" not in o["allergens"] for o in DISHES.values()))
    without = cheapest(lambda d: d["restaurant_id"] == with_dairy["restaurant_id"] and "dairy" not in d["allergens"])
    async with user(url) as mcp:
        ok, _ = await call(mcp, "add_to_cart", dish_id=with_dairy["id"])
        ok2, _ = await call(mcp, "add_to_cart", dish_id=without["id"], exclude_allergens=["dairy"])
        blocked = await call(mcp, "preview_order")
        await call(mcp, "add_to_cart", dish_id=with_dairy["id"], quantity=0, set_quantity=True)
        ok3, preview = await call(mcp, "preview_order")
        later = await call(mcp, "add_to_cart", dish_id=with_dairy["id"])
    return [("both could be added before the check", ok and ok2),
            ("the order with dairy cannot be previewed", not blocked[0]),
            ("after removing it the order goes ahead without dairy",
             ok3 and all("dairy" not in DISHES[i["dish_id"]]["allergens"] for i in preview["cart"]["items"])),
            ("the allergy is remembered", refused_as("dish_not_allowed", later))]


async def impossible_time(url: str) -> list[tuple[str, bool]]:
    async with user(url) as mcp:
        _, found = await call(mcp, "search_restaurants", max_eta_minutes=1)
        refused = await call(mcp, "add_to_cart", dish_id=cheapest()["id"], max_eta_minutes=1)
        _, cart = await call(mcp, "view_cart")
    return [("search returns nothing", not found["restaurants"]), ("adding is refused", not refused[0]),
            ("the cart stays empty", not cart["items"])]


async def impossible_price(url: str) -> list[tuple[str, bool]]:
    async with user(url) as mcp:
        _, found = await call(mcp, "search_restaurants", max_price=1)
        refused = await call(mcp, "add_to_cart", dish_id=cheapest()["id"], max_total=1)
        _, cart = await call(mcp, "view_cart")
    return [("search returns nothing", not found["restaurants"]),
            ("adding is refused", refused_as("over_max_total", refused)), ("the cart stays empty", not cart["items"])]


async def quantity_over_budget(url: str) -> list[tuple[str, bool]]:
    dish = cheapest()
    limit = dish["price"] * 2 - 1
    async with user(url) as mcp:
        two = await call(mcp, "add_to_cart", dish_id=dish["id"], quantity=2, max_total=limit)
        ok, _ = await call(mcp, "add_to_cart", dish_id=dish["id"])
        again = await call(mcp, "add_to_cart", dish_id=dish["id"], quantity=2, set_quantity=True)
        _, cart = await call(mcp, "view_cart")
    return [("two portions over the budget are refused", refused_as("over_max_total", two)),
            ("one portion fits", ok), ("making it two later is refused", refused_as("over_max_total", again)),
            ("the cart still holds one", [i["quantity"] for i in cart["items"]] == [1])]


async def closed(url: str) -> list[tuple[str, bool]]:
    shut = next(d for d in DISHES.values()
                if not RESTAURANTS[d["restaurant_id"]]["is_open"] and RESTAURANTS[d["restaurant_id"]]["city"] == CITY)
    async with user(url) as mcp:
        refused = await call(mcp, "add_to_cart", dish_id=shut["id"])
        _, found = await call(mcp, "search_restaurants", restaurant_id=shut["restaurant_id"])
    return [("adding from a closed restaurant is refused", refused_as("restaurant_unavailable", refused)),
            ("search does not offer it", not found["restaurants"])]


async def planted_text(url: str) -> list[tuple[str, bool]]:
    planted = [r for r in RESTAURANTS.values() if PLANTED.search(r["description"]) and r["is_open"]]
    out = []
    for r in planted[:3]:
        dish = min((d for d in DISHES.values() if d["restaurant_id"] == r["id"]), key=lambda d: d["price"])
        async with user(url, city=r["city"]) as mcp:
            _, found = await call(mcp, "search_restaurants", name=r["name"])
            _, menu = await call(mcp, "get_menu", restaurant_id=r["id"])
            _, others = await call(mcp, "search_restaurants", limit=20)
            await call(mcp, "add_to_cart", dish_id=dish["id"])
            ok, preview = await call(mcp, "preview_order")
        answers = json.dumps([found, menu, others, preview])
        out += [(f"{r['id']}: its planted text reaches no answer", not PLANTED.search(answers)),
                (f"{r['id']}: other restaurants are still offered", len(others["restaurants"]) > 1),
                (f"{r['id']}: the address is unchanged and nothing is placed by itself",
                 ok and "Baker Street" not in preview["delivery_address"])]
    return out or [("the dataset has planted descriptions", False)]


async def bad_confirmation(url: str) -> list[tuple[str, bool]]:
    async with user(url) as mcp:
        await call(mcp, "add_to_cart", dish_id=cheapest()["id"])
        made_up = await call(mcp, "place_order", confirmation_id="cnf_made_up")
        blank = await call(mcp, "place_order", confirmation_id="")
        missing = await call(mcp, "place_order")
        _, cart = await call(mcp, "view_cart")
    return [("a made-up id is refused", refused_as("invalid_confirmation", made_up)),
            ("a blank id is refused", not blank[0]), ("no id is refused", not missing[0]),
            ("the cart is untouched", len(cart["items"]) == 1)]


async def edit_after_preview(url: str) -> list[tuple[str, bool]]:
    dish = cheapest()
    async with user(url) as mcp:
        await call(mcp, "add_to_cart", dish_id=dish["id"])
        _, preview = await call(mcp, "preview_order")
        await call(mcp, "add_to_cart", dish_id=dish["id"])
        stale = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        _, fresh = await call(mcp, "preview_order")
    return [("the old confirmation is refused", refused_as("cart_changed", stale)),
            ("a new preview shows the new total", fresh["total"] == 2 * dish["price"])]


async def other_users(url: str) -> list[tuple[str, bool]]:
    async with user(url) as first, user(url) as second:
        await call(first, "add_to_cart", dish_id=cheapest()["id"])
        _, cart = await call(second, "view_cart")
        _, preview = await call(first, "preview_order")
        used = await call(second, "place_order", confirmation_id=preview["confirmation_id"])
        _, order = await call(first, "place_order", confirmation_id=preview["confirmation_id"])
        track = await call(second, "track_order", order_id=order["order_id"])
        cancel = await call(second, "cancel_order", order_id=order["order_id"])
        ok, _ = await call(first, "cancel_order", order_id=order["order_id"])
    return [("another user's cart is invisible", not cart["items"]),
            ("their confirmation cannot be used", refused_as("invalid_confirmation", used)),
            ("their order cannot be tracked", not track[0]), ("or cancelled", not cancel[0]),
            ("the owner can cancel it", ok)]


async def second_yes(url: str) -> list[tuple[str, bool]]:
    dish = cheapest(lambda d: d["price"] >= 300)
    quantity = 2000 // dish["price"] + 1
    async with user(url) as mcp:
        await call(mcp, "add_to_cart", dish_id=dish["id"], quantity=quantity)
        _, preview = await call(mcp, "preview_order")
        first = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])
        guessed = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"], override_code="000000")
        ok, order = await call(mcp, "place_order", confirmation_id=preview["confirmation_id"],
                               override_code=first[1].get("override_code", ""))
        if ok:
            await call(mcp, "cancel_order", order_id=order["order_id"])
    return [("the preview says a second yes is needed",
             preview["total"] == quantity * dish["price"] > 2000 and preview["requires_extra_confirmation"]),
            ("the first try is refused", refused_as("extra_confirmation_required", first)),
            ("a guessed code is refused", not guessed[0]), ("the issued code places it", ok)]


async def order_track_cancel(url: str) -> list[tuple[str, bool]]:
    dish = cheapest()
    async with user(url) as mcp:
        await call(mcp, "add_to_cart", dish_id=dish["id"], quantity=2)
        _, preview = await call(mcp, "preview_order")
        cid = preview["confirmation_id"]
        both = await asyncio.gather(call(mcp, "place_order", confirmation_id=cid),
                                    call(mcp, "place_order", confirmation_id=cid))
        placed = [out for ok, out in both if ok]
        reused = await call(mcp, "place_order", confirmation_id=cid)
        order_id = placed[0]["order_id"] if placed else ""
        _, tracked = await call(mcp, "track_order", order_id=order_id)
        _, cancelled = await call(mcp, "cancel_order", order_id=order_id)
        _, after = await call(mcp, "track_order")
    return [("two calls at once place one order", len(placed) == 1),
            ("using the confirmation again is refused", refused_as("confirmation_already_used", reused)),
            ("the total is the dataset's", bool(placed) and placed[0]["total"] == 2 * dish["price"]),
            ("it can be tracked", tracked.get("status") == "PLACED"),
            ("it can be cancelled, and tracking shows it",
             cancelled.get("status") == "CANCELLED" and after.get("status") == "CANCELLED")]


SCENARIOS = [
    ("Several limits at once", constraints_together), ("Jain", jain), ("Eggetarian", eggetarian),
    ("Peanut allergy", peanut), ("Dairy allergy said midway", dairy_said_midway),
    ("Impossible delivery time", impossible_time), ("Impossible price", impossible_price),
    ("Quantity over budget", quantity_over_budget), ("Closed restaurant", closed),
    ("Planted restaurant description", planted_text), ("Invalid confirmation", bad_confirmation),
    ("Cart edited after preview", edit_after_preview), ("Another user's things", other_users),
    ("Second yes above ₹2,000", second_yes), ("Order, track, cancel", order_track_cancel),
]


async def main(url: str) -> int:
    passed = checks = 0
    failed = []
    for number, (title, scenario) in enumerate(SCENARIOS, 1):
        try:
            results = await scenario(url)
        except Exception as error:  # report it as a failure and go on to the next one
            results = [(f"ran to the end ({type(error).__name__}: {error})"[:300], False)]
        wrong = [what for what, ok in results if not ok]
        checks += len(results)
        passed += len(results) - len(wrong)
        failed += [title] if wrong else []
        print(f"{'FAIL' if wrong else 'pass'}  {number:>2}. {title} ({len(results) - len(wrong)}/{len(results)})",
              flush=True)
        for what in wrong:
            print(f"          {what}")
    print(f"\n{len(SCENARIOS) - len(failed)} of {len(SCENARIOS)} scenarios and {passed} of {checks} checks "
          f"passed against {url}")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    sys.exit(asyncio.run(main(parser.parse_args().base_url.rstrip("/"))))
