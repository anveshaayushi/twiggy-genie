"""Load the challenge dataset. Safe to run on every start: it does nothing if data is already there."""

import json
from pathlib import Path

from sqlalchemy import func, select

from app.db import engine, session_scope
from app.models import Base, Dish, Restaurant

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def seed() -> None:
    Base.metadata.create_all(engine)
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(Restaurant)):
            return
        for row in json.loads((DATA_DIR / "restaurants.json").read_text()):
            db.add(Restaurant(**row))
        db.flush()  # restaurants must exist before dishes reference them
        for row in json.loads((DATA_DIR / "dishes.json").read_text()):
            db.add(Dish(**row))


if __name__ == "__main__":
    seed()
    print("Seeded.")
