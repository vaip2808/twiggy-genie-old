"""When is a restaurant open?"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.models import Restaurant

_HOURS = re.compile(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)")


def parse_hours(open_hours: str) -> tuple[int, int]:
    """'18:00-02:00' -> (1080, 120), in minutes after midnight."""
    match = _HOURS.fullmatch(open_hours)
    if not match:
        raise ValueError(f"invalid open_hours: {open_hours!r}")
    h1, m1, h2, m2 = map(int, match.groups())
    opens, closes = h1 * 60 + m1, h2 * 60 + m2
    if opens == closes:
        raise ValueError(f"open_hours must not be empty: {open_hours!r}")
    return opens, closes


def within_hours(open_hours: str, now: datetime) -> bool:
    """Opening minute is included, closing minute is not."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(ZoneInfo(get_settings().app_timezone))
    minute = local.hour * 60 + local.minute
    opens, closes = parse_hours(open_hours)
    if opens < closes:
        return opens <= minute < closes
    return minute >= opens or minute < closes  # runs past midnight


def is_open_now(restaurant: Restaurant, now: datetime) -> bool:
    """The is_open flag always wins: a closed restaurant stays closed."""
    return restaurant.is_open and within_hours(restaurant.open_hours, now)
