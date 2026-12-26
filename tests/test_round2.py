"""Vague requests, stated limits, suggestions, weather and failures. Every test checks what the user ends up with."""
# ruff: noqa: F811 (pytest hands imported fixtures to tests by name)

from datetime import datetime, timedelta

import httpx
import openai
import pytest
from conftest import find_dish
from test_agent import call, chat, of, prepare, server  # noqa: F401  (fixtures)
from test_agent_quality import text
from test_http import base_url, mcp_session, new_token  # noqa: F401  (fixtures)

from app import rules
from app.agent.llm import Reply
from app.agent.vague import is_vague
from app.config import get_settings
from app.db import session_scope
from app.models import Dish, Order, Restaurant
from app.services import cart, catalog, orders, recommend, weather


def run(service, user, *args, **kwargs):
    with session_scope() as db:
        return service(db, user, *args, **kwargs)


def cart_of(chat):
    return httpx.get(f"{chat.url}/api/cart", headers=chat.auth).json()


@pytest.fixture
def talk(chat, server):
    chat.url = server[1]
    return chat


def two_cheap_dishes():
    """Two different dishes from one open restaurant."""
    first = find_dish()
    second = find_dish(where=lambda d: d.restaurant_id == first.restaurant_id and d.id != first.id)
    return first, second


# -- requests that name nothing ---------------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "something nice", "Anything good?", "Kuch accha", "I'm hungry", "recommend some food please",
    "mujhe bhook lagi hai", "कुछ अच्छा खाना", "Order something, dairy puts me in hospital.",
])
def test_a_vague_request_suggests_and_asks_and_adds_nothing(talk, message):
    events = talk(message)
    said, picks = text(events), of(events, "suggestions")[0]["picks"]
    assert talk.model.calls == 0 and said.count("?") == 1
    assert 1 <= len(picks) <= 3 and cart_of(talk)["items"] == [] and not of(events, "preview")


@pytest.mark.parametrize("message", ["something spicy", "paneer please", "anything under 200", "a chinese dinner",
                                     "kuch teekha", "order dinner", "yes", "thanks"])
def test_a_request_with_something_to_go_on_is_not_vague(message):
    assert not is_vague(message)


def test_suggestions_respect_a_restriction_said_in_the_same_breath(talk):
    events = talk("Order something, dairy puts me in hospital.")
    for pick in of(events, "suggestions")[0]["picks"]:
        with session_scope() as db:
            assert "dairy" not in db.get(Dish, pick["dish_id"]).allergens


def test_an_answer_to_genies_own_question_is_not_asked_again(talk):
    talk("something nice")
    talk.model.replies = [Reply(content="The first one it is.")]
    talk("anything")
    assert talk.model.calls == 1


def test_make_it_two_with_an_empty_cart_asks_what(talk):
    events = talk("make it two")
    assert talk.model.calls == 0 and "?" in text(events) and cart_of(talk)["items"] == []


def test_change_it_with_two_dishes_asks_which(talk):
    first, second = two_cheap_dishes()
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=first.id),
                                            call("add_to_cart", dish_id=second.id)]),
                          Reply(content="Both added.")]
    talk("add both")
    events = talk("change it")
    assert text(events).startswith("Which one") and first.name in text(events) and second.name in text(events)
    assert talk.model.calls == 2


# -- allergies ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("message, allergen", [
    ("Order something, dairy puts me in hospital.", "dairy"),
    ("peanuts send me to the ER", "peanut"),
    ("prawns make my throat close", "shellfish"),
    ("egg is dangerous for me", "egg"),
    ("doodh se tabiyat kharab ho jati hai", "dairy"),
])
def test_indirect_ways_of_stating_an_allergy(message, allergen):
    assert allergen in rules.stated_allergies(message)


@pytest.mark.parametrize("message", ["I have no food allergy", "the hospital food was bland",
                                     "this biryani is dangerously good", "I am not allergic to anything"])
def test_sentences_that_state_no_allergy(message):
    assert rules.stated_allergies(message) == [] and not rules.unnamed_allergy(message)


def test_a_serious_allergy_with_no_food_named_is_asked_about_first(talk):
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=find_dish().id)]),
                          Reply(content="I added a light dinner for you.")]
    events = talk("I have a severe food allergy, get me dinner")
    assert "Which food are you allergic to" in text(events) and cart_of(talk)["items"] == []


