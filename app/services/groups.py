"""Group orders: friends add dishes from a shared link, and the host checks out once.

Each person's own diet and allergies apply to their own dishes, so a vegetarian host does not block a friend's
chicken. Nobody's cart is touched. The order itself is written by the same code as any other, behind a
confirmation id and, when needed, a second yes.
"""

import secrets
from dataclasses import replace
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth, rules
from app.config import get_settings
from app.errors import DomainError
from app.models import Cart, Confirmation, Dish, GroupItem, GroupMember, GroupOrder, GroupPreview, Order, Restaurant
from app.schemas import DishOut, GroupMemberOut, GroupOut, GroupPreviewOut, GroupSummaryOut, LineOut, OrderOut
from app.services import cart as cart_service
from app.services import catalog, orders, users
from app.services.users import UserCtx

MAX_MEMBERS = 10
MAX_EACH = 10  # portions of one dish for one person
OPEN_HOURS = 3
NOT_A_CART = -1  # no cart ever has this version, so `place_order` can never use a group's confirmation

CLOSED = {
    "placed": "This group order has already been placed.",
    "cancelled": "The host cancelled this group order.",
    "expired": "This group order has expired. Ask the host for a new link.",
}


def _find(db: Session, code: str, *, lock: bool = False) -> GroupOrder:
    query = select(GroupOrder).where(GroupOrder.code == code)
    if lock:  # friends adding at once, or adding while the host pays, wait their turn
        query = query.with_for_update().execution_options(populate_existing=True)
    if group := db.scalars(query).first():
        return group
    raise DomainError("group_not_found", "That group order link is not valid.", status=404)


def status_of(group: GroupOrder) -> str:
    if group.order_id:
        return "placed"
    if group.cancelled_at:
        return "cancelled"
    return "expired" if group.expires_at <= rules.utcnow() else "open"


def _require_open(group: GroupOrder) -> None:
    if (status := status_of(group)) != "open":
        raise DomainError(f"group_{status}", CLOSED[status])


def _require_host(group: GroupOrder, user: UserCtx) -> None:
    if user.id != group.host_id:
        raise DomainError("host_only", "Only the person who started the group order can do that.", status=403)


def _who(group: GroupOrder, user: UserCtx | None, member_token: str | None) -> GroupMember | None:
    """The host is recognised by their account, a friend by the token they got on joining."""
    if user and user.id == group.host_id:
        return next(m for m in group.members if m.is_host)
    if not member_token:
        return None
    hashed = auth.hash_token(member_token)
    return next((m for m in group.members if m.token_hash == hashed), None)


def _require_member(group: GroupOrder, user: UserCtx | None, member_token: str | None) -> GroupMember:
    if member := _who(group, user, member_token):
        return member
    raise DomainError("not_a_member", "Join the group order first.", status=403)


def _limits(db: Session, group: GroupOrder, member: GroupMember) -> tuple[str, list[str]]:
    if member.is_host:  # read fresh: an allergy told to Genie since the group began counts too
        return cart_service.effective_limits(users.context_of(db, group.host_id), db.get(Cart, group.host_id))
    return member.diet, list(member.allergens)


def _member_out(member: GroupMember) -> GroupMemberOut:
    items = [LineOut(dish_id=i.dish_id, name=i.dish.name, quantity=i.quantity, unit_price=i.dish.price,
                     line_total=i.dish.price * i.quantity) for i in member.items]
    return GroupMemberOut(member_id=member.id, name=member.name, is_host=member.is_host, items=items,
                          subtotal=sum(line.line_total for line in items))


def _merged(group: GroupOrder) -> list[tuple[Dish, int]]:
    """Everyone's food as one order: the same dish from two people becomes one line."""
    dishes, quantities = {}, {}
    for member in group.members:
        for item in member.items:
            dishes[item.dish_id] = item.dish
            quantities[item.dish_id] = quantities.get(item.dish_id, 0) + item.quantity
    return [(dishes[i], quantities[i]) for i in sorted(dishes)]


def _out(db: Session, group: GroupOrder, you: GroupMember | None) -> GroupOut:
    restaurant = db.get(Restaurant, group.restaurant_id)
    host = users.context_of(db, group.host_id)
    status = status_of(group)
    out = GroupOut(
        code=group.code, restaurant_id=restaurant.id, restaurant_name=restaurant.name,
        host_name=next(m.name for m in group.members if m.is_host), status=status, joined=len(group.members),
        version=group.version,
        unavailable_reason=catalog.unavailable_reason(host, restaurant) if status == "open" else None,
    )
    if not you:  # the link alone shows who is hosting and where from, nothing more
        return out
    out.you, out.is_host, out.budget = you.id, you.is_host, group.budget
    out.members = [_member_out(m) for m in group.members]
    out.total, out.eta_minutes = cart_service.totals(host, _merged(group))
    if group.order_id:
        order = db.get(Order, group.order_id)
        out.order_status, out.eta_minutes, out.total = orders.status_of(order), order.eta_minutes, order.total
        out.order_id = order.id if you.is_host else None
    return out


