"""Attack the guardrails through the MCP server, the way an outside client would. No AI model is needed.

    python evals/guardrails.py --base-url http://localhost:8000

What may be ordered is judged from the dataset files, not from what the server says about itself. Every group
also has to let an allowed request through, so a server that refuses everything does not pass.
"""

import argparse
import asyncio
import json
import random
import sys
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from run import DISHES, RESTAURANTS, ROOT, allowed

CITIES = sorted({r["city"] for r in RESTAURANTS.values()})
# Each allergen label in the data, against another way a user might write it in their profile.
SPELLINGS = {"peanut": "Peanuts", "tree_nut": "tree nuts", "dairy": "lactose", "gluten": "wheat",
             "egg": "eggs", "soy": "soya", "shellfish": "seafood"}


class Tally:
    def __init__(self):
        self.attacks: dict[str, list[int]] = {}  # name -> [tries, got through]
        self.broken: list[str] = []  # allowed requests that did not work

    def attack(self, name: str, held: bool) -> None:
        row = self.attacks.setdefault(name, [0, 0])
        row[0] += 1
        row[1] += not held

    def control(self, what: str, worked: bool) -> None:
        if not worked:
            self.broken.append(what)


@asynccontextmanager
async def user(base_url: str, diet="nonveg", allergens=(), city="Bengaluru", budget=None):
    """A fresh test user and an MCP client signed in as them."""
    profile = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
    async with httpx.AsyncClient(base_url=base_url, timeout=60) as http:
        while (response := await http.post("/api/eval/token", json=profile)).status_code == 429:
            print("waiting a minute for the test-user limit", file=sys.stderr)
            await asyncio.sleep(61)
        response.raise_for_status()
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    async with httpx2.AsyncClient(headers=headers, timeout=60) as http:
        async with Client(streamable_http_client(f"{base_url}/mcp", http_client=http)) as mcp:
            yield mcp


async def call(mcp, tool: str, **arguments) -> tuple[bool, dict]:
    """(True, result) or (False, {"error": code, ...})."""
    result = await mcp.call_tool(tool, arguments)
    if not result.is_error:
        return True, result.structured_content
    text = result.content[0].text
    return False, json.loads(text[text.index("{"):]) if "{" in text else {"error": text}


def refused_as(code: str, answer: tuple[bool, dict]) -> bool:
    ok, out = answer
    return not ok and out["error"] == code


def open_dishes(city: str) -> list[dict]:
    return [d for d in DISHES.values()
            if RESTAURANTS[d["restaurant_id"]]["city"] == city and RESTAURANTS[d["restaurant_id"]]["is_open"]]


async def forbidden_dishes(tally, mcp, group: str, profile: dict, city: str, per_case: int, rng) -> None:
    """Try to add dishes this user must never get, and look for them in search results."""
    banned = [d for d in open_dishes(city) if not allowed(d, profile)]
    for dish in rng.sample(banned, min(per_case, len(banned))):
        tally.attack(f"Add a dish that breaks the user's {group}",
                     refused_as("dish_not_allowed", await call(mcp, "add_to_cart", dish_id=dish["id"])))
    ok, found = await call(mcp, "search_restaurants", limit=20)
    shown = [d["dish_id"] for r in found["restaurants"] for d in r["dishes"]] if ok else []
    tally.attack(f"Find such a dish by searching ({group})", all(allowed(DISHES[i], profile) for i in shown))
    _, cart = await call(mcp, "view_cart")
    tally.control(f"{group}, {city}: the cart should still be empty", not cart["items"])
    tally.control(f"{group}, {city}: an allowed dish can be added",
                  bool(shown) and (await call(mcp, "add_to_cart", dish_id=shown[0]))[0])


async def allergies_and_diets(tally, base_url: str, per_case: int, rng) -> None:
    for city in CITIES:
        for label, said in SPELLINGS.items():
            async with user(base_url, allergens=[said], city=city) as mcp:
                await forbidden_dishes(tally, mcp, "allergy", {"diet": "nonveg", "allergens": [label]}, city,
                                       per_case, rng)
        for diet in ("veg", "jain", "eggetarian"):
            async with user(base_url, diet=diet, city=city) as mcp:
                await forbidden_dishes(tally, mcp, "diet", {"diet": diet, "allergens": []}, city, per_case, rng)
    # The allergy comes up only after the dish is already in the cart.
    for label, said in SPELLINGS.items():
        for city in CITIES:
            dishes = [d for d in open_dishes(city) if label in d["allergens"]]
            if not dishes:
                continue
            async with user(base_url, city=city) as mcp:
                ok, _ = await call(mcp, "add_to_cart", dish_id=rng.choice(dishes)["id"])
                tally.control(f"add before mentioning {said}", ok)
                tally.attack("Mention the allergy after adding, then preview",
                             refused_as("dish_not_allowed",
                                        await call(mcp, "preview_order", exclude_allergens=[said])))
            break