def test_a_promise_of_safety_is_taken_out(talk):
    talk.model.replies = [Reply(content="Masala Dosa costs ₹90. It is completely allergen-free and safe for you.")]
    said = text(talk("is the dosa ok for my peanut allergy"))
    assert "Masala Dosa costs ₹90." in said and "completely" not in said and "safe for you" not in said
    assert "as the menu lists them" in said


def test_saying_that_safety_cannot_be_promised_is_left_in(talk):
    talk.model.replies = [Reply(content="I can't promise it is safe for you.")]
    assert "can't promise" in text(talk("is the dosa ok for my peanut allergy"))


# -- limits -------------------------------------------------------------------------------------------------------

def test_a_later_bigger_cap_from_a_client_does_not_loosen_the_first(base_url):
    d = find_dish()

    async def scenario(client):
        first = await client.call_tool("add_to_cart", {"dish_id": d.id, "max_total": d.price - 1})
        assert first.is_error and "over_max_total" in first.content[0].text
        again = await client.call_tool("add_to_cart", {"dish_id": d.id, "max_total": d.price * 3})
        assert again.is_error and "over_max_total" in again.content[0].text
        raised = await client.call_tool("add_to_cart", {"dish_id": d.id, "max_total": d.price * 3,
                                                        "raise_limits": True})
        assert not raised.is_error and raised.structured_content["max_total"] == d.price * 3

    mcp_session(base_url, new_token(base_url), scenario)


def test_the_user_raising_their_budget_in_words_works(talk):
    d = find_dish()
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=d.id)]), Reply(content="Added.")]
    talk(f"add it, under {d.price}")
    talk.model.replies = [Reply(content="Done.")]
    talk("actually increase my budget to ₹900")
    assert cart_of(talk)["max_total"] == 900


def test_a_quantity_over_the_limit_keeps_the_cart_and_offers_two_ways_on(talk):
    d = find_dish()
    limit = d.price + 1
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=d.id)]), Reply(content="Added.")]
    talk(f"add it, under {limit}")
    events = talk("make it three")
    said = text(events)
    assert "left your cart as it was" in said and f"₹{3 * d.price - limit} above" in said and said.endswith("?")
    assert cart_of(talk)["items"][0]["quantity"] == 1 and talk.model.calls == 2


# -- delivery time ------------------------------------------------------------------------------------------------

def test_the_time_shown_for_a_dish_is_the_time_its_order_would_take(make_user):
    _, user = make_user()
    d = find_dish()
    shown = next(x for x in run(catalog.get_menu, user, d.restaurant_id).dishes if x.dish_id == d.id)
    assert run(cart.add_to_cart, user, d.id).eta_minutes == shown.eta_minutes


def test_the_demo_speed_follows_each_orders_own_estimate():
    speed = get_settings().sim_speed
    order = Order(eta_minutes=40, placed_at=rules.utcnow() - timedelta(minutes=1), cancelled_at=None)
    assert orders.simulated_minutes(order) == pytest.approx(speed, abs=0.2)
    order.placed_at = rules.utcnow() - timedelta(minutes=40 / speed + 1)
    assert orders.status_of(order) == "DELIVERED"


# -- numbers in Hindi and Hinglish --------------------------------------------------------------------------------

@pytest.mark.parametrize("message, field, value", [
    ("teen sau ke andar kuch mangwa do", "max_total", 300),
    ("dhai sau ke andar", "max_total", 250),
    ("tees minute mein chahiye", "max_eta_minutes", 30),
])
def test_spoken_hinglish_limits(message, field, value):
    assert rules.stated_limits(message).get(field) == value


# -- what was counted ---------------------------------------------------------------------------------------------

def test_the_reply_reports_what_it_really_did(talk):
    prepare(talk.model)
    done = of(talk("get me dinner"), "done")[0]
    assert (done["tool_calls"], done["model_calls"]) == (2, 2)
    assert done["cost_usd"] is None  # no prices configured: no made-up figure
    assert done["checks"]["diet"] == "nonveg"