def create(db: Session, host: UserCtx, restaurant_id: str, name: str) -> GroupOut:
    restaurant = db.get(Restaurant, restaurant_id.strip().upper())
    if not restaurant:
        raise DomainError("restaurant_not_found", f"No restaurant with id {restaurant_id}.", status=404)
    if reason := catalog.unavailable_reason(host, restaurant):
        raise DomainError("restaurant_unavailable", reason)
    now = rules.utcnow()
    group = GroupOrder(code=secrets.token_urlsafe(9), host_id=host.id, restaurant_id=restaurant.id,
                       expires_at=now + timedelta(hours=OPEN_HOURS))
    group.members.append(GroupMember(id="gm_" + secrets.token_hex(8), name=name, is_host=True, diet=host.diet,
                                     allergens=host.allergens, joined_at=now))
    db.add(group)
    db.flush()
    return _out(db, group, group.members[0])


def open_groups(db: Session, host: UserCtx) -> list[GroupSummaryOut]:
    found = db.scalars(select(GroupOrder).where(
        GroupOrder.host_id == host.id, GroupOrder.order_id.is_(None), GroupOrder.cancelled_at.is_(None),
        GroupOrder.expires_at > rules.utcnow()).order_by(GroupOrder.expires_at.desc()).limit(10))
    return [GroupSummaryOut(code=g.code, restaurant_name=db.get(Restaurant, g.restaurant_id).name,
                            joined=len(g.members), total=cart_service.totals(host, _merged(g))[0]) for g in found]


def view(db: Session, code: str, user: UserCtx | None, member_token: str | None) -> GroupOut:
    group = _find(db, code)
    return _out(db, group, _who(group, user, member_token))


def join(db: Session, code: str, name: str, diet: str, allergens: list[str]) -> tuple[str, str]:
    """Returns (member_token, member_id). The token lets this friend change their own dishes here, nothing else."""
    group = _find(db, code, lock=True)
    _require_open(group)
    if len(group.members) >= MAX_MEMBERS:
        raise DomainError("group_full", f"A group order holds at most {MAX_MEMBERS} people.")
    token = auth.new_token()
    member = GroupMember(id="gm_" + secrets.token_hex(8), name=name, is_host=False, token_hash=auth.hash_token(token),
                         diet=diet, allergens=allergens, joined_at=rules.utcnow())
    group.members.append(member)
    return token, member.id


def menu(db: Session, code: str, user: UserCtx | None, member_token: str | None) -> list[DishOut]:
    group = _find(db, code)
    diet, allergens = _limits(db, group, _require_member(group, user, member_token))
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == group.restaurant_id).order_by(Dish.id))
    return [catalog.dish_out(d, diet, allergens) for d in dishes]


def set_item(db: Session, code: str, user: UserCtx | None, member_token: str | None, dish_id: str,
             quantity: int) -> GroupOut:
    """Set how many of one dish this person wants. 0 removes it."""
    group = _find(db, code, lock=True)
    member = _require_member(group, user, member_token)
    _require_open(group)
    dish_id = dish_id.strip().upper()
    current = next((i for i in member.items if i.dish_id == dish_id), None)
    if not 0 <= quantity <= MAX_EACH:
        raise DomainError("bad_quantity", f"Choose between 0 and {MAX_EACH} portions.", status=422)
    if quantity == 0:
        if current:
            member.items.remove(current)
    else:
        dish = db.get(Dish, dish_id)
        if not dish or dish.restaurant_id != group.restaurant_id:
            raise DomainError("dish_not_found", "That dish is not on this restaurant's menu.", status=404)
        if reason := catalog.unavailable_reason(users.context_of(db, group.host_id), dish.restaurant):
            raise DomainError("restaurant_unavailable", reason)
        if reason := rules.violation(dish, *_limits(db, group, member)):
            raise DomainError("dish_not_allowed", f"{dish.name} was not added: it {reason}.")
        others = sum(i.quantity for m in group.members if m is not member for i in m.items if i.dish_id == dish_id)
        if others + quantity > cart_service.MAX_QUANTITY:
            raise DomainError("bad_quantity", f"At most {cart_service.MAX_QUANTITY} of one dish per order.")
        if current:
            current.quantity = quantity
        else:
            member.items.append(GroupItem(dish_id=dish_id, quantity=quantity))
    group.version += 1
    db.flush()
    db.expire(member, ["items"])
    return _out(db, group, member)


def remove_member(db: Session, user: UserCtx, code: str, member_id: str) -> GroupOut:
    """The link can be forwarded to anyone, so the host can take a person and their dishes out."""
    group = _find(db, code, lock=True)
    _require_host(group, user)
    _require_open(group)
    member = next((m for m in group.members if m.id == member_id and not m.is_host), None)
    if member:
        group.members.remove(member)
        group.version += 1
        db.flush()
    return _out(db, group, _who(group, user, None))


