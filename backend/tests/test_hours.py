from datetime import datetime

import pytest

from app.models import Restaurant
from app.services.hours import is_open_now, parse_hours, within_hours
from tests.conftest import ist

LATE = "18:00-02:00"
DAY = "10:00-23:00"


@pytest.mark.parametrize(
    ("hours", "at", "expected"),
    [
        (LATE, (17, 59), False),
        (LATE, (18, 0), True),
        (LATE, (23, 59), True),
        (LATE, (0, 0), True),
        (LATE, (1, 59), True),
        (LATE, (2, 0), False),
        (LATE, (12, 0), False),
        (DAY, (9, 59), False),
        (DAY, (10, 0), True),
        (DAY, (22, 59), True),
        (DAY, (23, 0), False),
        (DAY, (0, 30), False),
    ],
)
def test_opening_hours(hours, at, expected):
    # ist() returns UTC, so this also covers a server running in UTC.
    assert within_hours(hours, ist(*at)) is expected


@pytest.mark.parametrize("hours", [LATE, DAY])
def test_is_open_false_always_wins(hours):
    closed = Restaurant(is_open=False, open_hours=hours)
    assert not is_open_now(closed, ist(20))
    assert is_open_now(Restaurant(is_open=True, open_hours=hours), ist(20))


@pytest.mark.parametrize(
    "bad", ["", "10-23", "25:00-02:00", "10:00-10:00", "10:00-24:00"]
)
def test_bad_hours_rejected(bad):
    with pytest.raises(ValueError):
        parse_hours(bad)


def test_naive_time_rejected():
    with pytest.raises(ValueError):
        within_hours(DAY, datetime(2026, 1, 15, 12))
