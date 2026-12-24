from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Confirmation, User


def lock_user(db: Session, user: User) -> None:
    """Hold this user's row until commit, and reload it.

    Every change to a profile, cart or order takes this lock first, so two
    requests from the same user can't interleave.
    """
    db.execute(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def cancel_open_confirmations(db: Session, user: User) -> None:
    db.execute(
        update(Confirmation)
        .where(
            Confirmation.user_id == user.id,
            Confirmation.used_at.is_(None),
            Confirmation.cancelled.is_(False),
        )
        .values(cancelled=True)
    )
