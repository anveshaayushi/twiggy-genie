"""Group orders: each person's own rules hold, and the group checkout is as strict as a normal one."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import find_dish
from fastapi.testclient import TestClient

from app.db import session_scope
from app.main import create_app
from app.models import Cart, Dish, GroupOrder, Restaurant


@pytest.fixture(scope="module")
def web():
    with TestClient(create_app()) as client:
        yield client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def account(web, diet="nonveg", allergens=(), budget=None):
    return web.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": "Bengaluru",
                                              "budget": budget}).json()["token"]


def kitchen():
    """An open Bengaluru restaurant with its dishes by kind, so every test uses the same menu."""
    with session_scope() as db:
        open_now = db.query(Restaurant).filter(Restaurant.city == "Bengaluru", Restaurant.is_open)
        for r in open_now.order_by(Restaurant.id):
            dishes = db.query(Dish).filter(Dish.restaurant_id == r.id).order_by(Dish.price, Dish.id).all()
            veg = next((d for d in dishes if d.veg_type == "veg" and "dairy" not in d.allergens), None)
            meat = next((d for d in dishes if d.veg_type == "nonveg"), None)
            dairy = next((d for d in dishes if d.veg_type == "veg" and "dairy" in d.allergens), None)
            if veg and meat and dairy:
                return r.id, veg, meat, dairy
    raise AssertionError("no restaurant has all three kinds")


class Table:
    """One group order: the host, and friends who joined with the link."""

    def __init__(self, web, **host):
        self.web, self.host = web, bearer(account(web, **host))
        self.restaurant, self.veg, self.meat, self.dairy = kitchen()
        created = web.post("/api/groups", json={"restaurant_id": self.restaurant, "name": "Asha"}, headers=self.host)
        assert created.status_code == 200, created.text
        self.code = created.json()["code"]
        self.url = f"/api/groups/{self.code}"

    def friend(self, name="Ravi", diet="nonveg", allergens=()):
        joined = self.web.post(f"{self.url}/join", json={"name": name, "diet": diet, "allergens": list(allergens)})
        assert joined.status_code == 200, joined.text
        return {"X-Group-Member": joined.json()["member_token"]}

    def add(self, who, dish, quantity=1):
        return self.web.put(f"{self.url}/items", json={"dish_id": dish.id, "quantity": quantity}, headers=who)

    def review(self):
        return self.web.post(f"{self.url}/preview", headers=self.host)

    def pay(self, confirmation_id, **extra):
        return self.web.post(f"{self.url}/place", json={"confirmation_id": confirmation_id, **extra},
                             headers=self.host)

    def orders(self):
        return self.web.get("/api/orders", headers=self.host).json()


def test_friends_add_food_and_the_host_places_one_order(web):
    table = Table(web)
    ravi = table.friend()
    assert table.add(table.host, table.veg, 2).status_code == 200
    assert table.add(ravi, table.veg).status_code == 200
    assert table.add(ravi, table.meat).status_code == 200
    seen = table.review().json()
    shares = {m["name"]: m["subtotal"] for m in seen["members"]}
    assert shares == {"Asha": 2 * table.veg.price, "Ravi": table.veg.price + table.meat.price}
    assert seen["total"] == sum(shares.values())
    assert table.orders() == []  # looking is not ordering
    order = table.pay(seen["confirmation_id"]).json()
    assert order["total"] == seen["total"]
    assert {(i["dish_id"], i["quantity"]) for i in order["items"]} == {(table.veg.id, 3), (table.meat.id, 1)}
    after = web.get(table.url, headers=ravi).json()
    assert after["status"] == "placed" and after["order_status"] == "PLACED" and after["order_id"] is None
    assert table.add(ravi, table.veg, 3).json()["error"] == "group_placed"


def test_each_persons_own_allergy_and_diet_apply_to_their_own_dishes(web):
    table = Table(web, diet="veg")
    ravi = table.friend("Ravi", allergens=["lactose"])
    meena = table.friend("Meena", diet="veg")
    assert table.add(ravi, table.dairy).json()["error"] == "dish_not_allowed"
    assert table.add(meena, table.meat).json()["error"] == "dish_not_allowed"
    assert table.add(table.host, table.meat).json()["error"] == "dish_not_allowed"
    # Ravi's allergy does not stop Meena, and a vegetarian host does not stop Ravi's chicken.
    assert table.add(meena, table.dairy).status_code == 200
    assert table.add(ravi, table.meat).status_code == 200
    seen = table.review().json()
    assert table.pay(seen["confirmation_id"]).status_code == 200


def test_an_allergy_the_host_tells_genie_later_still_counts(web):
    table = Table(web)
    assert table.add(table.host, table.dairy).status_code == 200
    with session_scope() as db:  # what stating it in chat does
        db.get(Cart, db.get(GroupOrder, table.code).host_id).extra_allergens = ["dairy"]
    refused = table.review().json()
    assert refused["error"] == "dish_not_allowed" and "Asha" in refused["message"]


def test_a_friend_changing_the_order_voids_the_hosts_yes(web):
    table = Table(web)
    ravi = table.friend()
    table.add(ravi, table.veg)
    seen = table.review().json()
    table.add(ravi, table.veg, 4)
    assert table.pay(seen["confirmation_id"]).json()["error"] == "group_changed"
    assert table.orders() == []


def test_a_change_that_keeps_the_total_still_voids_the_yes(web):
    table = Table(web)
    ravi, meena = table.friend("Ravi"), table.friend("Meena")
    table.add(ravi, table.veg)
    seen = table.review().json()
    table.add(ravi, table.veg, 0)  # Ravi drops out and Meena takes the same dish: same total, different bill
    table.add(meena, table.veg)
    assert table.pay(seen["confirmation_id"]).json()["error"] == "group_changed"


def test_only_the_host_can_check_out_or_remove_people(web):
    table = Table(web)
    ravi = table.friend()
    table.add(ravi, table.veg)
    stranger = bearer(account(web))
    for headers in (ravi, stranger):
        assert web.post(f"{table.url}/preview", headers=headers).status_code in (401, 403)
    me = web.get(table.url, headers=ravi).json()["you"]
    assert web.delete(f"{table.url}/members/{me}", headers=stranger).status_code == 403
    assert web.delete(f"{table.url}/members/{me}", headers=table.host).json()["total"] == 0
    assert table.add(ravi, table.veg).status_code == 403  # their pass is gone with them


def test_the_link_alone_shows_no_food_and_friends_never_see_each_others_details(web):
    table = Table(web, allergens=["peanut"])
    ravi = table.friend("Ravi", allergens=["shellfish"])
    table.friend("Meena", allergens=["soy"])
    table.add(table.host, table.veg)
    bare = web.get(table.url).json()
    assert bare["members"] == [] and bare["total"] == 0 and bare["joined"] == 3 and bare["host_name"] == "Asha"
    assert web.get(f"{table.url}/menu").status_code == 403
    assert table.add({"X-Group-Member": "guess"}, table.veg).status_code == 403
    seen = web.get(table.url, headers=ravi).text
    assert not any(word in seen for word in ("peanut", "soy", "shellfish", "allerg", "Central Bengaluru", "diet"))


def test_above_2000_needs_a_second_yes(web):
    table = Table(web)
    friends = [table.friend(f"F{n}") for n in range(2000 // (table.meat.price * 10) + 1)]
    for friend in friends:
        assert table.add(friend, table.meat, 5).status_code == 200
        assert table.add(friend, table.veg, 10).status_code == 200
    seen = table.review().json()
    assert seen["total"] > 2000 and seen["requires_extra_confirmation"]
    first = table.pay(seen["confirmation_id"])
    assert first.json()["error"] == "extra_confirmation_required" and table.orders() == []
    assert table.pay(seen["confirmation_id"], override_code="000000").status_code == 409
    assert table.pay(seen["confirmation_id"], override_code=first.json()["override_code"]).status_code == 200
    assert len(table.orders()) == 1


def set_budget(table, budget, who=None):
    return table.web.put(f"{table.url}/budget", json={"budget": budget}, headers=who or table.host)


def test_the_group_budget_takes_the_place_of_the_hosts_own(web):
    table = Table(web, budget=1)  # their own budget would stop any order
    ravi = table.friend()
    table.add(ravi, table.veg)
    assert set_budget(table, 1500).json()["budget"] == 1500
    assert web.get(table.url, headers=ravi).json()["budget"] == 1500
    assert web.get(table.url).json()["budget"] is None  # not for someone who only has the link
    seen = table.review().json()
    assert seen["budget"] == 1500 and not seen["requires_extra_confirmation"]
    assert table.pay(seen["confirmation_id"]).status_code == 200


def test_going_over_the_group_budget_needs_a_second_yes(web):
    table = Table(web)
    table.add(table.friend(), table.meat, 3)
    set_budget(table, table.meat.price)
    seen = table.review().json()
    assert "over the group budget" in seen["extra_confirmation_reasons"][0]
    first = table.pay(seen["confirmation_id"])
    assert first.json()["error"] == "extra_confirmation_required" and table.orders() == []
    assert table.pay(seen["confirmation_id"], override_code=first.json()["override_code"]).status_code == 200


def test_only_the_host_sets_the_budget_and_changing_it_voids_the_yes(web):
    table = Table(web, budget=1)
    ravi = table.friend()
    table.add(ravi, table.veg)
    assert set_budget(table, 100, who=ravi).status_code == 401  # a friend's pass is not a sign-in
    other = bearer(account(web))
    assert set_budget(table, 100, who=other).status_code == 403
    assert set_budget(table, 0).status_code == 422
    set_budget(table, 5000)
    seen = table.review().json()
    assert set_budget(table, None).json()["budget"] is None  # back to the host's own budget
    assert table.pay(seen["confirmation_id"]).json()["error"] == "group_changed"
    assert "over your budget" in table.review().json()["extra_confirmation_reasons"][0]


def test_confirmation_ids_cannot_be_crossed_over(web):
    table = Table(web)
    table.add(table.host, table.veg)
    group_yes = table.review().json()["confirmation_id"]

    # A group's id on the normal checkout, with a cart that would cost the same.
    web.post("/api/cart/items", json={"dish_id": table.veg.id}, headers=table.host)
    used = web.post("/api/orders", json={"confirmation_id": group_yes}, headers=table.host)
    assert used.status_code == 409 and table.orders() == []

    # A cart's id on the group checkout.
    cart_yes = web.post("/api/orders/preview", headers=table.host).json()["confirmation_id"]
    assert table.pay(cart_yes).json()["error"] == "invalid_confirmation"

    # One group's id on another group of the same host.
    second = web.post("/api/groups", json={"restaurant_id": table.restaurant}, headers=table.host).json()["code"]
    web.put(f"/api/groups/{second}/items", json={"dish_id": table.veg.id, "quantity": 1}, headers=table.host)
    crossed = web.post(f"/api/groups/{second}/place", json={"confirmation_id": group_yes}, headers=table.host)
    assert crossed.json()["error"] == "invalid_confirmation" and table.orders() == []


def test_paying_twice_or_at_once_makes_one_order(web):
    table = Table(web)
    table.add(table.host, table.veg)
    yes = table.review().json()["confirmation_id"]
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: table.pay(yes).status_code, range(8)))
    assert codes.count(200) == 1 and len(table.orders()) == 1


def test_a_group_holds_ten_even_when_they_join_at_once(web):
    table = Table(web)
    body = {"name": "Guest", "diet": "veg", "allergens": []}
    with ThreadPoolExecutor(15) as pool:
        codes = list(pool.map(lambda _: web.post(f"{table.url}/join", json=body).status_code, range(15)))
    assert codes.count(200) == 9 and web.get(table.url).json()["joined"] == 10


def test_cancelled_links_stop_working_and_a_group_order_is_not_your_usual(web):
    table = Table(web)
    table.add(table.host, table.veg)
    table.pay(table.review().json()["confirmation_id"])
    assert web.get("/api/usual", headers=table.host).json() == []
    other = Table(web)
    ravi = other.friend()
    assert web.delete(other.url, headers=other.host).status_code == 204
    assert other.add(ravi, other.veg).json()["error"] == "group_cancelled"
    assert web.get("/api/groups/nope").status_code == 404


def test_an_empty_group_and_bad_input_are_refused(web):
    table = Table(web)
    assert table.review().json()["error"] == "cart_empty"
    assert web.post(f"{table.url}/join", json={"name": "   ", "diet": "veg"}).status_code == 422
    assert web.post(f"{table.url}/join", json={"name": "x" * 31, "diet": "veg"}).status_code == 422
    assert table.add(table.host, table.veg, 11).status_code == 422
    elsewhere = find_dish(where=lambda d: d.restaurant_id != table.restaurant)
    assert table.add(table.host, elsewhere).json()["error"] == "dish_not_found"
    mumbai = find_dish("Mumbai")
    assert web.post("/api/groups", json={"restaurant_id": mumbai.restaurant_id}, headers=table.host).status_code == 409
