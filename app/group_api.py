"""REST routes for group orders. Web only: Genie and the MCP tools do not take part."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator

from app import rules
from app.api import Me, Place, Strict, _bearer
from app.db import session_scope
from app.schemas import (
    MAX_RUPEES,
    Diet,
    DishOut,
    GroupOut,
    GroupPreviewOut,
    GroupSummaryOut,
    OrderOut,
)
from app.services import groups, users

router = APIRouter(prefix="/api/groups")


def maybe_user(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> users.UserCtx | None:
    """A friend needs no account, so a missing sign-in is not an error here."""
    with session_scope() as db:
        return users.authenticate(db, creds.credentials if creds else None)


Anyone = Annotated[users.UserCtx | None, Depends(maybe_user)]
Pass = Annotated[str | None, Header(alias="X-Group-Member")]


class Named(Strict):
    name: str = Field("Host", min_length=1, max_length=30)

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        if not (value := " ".join(value.split())):
            raise ValueError("give a name your friends will recognise")
        return value


class Create(Named):
    restaurant_id: str


class Join(Named):
    name: str = Field(min_length=1, max_length=30)
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, value):
        return rules.normalize_allergens(value)


class Joined(BaseModel):
    member_token: str
    member_id: str


class SetItem(Strict):
    dish_id: str
    quantity: int = Field(ge=0, le=groups.MAX_EACH)


class SetBudget(Strict):
    budget: int | None = Field(ge=1, le=MAX_RUPEES)  # null removes it


@router.post("", response_model=GroupOut)
def create(body: Create, user: Me):
    with session_scope() as db:
        return groups.create(db, user, body.restaurant_id, body.name)


@router.get("", response_model=list[GroupSummaryOut])
def mine(user: Me):
    with session_scope() as db:
        return groups.open_groups(db, user)


@router.get("/{code}", response_model=GroupOut)
def view(code: str, user: Anyone, member: Pass = None):
    with session_scope() as db:
        return groups.view(db, code, user, member)


@router.post("/{code}/join", response_model=Joined)
def join(code: str, body: Join):
    with session_scope() as db:
        token, member_id = groups.join(db, code, body.name, body.diet, body.allergens)
    return Joined(member_token=token, member_id=member_id)


@router.get("/{code}/menu", response_model=list[DishOut])
def menu(code: str, user: Anyone, member: Pass = None):
    with session_scope() as db:
        return groups.menu(db, code, user, member)


@router.put("/{code}/items", response_model=GroupOut)
def set_item(code: str, body: SetItem, user: Anyone, member: Pass = None):
    with session_scope() as db:
        return groups.set_item(db, code, user, member, body.dish_id, body.quantity)


@router.put("/{code}/budget", response_model=GroupOut)
def set_budget(code: str, body: SetBudget, user: Me):
    with session_scope() as db:
        return groups.set_budget(db, user, code, body.budget)


@router.delete("/{code}/members/{member_id}", response_model=GroupOut)
def remove_member(code: str, member_id: str, user: Me):
    with session_scope() as db:
        return groups.remove_member(db, user, code, member_id)


@router.delete("/{code}", status_code=204)
def cancel(code: str, user: Me):
    with session_scope() as db:
        groups.cancel(db, user, code)


@router.post("/{code}/preview", response_model=GroupPreviewOut)
def preview(code: str, user: Me):
    with session_scope() as db:
        return groups.preview(db, user, code)


@router.post("/{code}/place", response_model=OrderOut)
def place(code: str, body: Place, user: Me):
    with session_scope() as db:
        return groups.place(db, user, code, body.confirmation_id, body.override_code)
