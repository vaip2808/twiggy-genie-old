import pytest

BODY = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


def _profile(client, response):
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    return client.get("/api/profile", headers=headers).json()


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_contract(client, diet):
    response = client.post("/api/eval/token", json={**BODY, "diet": diet})
    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    assert isinstance(response.json()["token"], str)
    profile = _profile(client, response)
    assert {k: profile[k] for k in BODY} == {**BODY, "diet": diet}


def test_budget_is_optional(client):
    body = {k: v for k, v in BODY.items() if k != "budget"}
    response = client.post("/api/eval/token", json=body)
    assert response.status_code == 200
    assert _profile(client, response)["budget"] is None


def test_every_call_creates_a_separate_user(client):
    first, second = (client.post("/api/eval/token", json=BODY) for _ in range(2))
    assert first.json() != second.json()
    headers = {"Authorization": f"Bearer {first.json()['token']}"}
    client.patch("/api/profile", headers=headers, json={"budget": 1})
    assert _profile(client, second)["budget"] == 500


@pytest.mark.parametrize(
    "changes",
    [{"diet": "vegan"}, {"city": "Paris"}, {"allergens": ["mystery"]}, {"budget": -5}],
)
def test_bad_profile_rejected(client, changes):
    assert client.post("/api/eval/token", json={**BODY, **changes}).status_code == 422
