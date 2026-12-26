"""The Commerce API: REST over the same services the MCP tools use."""

import asyncio
import threading
import time
from collections import deque
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings
from app.db import session_scope
from app.errors import DomainError
from app.schemas import (
    MAX_MINUTES,
    MAX_RUPEES,
    CartOut,
    MenuOut,
    OrderOut,
    PreviewOut,
    ProfileIn,
    ProfileOut,
    RecommendOut,
    SearchOut,
    UsualOut,
)
from app.services import cart, catalog, orders, recommend, users, usual, weather

router = APIRouter()


# Every endpoint opens its session inside its own body, so the connection is back in the pool before
# FastAPI needs another worker thread to build the response. Holding it longer deadlocks under load.
# It also means the commit happens before the response is sent.
_bearer = HTTPBearer(auto_error=False)


def current_user(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> users.UserCtx:
    with session_scope() as db:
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


class Strict(BaseModel):
    # A misspelled field must fail loudly: silently dropping "allergens" would add the dish anyway.
    model_config = ConfigDict(extra="forbid")


class AddItem(Strict):
    dish_id: str
    quantity: int | None = Field(None, ge=0, le=50)
    set_quantity: bool = False
    replace_dish_id: str | None = None
    replace_cart: bool = False
    exclude_allergens: list[str] | None = Field(None, max_length=30)


class Place(Strict):
    confirmation_id: str
    override_code: str | None = None


_recent_eval_tokens: deque[float] = deque()


LOGIN_WINDOW = 600  # seconds
_login_tries: dict[str, deque[float]] = {}
_login_lock = threading.Lock()


def _count_login_try(email: str) -> None:
    """Refuse an email that has had too many wrong passwords lately.

    A try is counted before the password is checked, so parallel guesses cannot slip past the limit. A right
    password clears the count. It lives in memory, like the other limits: run one instance.
    """
    now = time.monotonic()
    with _login_lock:
        if len(_login_tries) > 10_000:  # a flood of made-up emails must not grow this forever
            for old in [key for key, tries in _login_tries.items() if now - tries[-1] > LOGIN_WINDOW]:
                del _login_tries[old]
        tries = _login_tries.setdefault(email, deque())
        while tries and now - tries[0] > LOGIN_WINDOW:
            tries.popleft()
        if len(tries) >= get_settings().login_tries_per_10_min:
            raise DomainError("too_many_attempts", "Too many wrong passwords. Try again in 10 minutes.", status=429)
        tries.append(now)


@router.post("/api/eval/token", response_model=TokenOut)
def eval_token(profile: ProfileIn):
    """Contract used by the graders: a fresh user with this profile, and its MCP bearer token."""
    now = time.monotonic()
    while _recent_eval_tokens and now - _recent_eval_tokens[0] > 60:
        _recent_eval_tokens.popleft()
    if len(_recent_eval_tokens) >= get_settings().eval_tokens_per_minute:
        raise DomainError("rate_limited", "Too many test users; retry in a minute.", status=429)
    _recent_eval_tokens.append(now)
    with session_scope() as db:
        return TokenOut(token=users.create_user(db, profile, is_eval=True))


@router.post("/api/auth/signup", response_model=TokenOut)
def signup(body: Signup):
    email = body.email.lower()
    with session_scope() as db:
        return TokenOut(token=users.create_user(db, body.profile, email=email, password=body.password))


@router.post("/api/auth/login", response_model=TokenOut)
def login(body: Login):
    email = body.email.lower()
    _count_login_try(email)
    with session_scope() as db:
        token = users.login(db, email, body.password)
    _login_tries.pop(email, None)
    return TokenOut(token=token)


@router.post("/api/auth/logout", status_code=204)
def logout(user: Me, creds: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)]):
    """The token stops working everywhere, not only in this browser."""
    with session_scope() as db:
        users.revoke_token(db, creds.credentials)


