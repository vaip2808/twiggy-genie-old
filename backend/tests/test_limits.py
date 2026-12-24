from datetime import timedelta

import pytest

from app.models import RateLimit
from app.services import limits

LOGIN = {"email": "a@example.com", "password": "wrong password"}


def test_repeated_logins_are_slowed_down(client, clock):
    for _ in range(limits.LOGINS_PER_ACCOUNT):
        assert client.post("/api/auth/login", json=LOGIN).status_code == 401
    blocked = client.post("/api/auth/login", json=LOGIN)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_requests"
    wait = int(blocked.headers["retry-after"])
    # Another account still works, and so does this one after the wait.
    other = {**LOGIN, "email": "b@example.com"}
    assert client.post("/api/auth/login", json=other).status_code == 401
    clock.now += timedelta(seconds=wait)
    assert client.post("/api/auth/login", json=LOGIN).status_code == 401


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("LOGINS_PER_ADDRESS", "/api/auth/login"),
        ("EVAL_TOKENS_PER_ADDRESS", "/api/eval/token"),
    ],
)
def test_limits_per_address(client, monkeypatch, name, url):
    monkeypatch.setattr(limits, name, 3)
    codes = []
    for i in range(4):
        body = {**LOGIN, "email": f"u{i}@example.com"}
        if "eval" in url:
            body = {"diet": "veg", "allergens": [], "city": "Pune"}
        codes.append(client.post(url, json=body).status_code)
    assert codes[-1] == 429 and 429 not in codes[:-1]


def test_no_email_or_address_is_stored(client, db):
    before = {r.key for r in db.query(RateLimit)}  # other tests' rows
    client.post("/api/auth/login", json=LOGIN)
    rows = [r for r in db.query(RateLimit) if r.key not in before]
    assert len(rows) == 2
    assert all(len(r.key) == 64 and "example" not in r.key for r in rows)
