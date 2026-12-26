"""Tests run against a real Postgres (row locks matter), in a separate database."""

import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy_test")
os.environ["ENFORCE_HOURS"] = "true"
os.environ["LLM_API_KEY"] = ""
os.environ["WEATHER_ENABLED"] = "false"  # tests never call the weather service
# The suite makes more test users per minute than the graders' endpoint allows.
os.environ["EVAL_TOKENS_PER_MINUTE"] = "100000"

import pytest
from sqlalchemy import select

from app.db import engine, session_scope
from app.models import Base, Dish, Restaurant
from app.schemas import ProfileIn
from app.seed import seed
from app.services import users


@pytest.fixture(scope="session", autouse=True)
def database():
    Base.metadata.drop_all(engine)
    seed()


@pytest.fixture
def make_user():
    """make_user(...) -> (token, UserCtx). Eval users by default, so the clock does not matter."""

    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=None, is_eval=True):
        profile = ProfileIn(diet=diet, allergens=list(allergens), city=city, budget=budget)
        with session_scope() as db:
            token = users.create_user(db, profile, is_eval=is_eval)
        with session_scope() as db:
            return token, users.authenticate(db, token)

    return make


def find_dish(city="Bengaluru", *, name="", where=None, open_only=True):
    """The cheapest dish in a city matching a condition."""
    with session_scope() as db:
        query = (select(Dish).join(Restaurant)
                 .where(Restaurant.city == city, Dish.name.icontains(name))
                 .order_by(Dish.price, Dish.id))
        if open_only:
            query = query.where(Restaurant.is_open)
        return next(d for d in db.scalars(query) if where is None or where(d))