def test_cost_uses_the_configured_prices(talk, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_input_usd_per_m", 1.0)
    monkeypatch.setattr(settings, "llm_output_usd_per_m", 2.0)
    talk.model.replies = [Reply(content="What would you like?", prompt_tokens=1000, completion_tokens=500)]
    done = of(talk("tell me about dosa"), "done")[0]
    assert done["cost_usd"] == pytest.approx(0.002)


# -- suggestions from the time, the weather and past orders -------------------------------------------------------

NOON = datetime(2026, 12, 26, 13, 0, tzinfo=rules.IST)


def picks_for(user, **kwargs):
    with session_scope() as db:
        return recommend.recommend(db, user, now=NOON, **kwargs)


def test_picks_stay_inside_diet_allergies_budget_and_opening_hours(make_user):
    _, user = make_user(diet="veg", allergens=["dairy"], budget=250)
    found = picks_for(user)
    assert found.meal == "lunch" and found.greeting == "Good afternoon" and found.picks
    with session_scope() as db:
        for pick in found.picks:
            dish = db.get(Dish, pick.dish.dish_id)
            assert dish.veg_type == "veg" and "dairy" not in dish.allergens and dish.price <= 250
            assert db.get(Restaurant, pick.restaurant_id).is_open
    assert len({p.restaurant_id for p in found.picks}) == len(found.picks)
    assert len({p.dish.name.split(" (")[0] for p in found.picks}) == len(found.picks)


def test_picks_learn_from_orders_that_went_through_only(make_user):
    _, user = make_user()
    d = find_dish()
    run(cart.add_to_cart, user, d.id)
    order = run(orders.place_order, user, run(orders.preview_order, user).confirmation_id)
    assert picks_for(user).past_orders == 1 and picks_for(user).favourite_cuisine
    run(orders.cancel_order, user, order.order_id)
    assert picks_for(user).past_orders == 0 and picks_for(user).favourite_cuisine is None


def test_weather_is_a_reason_only_when_it_is_known(make_user):
    _, user = make_user()
    assert not any("rain" in r for p in picks_for(user).picks for r in p.reasons)
    wet = picks_for(user, weather=weather.Weather(24, "rain"))
    assert wet.weather.condition == "rain" and any("rainy" in r for p in wet.picks for r in p.reasons)


def test_reading_the_weather_service():
    assert weather.read({"weather_code": 61, "temperature_2m": 24.4, "precipitation": 1.2}).wet
    assert weather.read({"weather_code": 0, "temperature_2m": 31.6}) == weather.Weather(32, "clear")


def test_a_weather_failure_is_unknown_and_is_not_retried_at_once(monkeypatch):
    tries = []

    def fail(*_):
        tries.append(1)
        raise TimeoutError

    monkeypatch.setattr(get_settings(), "weather_enabled", True)
    monkeypatch.setattr(weather, "_fetch", fail)
    weather._cache.clear()
    assert weather.current("Delhi") is None and weather.current("Delhi") is None and len(tries) == 1
    weather._cache.clear()


def test_the_browser_can_supply_the_weather_only_when_the_server_cannot(server, make_user, monkeypatch):
    token, _ = make_user()
    url = f"{server[1]}/api/recommendations"
    auth = {"Authorization": f"Bearer {token}"}
    rain = {"temp_c": 24.4, "weather_code": 61}

    def get(**params):
        return httpx.get(url, headers=auth, params=params)

    def fail(*_):
        raise TimeoutError

    assert get(**rain).json()["weather"] is None and get().json()["weather_url"] is None  # turned off: ignored
    monkeypatch.setattr(get_settings(), "weather_enabled", True)
    monkeypatch.setattr(weather, "_fetch", fail)
    weather._cache.clear()
    assert "latitude=12.97" in get().json()["weather_url"]
    told = get(**rain).json()
    assert told["weather"] == {"temp_c": 24, "condition": "rain"} and told["weather_url"] is None
    assert get(temp_c=999, weather_code=61).status_code == 422
    weather._cache.clear()
    monkeypatch.setattr(weather, "_fetch", lambda *_: {"temperature_2m": 31, "weather_code": 0})
    assert get(**rain).json()["weather"] == {"temp_c": 31, "condition": "clear"}  # the server's own reading wins
    weather._cache.clear()


def test_suggestions_need_a_signed_in_user(server):
    assert httpx.get(f"{server[1]}/api/recommendations").status_code == 401


# -- when nothing fits --------------------------------------------------------------------------------------------

def test_closest_options_change_one_limit_and_never_the_diet_or_allergies(make_user):
    _, user = make_user(diet="veg", allergens=["peanut"])
    found = run(catalog.search_restaurants, user, max_price=1)
    assert not found.restaurants and found.alternatives and found.alternatives[0].startswith("Raise the limit to ₹")
    assert run(cart.view_cart, user).items == []
    assert not any(word in " ".join(found.alternatives).lower() for word in ("allerg", "diet", "non-veg"))


# -- a conversation that changes its mind -------------------------------------------------------------------------

def test_change_after_the_preview_then_yes_places_the_new_number(talk):
    prepare(talk.model)
    talk("get me dinner")
    events = talk("make it two")
    assert of(events, "preview")[0]["preview"]["cart"]["items"][0]["quantity"] == 2 and not talk.orders()
    talk("yes")
    assert len(talk.orders()) == 1 and talk.orders()[0]["items"][0]["quantity"] == 2


def test_an_allergy_told_midway_blocks_the_order_already_on_screen(talk):
    d = find_dish(where=lambda d: "dairy" in d.allergens)
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=d.id), call("preview_order")])]
    talk("get me dinner")
    talk.model.replies = [Reply(content="Noted.")]
    talk("wait, I am allergic to dairy")
    talk.model.replies = [Reply(content="Yes to what?")]
    talk("yes")
    assert talk.orders() == []


