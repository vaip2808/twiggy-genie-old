import hashlib
import secrets
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import Conflict, Unauthorized
from app.models import AuthToken, User
from app.schemas import EvalProfileIn, SignupIn
from app.services.dietary import normalise_allergens
from app.services.profile import resolve_location

_hasher = PasswordHasher()
# Checked when the email is unknown, so timing doesn't reveal who has an account.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _issue_token(db: Session, user: User, now: datetime, days: int) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            token_hash=_hash_token(token),
            user_id=user.id,
            expires_at=now + timedelta(days=days),
        )
    )
    return token


def signup(db: Session, data: SignupIn, now: datetime) -> str:
    lat, lng = resolve_location(data.city, data.lat, data.lng)
    user = User(
        email=data.email.lower(),
        password_hash=_hasher.hash(data.password),
        address=data.address,
        city=data.city,
        lat=lat,
        lng=lng,
        diet=data.diet,
        allergens=normalise_allergens(data.allergens),
        budget=data.budget,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if exc.orig.diag.constraint_name == "uq_users_email":
            raise Conflict("An account with this email already exists.") from None
        raise
    token = _issue_token(db, user, now, get_settings().session_token_days)
    db.commit()
    return token


def login(db: Session, email: str, password: str, now: datetime) -> str:
    user = db.scalar(select(User).where(User.email == email.lower()))
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except VerifyMismatchError:
        raise Unauthorized("Wrong email or password.") from None
    if user is None:
        raise Unauthorized("Wrong email or password.")
    token = _issue_token(db, user, now, get_settings().session_token_days)
    db.commit()
    return token


def create_eval_user(db: Session, profile: EvalProfileIn, now: datetime) -> str:
    """Always a brand-new user, so test runs never share state."""
    lat, lng = resolve_location(profile.city, None, None)
    user = User(
        address=f"{profile.city} city centre",
        city=profile.city,
        lat=lat,
        lng=lng,
        diet=profile.diet,
        allergens=normalise_allergens(profile.allergens),
        budget=profile.budget,
    )
    db.add(user)
    db.flush()
    token = _issue_token(db, user, now, get_settings().eval_token_days)
    db.commit()
    return token


def authenticate(db: Session, token: str, now: datetime) -> User:
    row = db.get(AuthToken, _hash_token(token))
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise Unauthorized("Invalid or expired token.")
    return row.user


def logout(db: Session, token: str, now: datetime) -> None:
    row = db.get(AuthToken, _hash_token(token))
    if row is not None and row.revoked_at is None:
        row.revoked_at = now
        db.commit()
