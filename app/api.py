"""The Commerce API: REST over the same services the MCP tools use."""

import asyncio
import time
from collections import deque
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import session_scope
from app.errors import DomainError
from app.schemas import CartOut, MenuOut, OrderOut, PreviewOut, ProfileIn, ProfileOut, SearchOut
from app.services import cart, catalog, orders, users

router = APIRouter()


def get_db() -> Iterator[Session]:
    with session_scope() as db:
        yield db


# scope="function": commit BEFORE the response is sent, so a returned token or order already exists.
Db = Annotated[Session, Depends(get_db, scope="function")]
_bearer = HTTPBearer(auto_error=False)


def current_user(db: Db, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> users.UserCtx:
    user = users.authenticate(db, creds.credentials if creds else None)
    if not user:
        raise DomainError("unauthorized", "Missing or invalid bearer token.", status=401)
    return user


Me = Annotated[users.UserCtx, Depends(current_user)]


class TokenOut(BaseModel):
    token: str


class Login(BaseModel):
    email: str = Field(pattern=r"^\S+@\S+\.\S+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)


class Signup(Login):
    profile: ProfileIn


class AddItem(BaseModel):
    dish_id: str
    quantity: int | None = Field(None, ge=0, le=50)
    set_quantity: bool = False
    replace_dish_id: str | None = None
    replace_cart: bool = False


class Place(BaseModel):
    confirmation_id: str
    confirm_over_limit: bool = False


_recent_eval_tokens: deque[float] = deque()


@router.post("/api/eval/token", response_model=TokenOut)
def eval_token(profile: ProfileIn, db: Db):
    """Contract used by the graders: a fresh user with this profile, and its MCP bearer token."""
    now = time.monotonic()
    while _recent_eval_tokens and now - _recent_eval_tokens[0] > 60:
        _recent_eval_tokens.popleft()
    if len(_recent_eval_tokens) >= get_settings().eval_tokens_per_minute:
        raise DomainError("rate_limited", "Too many test users; retry in a minute.", status=429)
    _recent_eval_tokens.append(now)
    return TokenOut(token=users.create_user(db, profile, is_eval=True))


@router.post("/api/auth/signup", response_model=TokenOut)
def signup(body: Signup, db: Db):
    email = body.email.lower()
    return TokenOut(token=users.create_user(db, body.profile, email=email, password=body.password))


@router.post("/api/auth/login", response_model=TokenOut)
def login(body: Login, db: Db):
    return TokenOut(token=users.login(db, body.email.lower(), body.password))


@router.get("/api/profile", response_model=ProfileOut)
def get_profile(user: Me):
    return ProfileOut.model_validate(user, from_attributes=True)


@router.put("/api/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, user: Me, db: Db):
    return users.update_profile(db, user.id, body)


@router.get("/api/restaurants", response_model=SearchOut)
def restaurants(
    user: Me, db: Db, cuisine: str | None = None, name: str | None = None, dish: str | None = None,
    veg: bool = False, max_price: int | None = None, min_rating: float | None = None,
    max_eta_minutes: int | None = None, min_spice: int | None = None,
    exclude_allergens: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 20,
):
    return catalog.search_restaurants(
        db, user, cuisine=cuisine, name=name, dish=dish, diet="veg" if veg else None,
        exclude_allergens=exclude_allergens, max_price=max_price, min_rating=min_rating,
        max_eta_minutes=max_eta_minutes, min_spice=min_spice, limit=limit,
    )


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuOut)
def menu(restaurant_id: str, user: Me, db: Db):
    return catalog.get_menu(db, user, restaurant_id)


@router.get("/api/cart", response_model=CartOut)
def view_cart(user: Me, db: Db):
    return cart.view_cart(db, user)


@router.post("/api/cart/items", response_model=CartOut)
def add_item(body: AddItem, user: Me, db: Db):
    return cart.add_to_cart(db, user, **body.model_dump())


@router.delete("/api/cart", response_model=CartOut)
def empty_cart(user: Me, db: Db):
    return cart.clear_cart(db, user)


@router.post("/api/orders/preview", response_model=PreviewOut)
def preview(user: Me, db: Db):
    return orders.preview_order(db, user)


@router.post("/api/orders", response_model=OrderOut)
def place(body: Place, user: Me, db: Db):
    return orders.place_order(db, user, body.confirmation_id, confirm_over_limit=body.confirm_over_limit)


@router.get("/api/orders", response_model=list[OrderOut])
def my_orders(user: Me, db: Db):
    return orders.list_orders(db, user)


@router.get("/api/orders/{order_id}", response_model=OrderOut)
def one_order(order_id: str, user: Me, db: Db):
    return orders.track_order(db, user, order_id)


@router.post("/api/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: str, user: Me, db: Db):
    return orders.cancel_order(db, user, order_id)


@router.get("/api/orders/{order_id}/events")
async def order_events(order_id: str, request: Request, user: Me):
    """Live tracking over Server-Sent Events: one message each time the status changes."""

    def current() -> OrderOut:
        with session_scope() as db:
            return orders.track_order(db, user, order_id)

    await asyncio.to_thread(current)  # 404 now, not in the middle of a stream

    async def stream():
        last = None
        while not await request.is_disconnected():
            order = await asyncio.to_thread(current)
            if order.status != last:
                last = order.status
                yield f"data: {order.model_dump_json()}\n\n"
            if order.status in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(3)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
