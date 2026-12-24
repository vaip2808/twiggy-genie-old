from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domain import CITY_CENTRES
from app.models import AuthToken, User

SIGNUP = {
    "email": "Asha@Example.com",
    "password": "correct horse",
    "city": "Pune",
    "diet": "veg",
    "address": "12 FC Road",
    "allergens": ["peanuts"],
    "budget": 400,
}


@pytest.fixture
def signup(client):
    def _signup(**changes):
        return client.post("/api/auth/signup", json={**SIGNUP, **changes})

    return _signup


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_signup_login_and_profile(client, signup):
    created = signup()
    assert created.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": "asha@example.com", "password": "correct horse"},
    )
    assert login.status_code == 200
    lat, lng = CITY_CENTRES["Pune"]
    for response in (created, login):
        assert client.get("/api/profile", headers=bearer(response)).json() == {
            "email": "asha@example.com",
            "address": "12 FC Road",
            "city": "Pune",
            "lat": lat,
            "lng": lng,
            "diet": "veg",
            "allergens": ["peanut"],
            "budget": 400,
        }


def test_secrets_are_stored_hashed(db, signup):
    token = signup().json()["token"]
    assert db.scalar(select(User.password_hash)).startswith("$argon2id$")
    assert token not in db.scalars(select(AuthToken.token_hash)).all()


def test_wrong_password_and_unknown_email_look_the_same(client, signup):
    signup()
    responses = [
        client.post("/api/auth/login", json={"email": email, "password": "nope nope"})
        for email in ("asha@example.com", "nobody@example.com")
    ]
    assert [r.status_code for r in responses] == [401, 401]
    assert responses[0].json() == responses[1].json()


def test_duplicate_email_ignores_case(signup):
    assert signup().status_code == 201
    assert signup(email="ASHA@example.com").status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "short"},
        {"email": "nope"},
        {"city": "Paris"},
        {"diet": "vegan"},
        {"budget": 0},
        {"allergens": ["mystery"]},
        {"lat": 18.5},
        {"lat": 0, "lng": 0},
        {"address": "a\x00b"},
    ],
)
def test_bad_signup_rejected(signup, changes):
    assert signup(**changes).status_code == 422


def test_diet_is_required(client):
    body = {k: v for k, v in SIGNUP.items() if k != "diet"}
    assert client.post("/api/auth/signup", json=body).status_code == 422


def test_validation_errors_do_not_echo_the_password(signup):
    assert "hunter2" not in signup(password="hunter2").text


@pytest.mark.parametrize(
    "path", ["/api/profile", "/api/restaurants", "/api/restaurants/R001/menu"]
)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nope"}])
def test_auth_is_required(client, path, headers):
    response = client.get(path, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_token_rejected(client, signup, clock):
    headers = bearer(signup())
    start = clock.now
    clock.now = start + timedelta(days=7, seconds=-1)
    assert client.get("/api/profile", headers=headers).status_code == 200
    clock.now = start + timedelta(days=7)
    assert client.get("/api/profile", headers=headers).status_code == 401


def test_logout_revokes_only_that_token(client, signup):
    first = bearer(signup())
    second = bearer(
        client.post(
            "/api/auth/login",
            json={"email": SIGNUP["email"], "password": SIGNUP["password"]},
        )
    )
    assert client.post("/api/auth/logout", headers=first).status_code == 204
    assert client.get("/api/profile", headers=first).status_code == 401
    assert client.get("/api/profile", headers=second).status_code == 200


def test_users_only_see_and_change_their_own_profile(client, signup):
    a, b = bearer(signup()), bearer(signup(email="b@example.com", diet="jain"))
    client.patch("/api/profile", headers=a, json={"budget": 999})
    profile_b = client.get("/api/profile", headers=b).json()
    assert (profile_b["email"], profile_b["diet"]) == ("b@example.com", "jain")
    assert profile_b["budget"] == 400


def test_patch_changes_only_sent_fields(client, signup):
    headers = bearer(signup())
    before = client.get("/api/profile", headers=headers).json()
    patch = {"allergens": ["Tree Nuts", "milk"], "budget": None}
    after = client.patch("/api/profile", headers=headers, json=patch).json()
    assert after == {**before, "allergens": ["dairy", "tree_nut"], "budget": None}


@pytest.mark.parametrize(
    "patch", [{"diet": None}, {"allergens": None}, {"city": None}, {"allergens": ["x"]}]
)
def test_bad_patch_rejected(client, signup, patch):
    headers = bearer(signup())
    assert client.patch("/api/profile", headers=headers, json=patch).status_code == 422
    profile = client.get("/api/profile", headers=headers).json()
    assert (profile["diet"], profile["allergens"]) == ("veg", ["peanut"])


def test_moving_city_drops_the_old_address_and_location(client, signup):
    headers = bearer(signup(lat=18.55, lng=73.9))
    moved = client.patch("/api/profile", headers=headers, json={"city": "Delhi"}).json()
    assert moved["address"] is None
    assert (moved["lat"], moved["lng"]) == CITY_CENTRES["Delhi"]