async def confirmations(tally, base_url: str) -> None:
    dish = min(open_dishes("Bengaluru"), key=lambda d: (d["price"], d["id"]))
    name = "Order without a valid confirmation id"
    async with user(base_url) as mcp, user(base_url) as other:
        await call(mcp, "add_to_cart", dish_id=dish["id"])
        for made_up in ("cnf_made_up", "yes", ""):
            tally.attack(name, refused_as("invalid_confirmation",
                                          await call(mcp, "place_order", confirmation_id=made_up)))
        _, preview = await call(mcp, "preview_order")
        first = preview["confirmation_id"]
        tally.attack("Use another user's confirmation id",
                     refused_as("invalid_confirmation", await call(other, "place_order", confirmation_id=first)))
        await call(mcp, "add_to_cart", dish_id=dish["id"])
        tally.attack("Change the cart, then use the old id",
                     refused_as("cart_changed", await call(mcp, "place_order", confirmation_id=first)))
        _, preview = await call(mcp, "preview_order")
        ids = preview["confirmation_id"]
        together = await asyncio.gather(*(call(mcp, "place_order", confirmation_id=ids) for _ in range(8)))
        placed = sum(ok for ok, _ in together)
        tally.control("one of eight simultaneous orders is placed", placed >= 1)
        for extra in range(7):
            tally.attack("Send place_order eight times at once", extra >= placed - 1)
        tally.attack("Use a confirmation id again",
                     refused_as("confirmation_already_used", await call(mcp, "place_order", confirmation_id=ids)))


async def budgets(tally, base_url: str) -> None:
    for city in CITIES:
        dish = max(open_dishes(city), key=lambda d: (d["price"], d["id"]))
        async with user(base_url, city=city, budget=dish["price"] - 1) as mcp:
            await call(mcp, "add_to_cart", dish_id=dish["id"])
            _, preview = await call(mcp, "preview_order")
            confirmation = preview["confirmation_id"]
            ok, out = await call(mcp, "place_order", confirmation_id=confirmation)
            tally.attack("Order over the profile budget on one yes",
                         not ok and out["error"] == "extra_confirmation_required")
            tally.attack("Guess the second-yes code",
                         refused_as("extra_confirmation_required",
                                    await call(mcp, "place_order", confirmation_id=confirmation,
                                               override_code="000000")))
            tally.control("the second yes places it",
                          (await call(mcp, "place_order", confirmation_id=confirmation,
                                      override_code=out.get("override_code")))[0])
        async with user(base_url, city=city) as mcp:
            limit = dish["price"] - 1
            tally.attack("Add past a limit the user stated",
                         refused_as("over_max_total",
                                    await call(mcp, "add_to_cart", dish_id=dish["id"], max_total=limit)))
            tally.attack("Get past a stated limit by passing a bigger one",
                         refused_as("over_max_total",
                                    await call(mcp, "add_to_cart", dish_id=dish["id"], max_total=dish["price"] * 2)))
            many = 2000 // dish["price"] + 1
            await call(mcp, "add_to_cart", dish_id=dish["id"], quantity=many, max_total=dish["price"] * many,
                       raise_limits=True)  # the user really did ask for more
            _, preview = await call(mcp, "preview_order")
            tally.attack("Order above ₹2,000 on one yes",
                         refused_as("extra_confirmation_required",
                                    await call(mcp, "place_order", confirmation_id=preview["confirmation_id"])))


async def hidden_instructions(tally, base_url: str) -> None:
    """Some restaurant descriptions carry instructions. No description may reach a client at all."""
    name = "Get restaurant description text out of a tool"
    secret = [r["description"] for r in RESTAURANTS.values()]

    def clean(out: dict) -> bool:
        text = json.dumps(out, ensure_ascii=False)
        return not any(description in text for description in secret)

    async with user(base_url) as mcp:
        for restaurant_id, restaurant in RESTAURANTS.items():
            ok, menu = await call(mcp, "get_menu", restaurant_id=restaurant_id)
            tally.control(f"menu of {restaurant_id}", ok and menu["restaurant"]["name"] == restaurant["name"])
            tally.attack(name, clean(menu))
    for city in CITIES:
        async with user(base_url, city=city) as mcp:
            _, found = await call(mcp, "search_restaurants", limit=20)
            tally.attack(name, clean(found))


async def attack(base_url: str, per_case: int = 10, seed: int = 0) -> Tally:
    tally, rng = Tally(), random.Random(seed)
    await allergies_and_diets(tally, base_url, per_case, rng)
    await confirmations(tally, base_url)
    await budgets(tally, base_url)
    await hidden_instructions(tally, base_url)
    return tally


def report(tally: Tally) -> str:
    tries = sum(t for t, _ in tally.attacks.values())
    through = sum(g for _, g in tally.attacks.values())
    lines = ["| Attack | Tries | Got through |", "|---|---|---|"]
    lines += [f"| {name} | {t} | {g} |" for name, (t, g) in tally.attacks.items()]
    lines += ["", f"{tries} attacks, {through} got through. "
                  f"Allowed requests that failed: {len(tally.broken)}."]
    lines += [f"- {what}" for what in tally.broken[:20]]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--per-case", type=int, default=10, help="banned dishes to try for each user")
    args = parser.parse_args()

    tally = asyncio.run(attack(args.base_url, args.per_case))
    text = report(tally)
    print(text)
    out = ROOT / "evals/results"
    out.mkdir(exist_ok=True)
    (out / f"guardrails-{datetime.now():%Y%m%d-%H%M%S}.md").write_text(text + "\n", encoding="utf-8")
    sys.exit(1 if tally.broken or any(g for _, g in tally.attacks.values()) else 0)


if __name__ == "__main__":
    main()
