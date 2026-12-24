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
        (
            {"cuisine": "south indian"},
            lambda r, d: True,
            lambda r: r["cuisine"] == "South Indian",
        ),
        ({"veg": True}, lambda r, d: d["veg_type"] == "veg", lambda r: True),
        ({"max_price": 200}, lambda r, d: d["price"] <= 200, lambda r: True),
        (
            {"dish": "DOSAS masala"},  # any case, any order, plural
            lambda r, d: "Masala Dosa" in d["name"],
            lambda r: True,
        ),
        (
            {"dish": "dosa", "max_price": 300},
            lambda r, d: "Dosa" in d["name"] and d["price"] <= 300,
            lambda r: True,
        ),
        ({"min_spice": 4}, lambda r, d: d["spice_level"] >= 4, lambda r: True),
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
        best = sorted(dishes, key=lambda d: (-d["rating"], d["price"], d["id"]))[:3]
        assert [d["id"] for d in hits[rid]["top_dishes"]] == [d["id"] for d in best]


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
    [
        ((17, 59), False),
        ((23, 30), True),
        ((0, 0), True),
        ((1, 59), True),
        ((2, 0), False),
    ],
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
        texts.append(
            client.get("/api/restaurants", headers=headers, params=params).text
        )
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


@pytest.mark.parametrize("dish", ["%", "_", "", "  ", "\x00"])
def test_dish_search_needs_a_word(client, login_as, dish):
    """Database wildcards must not match everything."""
    params = {"dish": dish}
    response = client.get("/api/restaurants", headers=login_as(), params=params)
    if dish == "_":  # a word character, but no dish has one
        assert response.json()["total"] == 0
    else:
        assert response.status_code == 422


def test_every_restaurant_can_be_found_by_its_name(client, login_as):
    for city in CITY_CENTRES:
        headers = login_as(city=city)
        for r in (r for r in RESTAURANTS if r["city"] == city):
            params = {"restaurant": r["name"].lower(), "include_closed": True}
            assert r["id"] in search(client, headers, **params)
    assert search(client, headers, restaurant="Spice House 7") == {}


def test_search_says_when_matches_are_unsafe(client, login_as):
    """Otherwise an assistant would claim that nobody sells the dish."""

    def found(headers, **params):
        body = client.get("/api/restaurants", headers=headers, params=params).json()
        return body["total"], body["unsafe_restaurants"]

    soy = login_as(city="Mumbai", allergens=["soy"])
    total, unsafe = found(soy, cuisine="Chinese")
    assert total == 0 and unsafe > 0
    # Not sold in the city at all, or simply too expensive, is a different answer.
    assert found(login_as(city="Delhi"), dish="chicken biryani") == (0, 0)
    assert found(soy, cuisine="Chinese", max_price=1) == (0, 0)


def test_alternatives_are_real_safe_and_open(client, login_as):
    dishes = {d["id"]: d for d in DISHES}
    places = {r["id"]: r for r in RESTAURANTS}

    def offered(headers, **params):
        body = client.get("/api/restaurants", headers=headers, params=params).json()
        assert body["total"] == 0
        return body["alternatives"]

    for city in CITY_CENTRES:
        headers = login_as(city=city, diet="nonveg", allergens=["egg"])
        found = offered(headers, dish="egg fried rice")
        assert len(found) == 3
        for a in found:
            dish = dishes[a["dish_id"]]
            place = places[a["restaurant_id"]]
            assert (a["name"], a["price"]) == (dish["name"], dish["price"])
            assert dish["restaurant_id"] == place["id"]
            assert (place["city"], place["is_open"]) == (city, True)
            assert "egg" not in dish["allergens"]
    # The most similar dish comes first, and the price limit still counts.
    headers = login_as(city="Delhi", allergens=["egg"])
    assert "Fried Rice" in offered(headers, dish="egg fried rice")[0]["name"]
    cheap = offered(login_as(city="Mumbai"), dish="gulab jamun", max_price=150)
    assert cheap and all(a["price"] <= 150 for a in cheap)


def test_alternatives_only_when_nothing_matched(client, login_as):
    params = {"dish": "chicken biryani"}
    headers = login_as(city="Mumbai", diet="nonveg")
    body = client.get("/api/restaurants", headers=headers, params=params).json()
    assert body["total"] > 0 and body["alternatives"] == []


def test_dish_search_finds_every_dish_by_its_own_name(client, login_as):
    headers = login_as(city="Chennai")
    open_here = {
        r["id"] for r in RESTAURANTS if r["city"] == "Chennai" and r["is_open"]
    }
    names = {d["name"] for d in DISHES if d["restaurant_id"] in open_here}
    for name in names:
        want = {
            d["restaurant_id"]
            for d in DISHES
            if d["restaurant_id"] in open_here and d["name"] == name
        }
        assert want <= set(search(client, headers, dish=name)), name


def test_dish_search_hides_unsafe_dishes(client, login_as):
    safe, allergic = (
        login_as(city="Chennai"),
        login_as("nonveg", ["shellfish"], "Chennai"),
    )
    assert search(client, safe, dish="prawn curry")
    assert search(client, allergic, dish="prawn curry") == {}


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
