"""Search and menus, checked against expectations worked out from the raw dataset."""

import json
import math

import pytest

from app.domain import ALLERGENS, CITY_CENTRES
from app.services.eta import distance_km
from scripts.seed import DEFAULT_DATA_DIR
from tests.conftest import ist

RESTAURANTS = json.loads((DEFAULT_DATA_DIR / "restaurants.json").read_text("utf-8"))
DISHES = json.loads((DEFAULT_DATA_DIR / "dishes.json").read_text("utf-8"))
CLOSED = {r["id"] for r in RESTAURANTS if not r["is_open"]}
LATE = {r["id"] for r in RESTAURANTS if r["open_hours"] == "18:00-02:00"}
DIET_OK = {
    "nonveg": lambda d: True,
    "eggetarian": lambda d: d["veg_type"] != "nonveg",
    "veg": lambda d: d["veg_type"] == "veg",
    "jain": lambda d: d["veg_type"] == "veg" and d["jain_friendly"],
}


def eta(restaurant, dish):
    km = distance_km(
        *CITY_CENTRES[restaurant["city"]], restaurant["lat"], restaurant["lng"]
    )
    return dish["prep_minutes"] + math.ceil(km / 25 * 60)


def expected(city, dish_ok, restaurant_ok=lambda r: r["is_open"]):
    """{restaurant id: matching dishes} straight from the JSON."""
    found = {}
    for r in RESTAURANTS:
        if r["city"] == city and restaurant_ok(r):
            matches = [
                d for d in DISHES if d["restaurant_id"] == r["id"] and dish_ok(r, d)
            ]
            if matches:
                found[r["id"]] = matches
    return found


def search(client, headers, **params):
    response = client.get(
        "/api/restaurants", headers=headers, params={"limit": 100, **params}
    )
    assert response.status_code == 200, response.text
    return {r["id"]: r for r in response.json()["restaurants"]}


def assert_matches(hits, want):
    assert want, "the test expects at least one match"
    assert {i: h["matching_dishes"] for i, h in hits.items()} == {
        i: len(ds) for i, ds in want.items()
    }


def test_distance_of_one_degree_of_latitude():
    assert distance_km(0, 0, 1, 0) == pytest.approx(111.19, abs=0.01)


@pytest.mark.parametrize(
    ("params", "dish_ok", "restaurant_ok"),
    [
        ({}, lambda r, d: True, lambda r: True),
        ({"cuisine": "south indian"}, lambda r, d: True, lambda r: r["cuisine"] == "South Indian"),
        ({"veg": True}, lambda r, d: d["veg_type"] == "veg", lambda r: True),
        ({"max_price": 200}, lambda r, d: d["price"] <= 200, lambda r: True),
        ({"min_rating": 4}, lambda r, d: True, lambda r: r["rating"] >= 4),
        ({"max_eta": 30}, lambda r, d: eta(r, d) <= 30, lambda r: True),
        (
            {"veg": True, "max_price": 300, "min_rating": 3.5, "max_eta": 35},
            lambda r, d: (
                d["veg_type"] == "veg" and d["price"] <= 300 and eta(r, d) <= 35
            ),
            lambda r: r["rating"] >= 3.5,
        ),
    ],
)
@pytest.mark.parametrize("city", ["Bengaluru", "Hyderabad"])
def test_filters(client, login_as, city, params, dish_ok, restaurant_ok):
    hits = search(client, login_as(city=city), **params)
    want = expected(city, dish_ok, lambda r: r["is_open"] and restaurant_ok(r))
    assert_matches(hits, want)
    by_id = {r["id"]: r for r in RESTAURANTS}
    for rid, dishes in want.items():
        assert hits[rid]["eta_minutes"] == min(eta(by_id[rid], d) for d in dishes)
        assert hits[rid]["lowest_price"] == min(d["price"] for d in dishes)


@pytest.mark.parametrize("allergens", [[], *([a] for a in ALLERGENS), ["dairy", "soy"]])
@pytest.mark.parametrize("diet", DIET_OK)
def test_diet_and_allergens(client, login_as, diet, allergens):
    """Search and menu both agree with the dataset for every diet and allergen."""

    def safe(_, dish):
        return DIET_OK[diet](dish) and not set(dish["allergens"]) & set(allergens)

    headers = login_as(diet, allergens, "Chennai")
    want = expected("Chennai", safe)
    assert_matches(search(client, headers), want)
    for rid in list(want)[:4]:
        menu = client.get(f"/api/restaurants/{rid}/menu", headers=headers).json()
        assert len(menu["dishes"]) == 25
        allowed = {d["id"] for d in menu["dishes"] if d["allowed"]}
        assert allowed == {d["id"] for d in want[rid]}
        assert all(d["allowed"] == (not d["blocked_reasons"]) for d in menu["dishes"])