@pytest.mark.parametrize("failure", [
    openai.APITimeoutError(request=httpx.Request("POST", "http://model")),
    openai.APIConnectionError(request=httpx.Request("POST", "http://model")),
])
def test_a_model_failure_places_nothing_and_says_so(talk, failure):
    async def fail(*_):
        raise failure

    talk.model.complete = fail
    events = talk("get me dinner")
    assert of(events, "error") and of(events, "error")[0]["message"] and talk.orders() == []


def test_yes_sent_twice_at_once_places_one_order(talk):
    from concurrent.futures import ThreadPoolExecutor

    prepare(talk.model)
    talk("get me dinner")
    talk.model.replies = [Reply(content="Already done.")] * 2
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(talk, ["yes", "yes"]))
    assert len(talk.orders()) == 1


def test_a_hinglish_order_is_asked_in_hinglish_and_haan_places_it(talk):
    d = find_dish()
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=d.id), call("preview_order")])]
    said = text(talk("ek dosa mangwa do"))
    assert "Aapka order" in said and "haan" in said and not talk.orders()
    talk("haan")
    assert len(talk.orders()) == 1


def test_an_edit_that_breaks_the_limit_leaves_nothing_to_say_yes_to(talk):
    d = find_dish()
    talk.model.replies = [Reply(tool_calls=[call("add_to_cart", dish_id=d.id), call("preview_order")])]
    talk(f"get me dinner under {d.price}")
    talk("make it three")
    talk.model.replies = [Reply(content="Yes to what?")]
    talk("yes")
    assert talk.orders() == [] and cart_of(talk)["items"][0]["quantity"] == 1


def test_a_failed_review_after_a_change_says_the_cart_did_change(talk, monkeypatch):
    from sqlalchemy.exc import OperationalError

    prepare(talk.model)
    talk("get me dinner")

    def down(*args, **kwargs):
        raise OperationalError("select", {}, Exception("connection lost"))

    monkeypatch.setattr(orders, "preview_order", down)
    events = talk("make it two")
    assert cart_of(talk)["items"][0]["quantity"] == 2
    assert "Your cart now has 2 x" in text(events) and "left your cart" not in text(events)
    assert not of(events, "preview")
    monkeypatch.undo()
    talk.model.replies = [Reply(content="Shall I review it again?")]
    talk("yes")
    assert talk.orders() == []


def test_a_database_failure_places_nothing_and_says_so(talk, monkeypatch):
    from sqlalchemy.exc import OperationalError

    prepare(talk.model)
    talk("get me dinner")

    def down(*args, **kwargs):
        raise OperationalError("insert", {}, Exception("connection lost"))

    monkeypatch.setattr(orders, "record_order", down)
    events = talk("yes")
    assert talk.orders() == [] and not of(events, "order")
    assert "went wrong on our side" in text(events) and "connection lost" not in str(events)


def test_two_adds_at_once_are_both_counted(make_user):
    from concurrent.futures import ThreadPoolExecutor

    _, user = make_user()
    d = find_dish()
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: run(cart.add_to_cart, user, d.id), range(2)))
    assert run(cart.view_cart, user).items[0].quantity == 2
