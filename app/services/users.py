import secrets
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import auth, rules
from app.config import get_settings
from app.errors import DomainError
from app.models import ApiToken, Cart, ChatState, Profile, Restaurant, User
from app.schemas import ProfileIn, ProfileOut


@dataclass(frozen=True)
class UserCtx:
    """The signed-in user. Built only from a verified token, never from request arguments."""

    id: str
    is_eval: bool
    diet: str
    allergens: list[str]
    city: str
    address: str
    lat: float
    lng: float
    budget: int | None


def _location(db: Session, profile: ProfileIn) -> tuple[str, float, float]:
    """No geocoder: without coordinates we deliver to the centre of the city's restaurants."""
    address = profile.address or f"Central {profile.city}"
    if profile.lat is not None and profile.lng is not None:
        return address, profile.lat, profile.lng
    lat, lng = db.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(Restaurant.city == profile.city)
    ).one()
    return address, lat, lng


def issue_token(db: Session, user_id: str) -> str:
    token = auth.new_token()
    expires = rules.utcnow() + timedelta(days=get_settings().token_ttl_days)
    db.add(ApiToken(token_hash=auth.hash_token(token), user_id=user_id, expires_at=expires))
    return token


def create_user(db: Session, profile: ProfileIn, *, email: str | None = None,
                password: str | None = None, is_eval: bool = False) -> str:
    """Create a user with profile and empty cart; return a bearer token."""
    if email and db.scalar(select(User.id).where(User.email == email)):
        raise DomainError("email_taken", "An account with this email already exists.")
    user = User(id="usr_" + secrets.token_hex(8), email=email, is_eval=is_eval, created_at=rules.utcnow(),
                password_hash=auth.hash_password(password) if password else None)
    db.add(user)
    try:
        db.flush()  # the rows below reference it
    except IntegrityError as error:  # the same email signed up a moment ago
        raise DomainError("email_taken", "An account with this email already exists.") from error
    address, lat, lng = _location(db, profile)
    db.add(Profile(user_id=user.id, diet=profile.diet, allergens=profile.allergens, city=profile.city,
                   address=address, lat=lat, lng=lng, budget=profile.budget))
    db.add(Cart(user_id=user.id, extra_allergens=[]))
    db.add(ChatState(user_id=user.id, messages=[]))
    return issue_token(db, user.id)


def login(db: Session, email: str, password: str) -> str:
    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.password_hash or not auth.verify_password(user.password_hash, password):
        raise DomainError("bad_credentials", "Wrong email or password.", status=401)
    return issue_token(db, user.id)


def revoke_token(db: Session, token: str) -> None:
    db.execute(delete(ApiToken).where(ApiToken.token_hash == auth.hash_token(token)))


def authenticate(db: Session, token: str | None) -> UserCtx | None:
    if not token:
        return None
    row = db.execute(
        select(User, Profile)
        .join(ApiToken, ApiToken.user_id == User.id)
        .join(Profile, Profile.user_id == User.id)
        .where(ApiToken.token_hash == auth.hash_token(token), ApiToken.expires_at > rules.utcnow())
    ).first()
    return _context(*row) if row else None


def _context(user: User, p: Profile) -> UserCtx:
    return UserCtx(user.id, user.is_eval, p.diet, list(p.allergens), p.city, p.address, p.lat, p.lng, p.budget)


def context_of(db: Session, user_id: str) -> UserCtx:
    """For work done on someone's behalf without their token, such as a friend adding to the host's group order."""
    return _context(db.get(User, user_id), db.get(Profile, user_id))


def update_profile(db: Session, user_id: str, profile: ProfileIn) -> ProfileOut:
    row = db.get(Profile, user_id)
    row.diet, row.allergens, row.budget = profile.diet, profile.allergens, profile.budget
    row.city = profile.city
    row.address, row.lat, row.lng = _location(db, profile)
    db.get(Cart, user_id).version += 1  # any pending confirmation was for the old profile
    return ProfileOut.model_validate(row, from_attributes=True)
