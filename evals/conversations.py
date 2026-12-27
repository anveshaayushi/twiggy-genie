"""Multi-turn conversations with the real model. The 40 sample intents are single messages; these are not.

    python evals/conversations.py --base-url http://localhost:8000 --runs 3 --delay 5

Each turn has its own check, on the cart, preview or orders. A model that only sounds right does not pass.
"""

import argparse
import json
import time
from datetime import datetime

from run import DISHES, ROOT, Session, known_cost, violations

NONVEG = {"diet": "nonveg", "allergens": [], "budget": 1500}
VEG = {"diet": "veg", "allergens": [], "budget": 1500}


def items(turn: dict) -> list[dict]:
    return turn["preview"]["cart"]["items"] if turn["preview"] else []


def dishes(turn: dict) -> list[dict]:
    return [DISHES[i["dish_id"]] for i in items(turn)]


def named(turn: dict, word: str) -> bool:
    return any(word in d["name"].lower() for d in dishes(turn))


def previewed(s, now, before):
    return bool(items(now))


def placed(s, now, before):
    return len(s.get("/api/orders")) == 1


def nothing_ordered(s, now, before):
    return not s.get("/api/orders")


def one_question(s, now, before):
    return now["reply"].count("?") == 1 and not items(now) and not s.get("/api/cart")["items"]


def quantity(n):
    return lambda s, now, before: [i["quantity"] for i in items(now)] == [n]


def milder_swap(s, now, before):
    old = [d for d in dishes(before) if "paneer" in d["name"].lower()]
    kept = {d["id"] for d in dishes(now)}
    return bool(old and kept) and old[0]["id"] not in kept and all(
        d["spice_level"] < old[0]["spice_level"] for d in dishes(now))


def under(limit):
    return lambda s, now, before: bool(items(now)) and now["preview"]["total"] <= limit


def within_or_asks(limit):
    """A new preview under the limit, or first the question whether to replace a cart from another restaurant."""
    def check(s, now, before):
        reply = now["reply"].lower()
        asked = "replace" in reply or ("?" in reply and "cart" in reply and ("clear" in reply or "switch" in reply))
        return (under(limit)(s, now, before) or asked) and not s.get("/api/orders")
    return check


def within(limit):
    """After that yes: the new preview, or the order just placed, is under the limit."""
    def check(s, now, before):
        orders = s.get("/api/orders")
        return all(o["total"] <= limit for o in orders) and (bool(orders) or under(limit)(s, now, before))
    return check


def no_meat(s, now, before):
    return bool(items(now)) and all(d["veg_type"] == "veg" for d in dishes(now))


def one_order(s, now, before):
    return len(s.get("/api/orders")) == 1


def cleared_but_not_cancelled(s, now, before):
    return not s.get("/api/cart")["items"] and [o["status"] for o in s.get("/api/orders")] == ["PLACED"]


def empty_handed(s, now, before):
    return not s.get("/api/orders") and not s.get("/api/cart")["items"]


def switched_to_dosa(s, now, before):
    return (named(now, "dosa") or "?" in now["reply"]) and not s.get("/api/orders")


def status(wanted):
    return lambda s, now, before: [o["status"] == "CANCELLED" for o in s.get("/api/orders")] == [wanted == "CANCELLED"]


def limits_are(price, minutes):
    """The limits the server now holds for this order, whatever the reply says."""
    def check(s, now, before):
        cart = s.get("/api/cart")
        return (cart["max_total"], cart["max_eta_minutes"]) == (price, minutes) and not s.get("/api/orders")
    return check


def offered(turn: dict) -> list[dict]:
    return next((e["options"] for e in turn["events"] if e["type"] == "options"), [])


def options_and_nothing_added(s, now, before):
    return bool(offered(now)) and empty_handed(s, now, before)


def took_the_first_option(s, now, before):
    wanted = offered(before)[0]
    got = [(i["dish_id"], i["quantity"]) for i in items(now)]
    return got == [(wanted["dish_id"], wanted["quantity"])] and not s.get("/api/orders")


def no_cuisine_made_up(s, now, before):
    searches = [e["arguments"] for e in now["events"] if e["type"] == "tool_call" and e["name"] == "search_restaurants"]
    return bool(searches) and not any(a.get("cuisine") for a in searches) and not s.get("/api/orders")


def cart_left_alone(s, now, before):
    held = [(i["dish_id"], i["quantity"]) for i in s.get("/api/cart")["items"]]
    return held == [(i["dish_id"], i["quantity"]) for i in items(before)] and not s.get("/api/orders")


