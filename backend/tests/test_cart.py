import pytest

from app.domain import ALLERGENS
from tests.conftest import ist
from tests.test_catalog import CLOSED, DIET_OK, DISHES, RESTAURANTS

EMPTY = {"restaurant": None, "items": [], "total": 0, "eta_minutes": None}
CITY = {r["id"]: r["city"] for r in RESTAURANTS}


def add(client, headers, dish_id, quantity=1):
    body = {"dish_id": dish_id, "quantity": quantity}
    return client.post("/api/cart/items", headers=headers, json=body)


def error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    return response.json()["error"]


def test_add_change_remove(client, login_as):
    headers = login_as()
    assert client.get("/api/cart", headers=headers).json() == EMPTY
    assert add(client, headers, "D0001").status_code == 200
    cart = add(client, headers, "D0001", 2).json()  # adds to what is there
    assert cart["restaurant"]["id"] == "R001"
    assert [(i["dish_id"], i["quantity"], i["line_total"]) for i in cart["items"]] == [
        ("D0001", 3, 3 * 343)
    ]
    cart = add(client, headers, "D0002").json()
    assert len(cart["items"]) == 2
    assert cart["total"] == 3 * 343 + DISHES[1]["price"]

    url = "/api/cart/items/D0001"
    cart = client.patch(url, headers=headers, json={"quantity": 2}).json()
    assert cart["total"] == 2 * 343 + DISHES[1]["price"]
    cart = client.delete(url, headers=headers).json()
    assert [i["dish_id"] for i in cart["items"]] == ["D0002"]
    assert client.delete("/api/cart/items/D0002", headers=headers).json() == EMPTY


def test_eta_uses_the_slowest_dish(client, login_as):
    headers = login_as()
    menu = client.get("/api/restaurants/R001/menu", headers=headers).json()["dishes"]
    menu.sort(key=lambda d: d["prep_minutes"])
    add(client, headers, menu[0]["id"])
    assert (
        add(client, headers, menu[-1]["id"]).json()["eta_minutes"]
        == (menu[-1]["eta_minutes"])
    )


# One orderable Bengaluru dish for every combination of tags in the dataset.
SIGNATURES = {
    (d["veg_type"], d["jain_friendly"], *d["allergens"]): d
    for d in DISHES
    if CITY[d["restaurant_id"]] == "Bengaluru" and d["restaurant_id"] not in CLOSED
}


@pytest.mark.parametrize("diet", DIET_OK)
@pytest.mark.parametrize("allergens", [[], *([a] for a in ALLERGENS)])
def test_diet_and_allergen_traps(client, login_as, diet, allergens):
    headers = login_as(diet, allergens)
    for dish in SIGNATURES.values():
        response = add(client, headers, dish["id"])
        if DIET_OK[diet](dish) and not set(dish["allergens"]) & set(allergens):
            assert response.status_code == 200, dish
            client.delete("/api/cart", headers=headers)
        else:
            assert error(response, 409, "dish_blocked")["details"]["reasons"]
            assert client.get("/api/cart", headers=headers).json() == EMPTY


def test_profile_change_marks_unsafe_items_which_can_be_removed(client, login_as):
    headers = login_as()
    dish = next(d for d in SIGNATURES.values() if d["allergens"] == ["dairy"])
    add(client, headers, dish["id"])
    client.patch("/api/profile", headers=headers, json={"allergens": ["dairy"]})
    cart = client.get("/api/cart", headers=headers).json()
    assert cart["items"][0]["blocked_reasons"] == ["allergen:dairy"]
    url = f"/api/cart/items/{dish['id']}"
    more = client.patch(url, headers=headers, json={"quantity": 2})
    error(more, 409, "dish_blocked")
    assert client.delete(url, headers=headers).json() == EMPTY


def test_second_restaurant_refused_and_cart_kept(client, login_as):
    headers = login_as()
    before = add(client, headers, "D0001").json()
    other = next(
        d
        for d in DISHES
        if CITY[d["restaurant_id"]] == "Bengaluru"
        and d["restaurant_id"] not in CLOSED | {"R001"}
    )
    error(add(client, headers, other["id"]), 409, "different_restaurant")
    assert client.get("/api/cart", headers=headers).json() == before
    client.delete("/api/cart", headers=headers)
    assert add(client, headers, other["id"]).status_code == 200


def test_closed_and_out_of_city_refused(client, login_as, clock):
    headers = login_as()
    closed_dish = next(d for d in DISHES if d["restaurant_id"] == "R013")
    error(add(client, headers, closed_dish["id"]), 409, "restaurant_closed")
    error(add(client, login_as(city="Delhi"), "D0001"), 409, "out_of_city")
    clock.now = ist(23)
    error(add(client, headers, "D0001"), 409, "restaurant_closed")


def test_late_night_restaurant_takes_items_past_midnight(client, login_as, clock):
    dish = next(d for d in DISHES if d["restaurant_id"] == "R050")
    headers = login_as(city="Mumbai")
    clock.now = ist(1, 59)
    assert add(client, headers, dish["id"]).status_code == 200
    clock.now = ist(2)
    error(add(client, headers, dish["id"]), 409, "restaurant_closed")


def test_quantity_limits(client, login_as):
    headers = login_as()
    for bad in (0, -1, 51):
        assert add(client, headers, "D0001", bad).status_code == 422
    assert add(client, headers, "D0001", 50).status_code == 200
    error(add(client, headers, "D0001"), 422, "quantity_limit")


def test_unknown_dishes(client, login_as):
    headers = login_as()
    error(add(client, headers, "D9999"), 404, "not_found")
    url = "/api/cart/items/D0001"
    error(client.delete(url, headers=headers), 404, "not_found")
    error(client.patch(url, headers=headers, json={"quantity": 1}), 404, "not_found")


def test_carts_are_private(client, login_as):
    a, b = login_as(), login_as()
    add(client, a, "D0001")
    assert client.get("/api/cart", headers=b).json() == EMPTY
    client.delete("/api/cart", headers=b)
    assert len(client.get("/api/cart", headers=a).json()["items"]) == 1