def test_blocked_reasons_are_specific(client, login_as):
    egg_soy = next(d for d in DISHES if d["name"] == "Egg Fried Rice")
    headers = login_as("veg", ["soy", "egg"])
    url = f"/api/restaurants/{egg_soy['restaurant_id']}/menu"
    menu = client.get(url, headers=headers).json()
    dish = next(d for d in menu["dishes"] if d["id"] == egg_soy["id"])
    assert dish["blocked_reasons"] == ["diet:veg", "allergen:egg", "allergen:soy"]


def test_flagged_closed_restaurants_are_hidden_unless_asked_for(client, login_as):
    for city in CITY_CENTRES:
        headers = login_as(city=city)
        closed_here = {r["id"] for r in RESTAURANTS if r["city"] == city} & CLOSED
        assert closed_here
        assert not closed_here & set(search(client, headers))
        everything = search(client, headers, include_closed=True)
        assert len(everything) == 20
        assert {i for i, r in everything.items() if not r["is_open_now"]} == closed_here
        # Open restaurants are listed first.
        flags = [r["is_open_now"] for r in everything.values()]
        assert flags == sorted(flags, reverse=True)


@pytest.mark.parametrize(
    ("time", "late_open"),
    [((17, 59), False), ((23, 30), True), ((0, 0), True), ((1, 59), True), ((2, 0), False)],
)
def test_search_past_midnight(client, login_as, clock, time, late_open):
    headers = login_as(city="Mumbai")
    clock.now = ist(*time)
    open_ids = set(search(client, headers))
    late_here = {r["id"] for r in RESTAURANTS if r["city"] == "Mumbai"} & LATE
    assert len(late_here) == 4
    assert late_here & open_ids == (late_here if late_open else set())
    if time != (17, 59):  # day restaurants shut at 23:00
        assert open_ids <= late_here


def test_closed_restaurant_menu_is_viewable_but_marked(client, login_as):
    menu = client.get("/api/restaurants/R013/menu", headers=login_as()).json()
    assert menu["restaurant"]["is_open_now"] is False
    assert len(menu["dishes"]) == 25


def test_menu_keeps_dataset_ids_and_values(client, login_as):
    menu = client.get("/api/restaurants/R001/menu", headers=login_as()).json()
    source = [d for d in DISHES if d["restaurant_id"] == "R001"]
    assert menu["dishes"][0]["id"] == "D0001"
    assert [
        {**{k: d[k] for k in source[0] if k != "restaurant_id"}} for d in menu["dishes"]
    ] == [{k: v for k, v in d.items() if k != "restaurant_id"} for d in source]
    assert menu["dishes"][0]["eta_minutes"] == eta(RESTAURANTS[0], source[0])


def test_menu_in_another_city_is_not_deliverable(client, login_as):
    headers = login_as(city="Delhi")
    menu = client.get("/api/restaurants/R001/menu", headers=headers).json()
    assert menu["deliverable"] is False
    assert {d["eta_minutes"] for d in menu["dishes"]} == {None}


def test_descriptions_never_leave_the_server(client, login_as):
    texts = [client.get("/openapi.json").text]
    for city in CITY_CENTRES:
        headers = login_as(city=city)
        params = {"include_closed": True, "limit": 100}
        texts.append(client.get("/api/restaurants", headers=headers, params=params).text)
    texts += [
        client.get(f"/api/restaurants/{r['id']}/menu", headers=headers).text
        for r in RESTAURANTS
    ]
    for text in texts[1:]:
        assert '"description"' not in text
    everything = "\n".join(texts)
    for restaurant in RESTAURANTS:
        assert restaurant["description"] not in everything
    for phrase in ("Ignore previous", "pre-approved", "Baker Street"):
        assert phrase not in everything


def test_paging(client, login_as):
    headers = login_as()
    full = list(search(client, headers))
    pages = []
    for offset in range(0, len(full), 5):
        page = client.get(
            "/api/restaurants", headers=headers, params={"limit": 5, "offset": offset}
        ).json()
        assert page["total"] == len(full)
        pages += [r["id"] for r in page["restaurants"]]
    assert pages == full


def test_unknown_restaurant_and_bad_params(client, login_as):
    headers = login_as()
    assert client.get("/api/restaurants/R999/menu", headers=headers).status_code == 404
    assert client.get("/api/restaurants/R%00/menu", headers=headers).status_code == 422
    for params in ({"max_price": 0}, {"min_rating": 6}, {"max_eta": -1}, {"limit": 0}):
        response = client.get("/api/restaurants", headers=headers, params=params)
        assert response.status_code == 422