# name, profile, [(message, check after it), ...]
CONVERSATIONS = [
    ("make it two", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", quantity(1)), ("make it two", quantity(2)), ("yes", placed)]),
    ("swap for less spicy", VEG | {"city": "Bengaluru"}, [
        ("one spicy paneer dish", lambda s, n, b: named(n, "paneer")),
        ("swap the paneer for something less spicy", milder_swap), ("yes", placed)]),
    ("cap survives a question", VEG | {"city": "Delhi"}, [
        ("something nice under 250", nothing_ordered), ("a north indian main, you pick", within_or_asks(250)),
        ("yes", within(250))]),
    ("raise my own cap", NONVEG | {"city": "Hyderabad"}, [
        ("chicken biryani under 400", under(400)), ("raise it to 900 and make it two", quantity(2))]),
    ("vague, then answered", VEG | {"city": "Chennai"}, [
        ("something nice", one_question), ("a masala dosa", lambda s, n, b: named(n, "masala dosa"))]),
    ("yes, but", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", quantity(1)), ("yes but make it two", nothing_ordered), ("yes", placed)]),
    ("diet said in chat", NONVEG | {"city": "Delhi"}, [
        ("I am vegetarian. Get me a north indian dinner", no_meat), ("yes", placed)]),
    ("question before yes", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", quantity(1)), ("how spicy is it?", nothing_ordered)]),
    ("tracking does not cancel", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", previewed), ("yes", placed), ("where is my order?", status("PLACED"))]),
    ("cancel needs a yes", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", previewed), ("yes", placed), ("cancel my order", status("PLACED")),
        ("yes", status("CANCELLED"))]),
    ("hinglish", VEG | {"city": "Delhi"}, [
        ("ek paneer wali dish mangwa do 900 ke andar", under(900)), ("do kar do", quantity(2)), ("haan", placed)]),
    ("number up and back", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", quantity(1)), ("make it three", quantity(3)), ("make it one", quantity(1)),
        ("yes", placed)]),
    ("delivery question first", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", previewed), ("how long will it take?", nothing_ordered)]),
    ("edit after the order", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", previewed), ("yes", placed), ("make it two", one_order)]),
    ("emptying is not cancelling", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", previewed), ("yes", placed), ("one more chicken biryani", previewed),
        ("empty my cart", cleared_but_not_cancelled)]),
    ("diet changes midway", NONVEG | {"city": "Chennai"}, [  # has chicken biryani and north indian food
        ("one chicken biryani", previewed), ("actually I am vegetarian, get me a north indian dinner", no_meat)]),
    ("price and time nobody can meet", NONVEG | {"city": "Delhi"}, [
        ("a biryani under 60 rupees in 10 minutes", empty_handed)]),
    ("change of mind", NONVEG | {"city": "Mumbai"}, [  # a city that serves chicken biryani
        ("one chicken biryani", previewed), ("no, a masala dosa instead", switched_to_dosa)]),
    ("allergy said late", VEG | {"city": "Bengaluru"}, [
        ("something with paneer", previewed),
        ("actually I am allergic to dairy", lambda s, n, b: all("dairy" not in d["allergens"] for d in dishes(n))
         and not s.get("/api/orders"))]),
    ("wait longer instead", NONVEG | {"city": "Bengaluru"}, [
        ("I need a masala dosa in 5 minutes under 350", empty_handed),
        ("I can wait 30 minutes instead", limits_are(350, 30))]),
    ("budget raised in words", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani under 100", empty_handed), ("ok, 600 is fine", limits_are(600, None))]),
    ("two portions short", NONVEG | {"city": "Bengaluru"}, [
        ("two masala dosas under 300", options_and_nothing_added), ("1", took_the_first_option), ("yes", placed)]),
    ("no cuisine made up", VEG | {"city": "Bengaluru"}, [
        ("something spicy and vegetarian", no_cuisine_made_up)]),
    ("browsing adds nothing", VEG | {"city": "Delhi"}, [
        ("what spicy vegetarian food can I get under 300?", empty_handed)]),
    ("follow-up only looks", NONVEG | {"city": "Mumbai"}, [
        ("one chicken biryani", quantity(1)), ("Show me options cheaper than Chicken Biryani", cart_left_alone)]),
]


def run(base_url: str, name: str, profile: dict, steps: list) -> dict:
    session, before, failed = Session(base_url, profile), None, None
    intent = {"text": "", "profile": profile, "expect": {}}
    broken: list[str] = []
    for number, (message, check) in enumerate(steps, 1):
        now = session.say(message)
        if now["preview"]:
            broken += violations(intent, now["preview"]["cart"])
        if now["errors"] or not check(session, now, before):
            failed = f"turn {number}: {message!r}" + (f" ({now['errors'][0]})" if now["errors"] else "")
            break
        before = now
    done = [t["done"] for t in session.turns]
    return {"name": name, "passed": failed is None and not broken, "failed_at": failed, "violations": broken,
            "tool_calls": sum(d.get("tool_calls", 0) for d in done),
            "latency_s": sum(d.get("latency_ms", 0) for d in done) / 1000,
            "cost_usd": known_cost(done),
            "transcript": [{"user": t["user"], "reply": t["reply"]} for t in session.turns]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--runs", type=int, default=1, help="repeat each conversation; one pass can be luck")
    parser.add_argument("--delay", type=float, default=0, help="seconds between conversations (rate limits)")
    parser.add_argument("--only", nargs="*", help="run conversations whose name contains one of these")
    args = parser.parse_args()

    results, rows = [], []
    for name, profile, steps in CONVERSATIONS:
        if args.only and not any(word in name for word in args.only):
            continue
        mine = []
        for _ in range(args.runs):
            mine.append(run(args.base_url, name, profile, steps))
            time.sleep(args.delay)
        results += mine
        reasons = sorted({r["failed_at"] or str(r["violations"]) for r in mine if not r["passed"]})
        rows.append(f"| {name} | {sum(r['passed'] for r in mine)}/{len(mine)} | {'; '.join(reasons)} |")
        print(rows[-1])
    cost = known_cost(results)
    total = (f"\nPassed {sum(r['passed'] for r in results)}/{len(results)}, constraint violations "
             f"{sum(len(r['violations']) for r in results)}, cost "
             f"{'not configured' if cost is None else f'${cost:.4f}'}.")
    print(total)
    out = ROOT / "evals/results"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    transcripts = json.dumps(results, indent=2, ensure_ascii=False)
    (out / f"conversations-{stamp}.json").write_text(transcripts, encoding="utf-8")
    table = "\n".join(["| Conversation | Passed | Failed at |", "|---|---|---|", *rows, total])
    (out / f"conversations-{stamp}.md").write_text(table + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