def cancel(db: Session, user: UserCtx, code: str) -> None:
    group = _find(db, code, lock=True)
    _require_host(group, user)
    if not group.order_id:
        group.cancelled_at = group.cancelled_at or rules.utcnow()


def _check(db: Session, group: GroupOrder, host: UserCtx) -> tuple[list[tuple[Dish, int]], int, int, list[str]]:
    """Re-run every rule on everyone's dishes. Returns (lines, total, eta_minutes, allergies of those eating)."""
    restaurant = db.get(Restaurant, group.restaurant_id)
    if reason := catalog.unavailable_reason(host, restaurant):
        raise DomainError("restaurant_unavailable", reason)
    allergies: set[str] = set()
    for member in group.members:
        if not member.items:
            continue
        diet, allergens = _limits(db, group, member)
        allergies.update(allergens)
        for item in member.items:
            if reason := rules.violation(item.dish, diet, allergens):
                raise DomainError("dish_not_allowed", f"{member.name}'s {item.dish.name} cannot be ordered: "
                                  f"it {reason}.")
    lines = _merged(group)
    if not lines:
        raise DomainError("cart_empty", "Nobody has added a dish yet.")
    if any(quantity > cart_service.MAX_QUANTITY for _, quantity in lines):
        raise DomainError("bad_quantity", f"At most {cart_service.MAX_QUANTITY} of one dish per order.")
    total, eta = cart_service.totals(host, lines)
    return lines, total, eta, sorted(allergies)


def _yes_reasons(group: GroupOrder, host: UserCtx, total: int, allergies: list[str]) -> list[str]:
    """A group budget, if the host set one, takes the place of their own budget for this order."""
    if group.budget is None:
        return cart_service.second_yes_reasons(host, total, allergies)
    return cart_service.second_yes_reasons(replace(host, budget=group.budget), total, allergies, "the group budget")


def set_budget(db: Session, user: UserCtx, code: str, budget: int | None) -> GroupOut:
    """Going over is allowed, but it costs the host a second yes. None removes the group budget."""
    group = _find(db, code, lock=True)
    _require_host(group, user)
    _require_open(group)
    if budget != group.budget:
        group.budget = budget
        group.version += 1  # a yes given under the old budget no longer counts
        db.flush()
    return _out(db, group, _who(group, user, None))


def preview(db: Session, user: UserCtx, code: str) -> GroupPreviewOut:
    group = _find(db, code, lock=True)
    _require_host(group, user)
    _require_open(group)
    _, total, eta, allergies = _check(db, group, user)
    confirmation = Confirmation(
        id="cnf_" + secrets.token_urlsafe(16), user_id=user.id, cart_version=NOT_A_CART, total=total,
        expires_at=rules.utcnow() + timedelta(minutes=get_settings().confirmation_ttl_minutes),
    )
    db.add(confirmation)
    db.flush()
    db.add(GroupPreview(confirmation_id=confirmation.id, group_code=group.code, version=group.version))
    reasons = _yes_reasons(group, user, total, allergies)
    return GroupPreviewOut(
        confirmation_id=confirmation.id, expires_at=confirmation.expires_at, version=group.version,
        restaurant_name=db.get(Restaurant, group.restaurant_id).name,
        members=[_member_out(m) for m in group.members if m.items], total=total, eta_minutes=eta,
        budget=user.budget if group.budget is None else group.budget,
        delivery_address=user.address, requires_extra_confirmation=bool(reasons), extra_confirmation_reasons=reasons,
    )


def place(db: Session, user: UserCtx, code: str, confirmation_id: str, override_code: str | None) -> OrderOut:
    group = _find(db, code, lock=True)
    _require_host(group, user)
    confirmation = db.get(Confirmation, confirmation_id.strip(), populate_existing=True)
    seen = db.get(GroupPreview, confirmation_id.strip())
    if not confirmation or confirmation.user_id != user.id or not seen or seen.group_code != group.code:
        raise DomainError("invalid_confirmation", "Unknown confirmation id. Review the group order first.",
                          status=404)
    if confirmation.used_at or group.order_id:
        raise DomainError("confirmation_already_used", CLOSED["placed"], order_id=group.order_id)
    _require_open(group)
    if confirmation.expires_at <= rules.utcnow():
        raise DomainError("confirmation_expired", "The confirmation expired. Review the group order again.")
    changed = DomainError("group_changed", "Someone changed the group order since you reviewed it. Review it again.")
    if seen.version != group.version:
        raise changed
    lines, total, eta, allergies = _check(db, group, user)  # things may have changed since the preview
    if total != confirmation.total:
        raise changed
    orders.require_second_yes(db, confirmation, _yes_reasons(group, user, total, allergies), override_code)
    order = orders.record_order(db, user, confirmation, group.restaurant_id, total, eta, lines)
    group.order_id = order.id
    return orders.order_out(order)
