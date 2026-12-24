"""Rate limits, counted in the database so that every server copy shares them."""

import hashlib
import math
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import TooManyRequests
from app.models import RateLimit

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR

LOGINS_PER_ACCOUNT = 10  # per address and account, every 5 minutes
LOGINS_PER_ADDRESS = 50  # every 5 minutes
EVAL_TOKENS_PER_ADDRESS = 200  # per hour: enough for repeated eval runs


def hit(db: Session, key: str, limit: int, seconds: int, now: datetime) -> None:
    """Count one request. Commits, so that failed requests count too."""
    window_end = (int(now.timestamp()) // seconds + 1) * seconds
    expires_at = datetime.fromtimestamp(window_end, UTC)
    db.execute(delete(RateLimit).where(RateLimit.expires_at < now - timedelta(hours=1)))
    row = insert(RateLimit).values(
        # Hashed, so that no email or IP address is stored.
        key=hashlib.sha256(f"{key}:{seconds}".encode()).hexdigest(),
        expires_at=expires_at,
        count=1,
    )
    count = db.scalar(
        row.on_conflict_do_update(
            index_elements=["key", "expires_at"], set_={"count": RateLimit.count + 1}
        ).returning(RateLimit.count)
    )
    db.commit()
    if count > limit:
        wait = max(1, math.ceil((expires_at - now).total_seconds()))
        raise TooManyRequests(
            f"Too many requests. Try again in {wait} seconds.", retry_after=wait
        )


def check_login(db: Session, address: str, email: str, now: datetime) -> None:
    hit(db, f"login:{address}", LOGINS_PER_ADDRESS, 5 * MINUTE, now)
    account = f"login:{address}:{email.lower()}"
    hit(db, account, LOGINS_PER_ACCOUNT, 5 * MINUTE, now)


def check_eval_token(db: Session, address: str, now: datetime) -> None:
    hit(db, f"eval:{address}", EVAL_TOKENS_PER_ADDRESS, HOUR, now)


def check_chat(db: Session, user_id: uuid.UUID, now: datetime) -> None:
    settings = get_settings()
    hit(db, f"chat:{user_id}", settings.chat_per_minute, MINUTE, now)
    hit(db, f"chat:{user_id}", settings.chat_per_day, DAY, now)
    hit(db, "chat:everyone", settings.chat_total_per_day, DAY, now)