@router.get("/api/profile", response_model=ProfileOut)
def get_profile(user: Me):
    return ProfileOut.model_validate(user, from_attributes=True)


@router.put("/api/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, user: Me):
    with session_scope() as db:
        return users.update_profile(db, user.id, body)


@router.get("/api/restaurants", response_model=SearchOut)
def restaurants(
    user: Me, cuisine: str | None = None, name: str | None = None, dish: str | None = None,
    veg: bool = False, max_price: Annotated[int | None, Query(ge=1, le=MAX_RUPEES)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta_minutes: Annotated[int | None, Query(ge=1, le=MAX_MINUTES)] = None,
    min_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    max_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    max_sweet: Annotated[int | None, Query(ge=0, le=3)] = None,
    min_tangy: Annotated[int | None, Query(ge=0, le=3)] = None,
    max_tangy: Annotated[int | None, Query(ge=0, le=3)] = None,
    exclude_allergens: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 20,
):
    with session_scope() as db:
        return catalog.search_restaurants(
            db, user, cuisine=cuisine, name=name, dish=dish, diet="veg" if veg else None,
            exclude_allergens=exclude_allergens, max_price=max_price, min_rating=min_rating,
            max_eta_minutes=max_eta_minutes, min_spice=min_spice, max_spice=max_spice, max_sweet=max_sweet,
            min_tangy=min_tangy, max_tangy=max_tangy, limit=limit,
            remember_diet=False,
        )


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuOut)
def menu(restaurant_id: str, user: Me):
    with session_scope() as db:
        return catalog.get_menu(db, user, restaurant_id)


@router.get("/api/cart", response_model=CartOut)
def view_cart(user: Me):
    with session_scope() as db:
        return cart.view_cart(db, user)


@router.post("/api/cart/items", response_model=CartOut)
def add_item(body: AddItem, user: Me):
    with session_scope() as db:
        return cart.add_to_cart(db, user, **body.model_dump())


@router.delete("/api/cart", response_model=CartOut)
def empty_cart(user: Me):
    with session_scope() as db:
        return cart.clear_cart(db, user)


@router.post("/api/orders/preview", response_model=PreviewOut)
def preview(user: Me):
    with session_scope() as db:
        return orders.preview_order(db, user)


@router.post("/api/orders", response_model=OrderOut)
def place(body: Place, user: Me):
    with session_scope() as db:
        return orders.place_order(db, user, body.confirmation_id, override_code=body.override_code)


@router.get("/api/recommendations", response_model=RecommendOut)
def recommendations(
    user: Me,
    temp_c: Annotated[float | None, Query(ge=-50, le=60)] = None,
    weather_code: Annotated[int | None, Query(ge=0, le=99)] = None,
    precipitation: Annotated[float, Query(ge=0, le=1000)] = 0,
):
    sky = weather.current(user.city)  # before the session opens: it may wait on the network
    lookup = None if sky else weather.lookup_url(user.city)
    # A reading sent by the browser is used only when ours failed. It can reorder that user's suggestions, no more.
    if lookup and temp_c is not None and weather_code is not None:
        sky = weather.read({"temperature_2m": temp_c, "weather_code": weather_code, "precipitation": precipitation})
        lookup = None
    with session_scope() as db:
        out = recommend.recommend(db, user, weather=sky)
    out.weather_url = lookup
    return out


@router.get("/api/usual", response_model=list[UsualOut])
def my_usual(user: Me):
    with session_scope() as db:
        return usual.usual_orders(db, user)


@router.get("/api/orders", response_model=list[OrderOut])
def my_orders(user: Me):
    with session_scope() as db:
        return orders.list_orders(db, user)


@router.get("/api/orders/{order_id}", response_model=OrderOut)
def one_order(order_id: str, user: Me):
    with session_scope() as db:
        return orders.track_order(db, user, order_id)


@router.post("/api/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: str, user: Me):
    with session_scope() as db:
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
