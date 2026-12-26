from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True), list[str]: ARRAY(String)}


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    # Untrusted text (some rows hold prompt injections). No API or MCP response ever includes it.
    description: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type in ('veg','egg','nonveg')"),
        CheckConstraint("spice_level between 0 and 5"),  # README says 1-5, the data has 0 too
        CheckConstraint("price > 0"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]]
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]
    restaurant: Mapped[Restaurant] = relationship(lazy="joined")


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    is_eval: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime]


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    diet: Mapped[str]
    allergens: Mapped[list[str]]
    city: Mapped[str]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    budget: Mapped[int | None]


class ApiToken(Base):
    __tablename__ = "api_tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)  # the token itself is never stored
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime]


class Cart(Base):
    """One cart per user, created with the user so there is always a row to lock."""

    __tablename__ = "carts"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    version: Mapped[int] = mapped_column(default=0)  # bumps on every change; confirmations pin it
    # Limits the user stated in conversation. They only ever tighten the profile.
    diet: Mapped[str | None]
    extra_allergens: Mapped[list[str]] = mapped_column(default=list)
    max_total: Mapped[int | None]
    max_eta_minutes: Mapped[int | None]
    max_sweet: Mapped[int | None]  # 0-3, see app/taste.py
    items: Mapped[list["CartItem"]] = relationship(cascade="all, delete-orphan", order_by="CartItem.dish_id")


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity between 1 and 50"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("carts.user_id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    dish: Mapped[Dish] = relationship(lazy="joined")


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    cart_version: Mapped[int]
    total: Mapped[int]
    expires_at: Mapped[datetime]
    override_code: Mapped[str | None]  # set when we refuse once and ask for a second yes
    used_at: Mapped[datetime | None]
    order_id: Mapped[str | None]


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    total: Mapped[int]
    eta_minutes: Mapped[int]
    address: Mapped[str]
    placed_at: Mapped[datetime]
    cancelled_at: Mapped[datetime | None]
    items: Mapped[list["OrderItem"]] = relationship(cascade="all, delete-orphan", order_by="OrderItem.dish_id")
    restaurant: Mapped[Restaurant] = relationship(lazy="joined")


class OrderItem(Base):
    """A snapshot: name and price are copied so history never changes under the user."""

    __tablename__ = "order_items"
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str]
    unit_price: Mapped[int]
    quantity: Mapped[int]


class ChatState(Base):
    """Genie's memory for one user: message history and the confirmation waiting for a yes."""

    __tablename__ = "chat_states"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    messages: Mapped[list] = mapped_column(JSON, default=list)
    pending: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class GroupOrder(Base):
    """A shared order: friends join with the link and add their own dishes; the host checks out."""

    __tablename__ = "group_orders"
    code: Mapped[str] = mapped_column(primary_key=True)  # the secret part of the shared link
    host_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    version: Mapped[int] = mapped_column(default=0)  # bumps when the food changes; the host's confirmation pins it
    expires_at: Mapped[datetime]
    budget: Mapped[int | None]  # set by the host for this order, in place of their own budget
    cancelled_at: Mapped[datetime | None]
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id"))
    members: Mapped[list["GroupMember"]] = relationship(cascade="all, delete-orphan",
                                                        order_by="GroupMember.joined_at")


class GroupMember(Base):
    __tablename__ = "group_members"
    id: Mapped[str] = mapped_column(primary_key=True)
    group_code: Mapped[str] = mapped_column(ForeignKey("group_orders.code"), index=True)
    name: Mapped[str]
    is_host: Mapped[bool]
    token_hash: Mapped[str | None] = mapped_column(unique=True)  # a friend's pass to this group only; no host token
    diet: Mapped[str]
    allergens: Mapped[list[str]]
    joined_at: Mapped[datetime]
    items: Mapped[list["GroupItem"]] = relationship(cascade="all, delete-orphan", order_by="GroupItem.dish_id")


class GroupItem(Base):
    __tablename__ = "group_items"
    __table_args__ = (CheckConstraint("quantity between 1 and 10"),)
    member_id: Mapped[str] = mapped_column(ForeignKey("group_members.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    dish: Mapped[Dish] = relationship(lazy="joined")


class GroupPreview(Base):
    """Ties a confirmation id to one group, as it was when the host looked at it."""

    __tablename__ = "group_previews"
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), primary_key=True)
    group_code: Mapped[str] = mapped_column(ForeignKey("group_orders.code"), index=True)
    version: Mapped[int]
