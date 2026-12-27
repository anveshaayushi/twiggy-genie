"""When the user only asks for ideas under a price or time limit, the reply is what the checks found.

A menu is not filtered by those limits, so a model that reads one can call a dish that misses them a fit.
"""

import re

from sqlalchemy import select
from test_agent import call, of, server  # noqa: F401  (fixtures)
from test_agent_quality import add, preview, text
from test_swaps import talk  # noqa: F401  (fixture)

from app import rules
from app.agent.llm import Reply
from app.db import session_scope
from app.models import Dish

ASK = ("Suggest a good Chinese dish under ₹300 within 35 minutes, no shellfish. Just show options, "
       "keep my cart unchanged.")
# What a model said after reading a menu: two of these three claims are false.
FALSE_CLAIM = ("Veg Manchurian (34 minutes) and Schezwan Fried Rice (44 minutes) both fit your 35-minute limit, "
               "and Hakka Noodles at ₹350 is within your ₹300 budget.")
LISTED = re.compile(r"^\d\. (.+) from (.+), ₹(\d+), about (\d+) min$", re.M)


def search(**arguments):
    return Reply(tool_calls=[call("search_restaurants", **arguments)])


def menu(restaurant_id):
    return Reply(tool_calls=[call("get_menu", restaurant_id=restaurant_id)])


def found(events):
    return next(e["result"] for e in of(events, "tool_result") if e["name"] == "search_restaurants")


def chinese(talk, said=ASK):  # noqa: F811
    talk.model.replies = [search(cuisine="chinese"), menu("R067"), Reply(content=FALSE_CLAIM)]
    return talk(said)


def test_the_reply_names_what_the_cards_show_and_nothing_over_a_limit(talk):  # noqa: F811
    events = chinese(talk)
    reply = text(events)
    cards = [r["dishes"][0] for r in found(events)["restaurants"][:4]]
    listed = LISTED.findall(reply)
    assert cards and [(name, int(price), int(eta)) for name, _, price, eta in listed] == [
        (d["name"], d["price"], d["eta_minutes"]) for d in cards]
    assert all(int(price) <= 300 and int(eta) <= 35 for _, _, price, eta in listed)
    assert not any(wrong in reply for wrong in ("Schezwan", "Hakka", "44", "350"))
    assert "Your cart is unchanged." in reply and not talk.cart()["items"]
    # The false claim was never on screen, not even for a moment before a correction.
    assert not any("Schezwan" in e["text"] for e in of(events, "token"))


def test_diet_and_allergies_hold_in_what_is_listed(talk):  # noqa: F811
    events = chinese(talk)
    ids = [r["dishes"][0]["dish_id"] for r in found(events)["restaurants"][:4]]
    with session_scope() as db:
        dishes = db.scalars(select(Dish).where(Dish.id.in_(ids))).all()
        assert dishes and all(rules.violation(d, "veg", ["peanut", "shellfish"]) is None for d in dishes)
    assert "no shellfish" in text(events) and "Allergens are as the menu lists them" in text(events)


def test_the_model_is_told_which_menu_dishes_miss_a_limit(talk):  # noqa: F811
    chinese(talk)
    read = [m["content"] for m in talk.model.last_messages if m["role"] == "tool"][-1]
    assert "over the 35 minute limit" in read and "over the ₹300 limit" in read


def test_reading_only_a_menu_still_lists_just_what_fits(talk):  # noqa: F811
    talk.model.replies = [menu("R067"), Reply(content=FALSE_CLAIM)]
    reply = text(talk("Suggest something from Dragon Hub under ₹300 within 35 minutes"))
    listed = LISTED.findall(reply)
    assert listed and all(int(price) <= 300 and int(eta) <= 35 for _, _, price, eta in listed)
    assert "Schezwan" not in reply and "Hakka" not in reply


def test_nothing_eligible_is_said_plainly_with_the_limit_in_the_way(talk):  # noqa: F811
    talk.model.replies = [search(cuisine="chinese"), Reply(content="Veg Manchurian at ₹90 fits your budget!")]
    reply = text(talk("Suggest a chinese dish under ₹100 within 35 minutes"))
    assert "I found nothing" in reply and "₹90 " not in reply
    assert "Raise the limit to ₹" in reply and "Your cart is unchanged." in reply
    assert not talk.cart()["items"]


def test_asking_for_ideas_leaves_a_filled_cart_alone(talk):  # noqa: F811
    with session_scope() as db:
        dosa = db.scalars(select(Dish).where(Dish.restaurant_id == "R067", Dish.name.startswith("Veg Manchurian"))
                          .order_by(Dish.price)).first()
    talk.model.replies = [add(dosa), preview()]
    talk("order veg manchurian")
    before = talk.cart()
    talk.model.replies = [search(cuisine="chinese"), add(dosa), Reply(content="Added it for you.")]
    reply = text(talk(ASK))
    assert talk.cart()["items"] == before["items"] and not talk.orders()
    assert "Added it" not in reply and "on its own, not added to your cart" in reply


def test_hinglish_gets_the_same_checked_list(talk):  # noqa: F811
    events = chinese(talk, "koi chinese dish suggest karo, 300 ke andar aur 35 minute mein")
    reply = text(events)
    assert "ke andar" in reply and "Aapka cart waisa hi hai." in reply and "Schezwan" not in reply


def test_without_a_price_or_time_limit_genie_keeps_its_own_words(talk):  # noqa: F811
    words = "Dragon Hub does a good Veg Manchurian. Which one should I add?"
    talk.model.replies = [search(cuisine="chinese"), Reply(content=words)]
    assert text(talk("Suggest a good Chinese dish")) == words
