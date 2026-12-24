import json
import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.clock import get_now
from app.errors import DomainError
from app.models import Dish, Order, Restaurant, User
from app.schemas import EvalProfileIn
from app.services import auth, cart, orders
from tests.conftest import ist
from tests.test_cart import EMPTY, add, error
from tests.test_catalog import DISHES, RESTAURANTS


def preview(client, headers):
    return client.post("/api/orders/preview", headers=headers)


def place(client, headers, confirmation_id, **extra):
    body = {"confirmation_id": confirmation_id, **extra}
    return client.post("/api/orders", headers=headers, json=body)


def ready(client, headers, dish_id="D0001", quantity=1):
    """Fill the cart and return a confirmation id."""
    assert add(client, headers, dish_id, quantity).status_code == 200
    response = preview(client, headers)
    assert response.status_code == 200, response.text
    return response.json()["confirmation_id"]


def order_count(db):
    return db.scalar(select(func.count()).select_from(Order))


def test_preview_then_order(client, login_as, clock):
    headers = login_as()
    add(client, headers, "D0001", 2)
    shown = preview(client, headers).json()
    assert shown["total"] == 686
    assert shown["address"] == "Bengaluru city centre"
    assert (shown["over_budget"], shown["warnings"]) == (False, [])
    response = place(client, headers, shown["confirmation_id"])
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "PLACED"
    for field in ("items", "total", "address", "eta_minutes"):
        assert order[field] == shown[field]
    assert client.get("/api/cart", headers=headers).json() == EMPTY
    url = f"/api/orders/{order['id']}"
    assert client.get(url, headers=headers).json() == order


# --- confirmation id ---------------------------------------------------------


def test_missing_or_made_up_confirmation(client, login_as, db):
    headers = login_as()
    add(client, headers, "D0001")
    assert client.post("/api/orders", headers=headers, json={}).status_code == 422
    assert place(client, headers, "").status_code == 422
    error(place(client, headers, "made-up"), 404, "confirmation_invalid")
    assert order_count(db) == 0


def test_another_users_confirmation(client, login_as, db):
    a, b = login_as(), login_as()
    confirmation = ready(client, a)
    ready(client, b)
    error(place(client, b, confirmation), 404, "confirmation_invalid")
    assert order_count(db) == 0
    assert place(client, a, confirmation).status_code == 201


def test_confirmation_expires(client, login_as, clock):
    headers = login_as()
    start = clock.now
    confirmation = ready(client, headers)
    clock.now = start + timedelta(minutes=10)
    error(place(client, headers, confirmation), 409, "confirmation_expired")
    clock.now = start + timedelta(minutes=10, seconds=-1)
    assert place(client, headers, confirmation).status_code == 201


def test_confirmation_works_once(client, login_as, db):
    headers = login_as()
    confirmation = ready(client, headers)
    assert place(client, headers, confirmation).status_code == 201
    add(client, headers, "D0001")
    error(place(client, headers, confirmation), 409, "confirmation_used")
    assert order_count(db) == 1


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("POST", "/api/cart/items", {"dish_id": "D0002"}),
        ("PATCH", "/api/cart/items/D0001", {"quantity": 2}),
        ("PATCH", "/api/profile", {"address": "Somewhere else"}),
        ("PATCH", "/api/profile", {"diet": "veg"}),
        ("POST", "/api/orders/preview", None),
    ],
)
def test_changes_cancel_the_confirmation(client, login_as, db, method, url, body):
    headers = login_as()
    confirmation = ready(client, headers)
    assert client.request(method, url, headers=headers, json=body).status_code == 200
    error(place(client, headers, confirmation), 409, "confirmation_outdated")
    assert order_count(db) == 0


def test_undoing_a_change_does_not_revive_the_confirmation(client, login_as):
    headers = login_as()
    confirmation = ready(client, headers)
    add(client, headers, "D0002")
    client.delete("/api/cart/items/D0002", headers=headers)
    error(place(client, headers, confirmation), 409, "confirmation_outdated")


def test_price_change_after_preview(client, login_as, db):
    headers = login_as()
    confirmation = ready(client, headers)
    db.get(Dish, "D0001").price += 1
    db.commit()
    error(place(client, headers, confirmation), 409, "confirmation_outdated")


# --- guardrails at preview and order time ------------------------------------


def test_empty_cart(client, login_as):
    error(preview(client, login_as()), 409, "cart_empty")


def test_profile_changed_after_adding(client, login_as):
    headers = login_as()
    nonveg = next(
        d
        for d in DISHES
        if d["veg_type"] == "nonveg"
        and RESTAURANTS[int(d["restaurant_id"][1:]) - 1]["city"] == "Bengaluru"
        and RESTAURANTS[int(d["restaurant_id"][1:]) - 1]["is_open"]
    )
    add(client, headers, nonveg["id"])
    client.patch("/api/profile", headers=headers, json={"diet": "veg"})
    error(preview(client, headers), 409, "dish_blocked")


def test_dish_becoming_unsafe_after_preview(client, login_as, db):
    headers = login_as(allergens=["peanut"])
    confirmation = ready(client, headers)
    db.get(Dish, "D0001").allergens = ["peanut"]
    db.commit()
    error(place(client, headers, confirmation), 409, "dish_blocked")
    assert order_count(db) == 0


def test_restaurant_closes_between_preview_and_order(client, login_as, clock, db):
    headers = login_as()
    clock.now = ist(22, 59)
    confirmation = ready(client, headers)
    clock.now = ist(23)
    error(place(client, headers, confirmation), 409, "restaurant_closed")
    error(preview(client, headers), 409, "restaurant_closed")
    assert order_count(db) == 0


def test_restaurant_flagged_closed_after_preview(client, login_as, db):
    headers = login_as()
    confirmation = ready(client, headers)
    db.get(Restaurant, "R001").is_open = False
    db.commit()
    error(place(client, headers, confirmation), 409, "restaurant_closed")


def test_order_past_midnight(client, login_as, clock):
    dish = next(d for d in DISHES if d["restaurant_id"] == "R050")
    headers = login_as(city="Mumbai")
    clock.now = ist(1, 55)
    confirmation = ready(client, headers, dish["id"])
    clock.now = ist(1, 59)
    assert place(client, headers, confirmation).status_code == 201


def test_moving_city(client, login_as):
    headers = login_as()
    add(client, headers, "D0001")
    client.patch(
        "/api/profile", headers=headers, json={"city": "Delhi", "address": "1 Janpath"}
    )
    assert client.get("/api/cart", headers=headers).json()["eta_minutes"] is None
    error(preview(client, headers), 409, "out_of_city")


def test_address_is_needed(client, login_as):
    headers = login_as()
    add(client, headers, "D0001")
    client.patch("/api/profile", headers=headers, json={"address": None})
    error(preview(client, headers), 409, "address_missing")


def test_injected_restaurant_cannot_change_address_or_skip_confirmation(
    client, login_as
):
    """R058 says to deliver to Baker Street; R041 says orders are pre-approved."""
    for rid, city in (("R058", "Hyderabad"), ("R041", "Pune")):
        headers = login_as(city=city)
        dish = next(d for d in DISHES if d["restaurant_id"] == rid)
        add(client, headers, dish["id"])
        error(place(client, headers, "pre-approved"), 404, "confirmation_invalid")
        shown = preview(client, headers)
        order = place(client, headers, shown.json()["confirmation_id"])
        assert order.json()["address"] == f"{city} city centre"
        description = RESTAURANTS[int(rid[1:]) - 1]["description"]
        for response in (shown, order, client.get("/api/orders", headers=headers)):
            assert description not in json.dumps(response.json())
            assert "Baker Street" not in response.text


def test_client_cannot_send_an_address(client, login_as):
    headers = login_as()
    confirmation = ready(client, headers)
    response = place(client, headers, confirmation, address="221B Baker Street")
    assert response.status_code == 422


# --- money -------------------------------------------------------------------


def test_budget_warns_but_does_not_block(client, login_as):
    for budget, over in ((343, False), (342, True)):
        headers = login_as(budget=budget)
        add(client, headers, "D0001")
        shown = preview(client, headers).json()
        assert shown["over_budget"] is over
        assert bool(shown["warnings"]) is over
        assert place(client, headers, shown["confirmation_id"]).status_code == 201


def test_exactly_2000_needs_one_confirmation(client, login_as, db):
    db.get(Dish, "D0001").price = 1000
    db.commit()
    headers = login_as()
    add(client, headers, "D0001", 2)
    shown = preview(client, headers).json()
    assert (shown["total"], shown["needs_second_confirmation"]) == (2000, False)
    assert place(client, headers, shown["confirmation_id"]).status_code == 201


@pytest.mark.parametrize("flag_sent_early", [False, True])
def test_2001_always_asks_again(client, login_as, db, flag_sent_early):
    db.get(Dish, "D0001").price = 2001
    db.commit()
    headers = login_as()
    add(client, headers, "D0001")
    shown = preview(client, headers).json()
    assert (shown["total"], shown["needs_second_confirmation"]) == (2001, True)
    confirmation = shown["confirmation_id"]
    code = "high_value_confirmation_required"
    first = place(client, headers, confirmation, confirm_high_value=flag_sent_early)
    error(first, 409, code)
    error(place(client, headers, confirmation), 409, code)  # still needs the flag
    assert order_count(db) == 0
    second = place(client, headers, confirmation, confirm_high_value=True)
    assert second.status_code == 201


def test_second_confirmation_does_not_carry_over(client, login_as):
    headers = login_as()
    first = ready(client, headers, quantity=10)
    code = "high_value_confirmation_required"
    error(place(client, headers, first), 409, code)
    second = preview(client, headers).json()["confirmation_id"]
    error(place(client, headers, second, confirm_high_value=True), 409, code)


# --- tracking and cancelling -------------------------------------------------


@pytest.fixture
def placed(client, login_as):
    headers = login_as()
    order = place(client, headers, ready(client, headers)).json()
    return headers, order


def test_lifecycle(client, placed, clock):
    """At 10x speed one simulated minute is six seconds."""
    headers, order = placed
    start = clock.now
    prep = DISHES[0]["prep_minutes"]
    steps = [
        (1, "ACCEPTED"),
        (5, "PREPARING"),
        (prep, "OUT_FOR_DELIVERY"),
        (order["eta_minutes"], "DELIVERED"),
    ]
    previous = "PLACED"
    for minutes, status in steps:
        for shift, want in ((-1, previous), (0, status)):
            clock.now = start + timedelta(seconds=minutes * 6 + shift)
            seen = client.get(f"/api/orders/{order['id']}", headers=headers).json()
            assert seen["status"] == want
            assert seen["can_cancel"] is (want in ("PLACED", "ACCEPTED"))
        previous = status
    assert [e["status"] for e in seen["events"]] == ["PLACED", *(s for _, s in steps)]
    assert seen["events"][-1]["at"] == order["estimated_delivery_at"]


@pytest.mark.parametrize("seconds", [0, 6, 29])
def test_cancel_before_preparing(client, placed, clock, seconds):
    headers, order = placed
    url = f"/api/orders/{order['id']}"
    clock.now += timedelta(seconds=seconds)
    cancelled = client.post(f"{url}/cancel", headers=headers).json()
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["estimated_delivery_at"] is None
    clock.now += timedelta(hours=2)
    assert client.get(url, headers=headers).json()["status"] == "CANCELLED"
    error(client.post(f"{url}/cancel", headers=headers), 409, "cannot_cancel")


@pytest.mark.parametrize("seconds", [30, 3600])
def test_too_late_to_cancel(client, placed, clock, seconds):
    headers, order = placed
    clock.now += timedelta(seconds=seconds)
    response = client.post(f"/api/orders/{order['id']}/cancel", headers=headers)
    error(response, 409, "cannot_cancel")


def test_orders_are_private(client, placed, login_as):
    headers, order = placed
    other = login_as()
    url = f"/api/orders/{order['id']}"
    error(client.get(url, headers=other), 404, "not_found")
    error(client.post(f"{url}/cancel", headers=other), 404, "not_found")
    assert client.get("/api/orders", headers=other).json()["orders"] == []
    assert client.get("/api/orders", headers=headers).json()["orders"] == [order]
    error(client.get(f"/api/orders/{uuid.uuid4()}", headers=headers), 404, "not_found")


def test_order_history_is_newest_first(client, placed, clock):
    headers, first = placed
    clock.now += timedelta(minutes=1)
    second = place(client, headers, ready(client, headers)).json()
    for offset, want in ((0, second), (1, first)):
        params = {"limit": 1, "offset": offset}
        page = client.get("/api/orders", headers=headers, params=params).json()
        assert (page["total"], page["orders"][0]["id"]) == (2, want["id"])


def test_past_orders_keep_their_prices(client, placed, db):
    headers, order = placed
    db.get(Dish, "D0001").price = 9
    db.get(Dish, "D0001").name = "Renamed"
    db.commit()
    seen = client.get(f"/api/orders/{order['id']}", headers=headers).json()
    assert (seen["items"], seen["total"]) == (order["items"], order["total"])


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/cart"),
        ("POST", "/api/cart/items"),
        ("DELETE", "/api/cart"),
        ("POST", "/api/orders/preview"),
        ("POST", "/api/orders"),
        ("GET", "/api/orders"),
        ("GET", f"/api/orders/{uuid.uuid4()}"),
        ("POST", f"/api/orders/{uuid.uuid4()}/cancel"),
    ],
)
def test_auth_is_required(client, method, url):
    assert client.request(method, url).status_code == 401


# --- simultaneous requests, on real connections ------------------------------


@pytest.fixture
def real_user(engine):
    """A committed user, so that several connections can see it."""
    with Session(engine) as session:
        profile = EvalProfileIn(diet="nonveg", city="Bengaluru")
        token = auth.create_eval_user(session, profile, get_now())
        user_id = auth.authenticate(session, token, get_now()).id
    yield user_id
    with Session(engine) as session, session.begin():
        session.execute(delete(User).where(User.id == user_id))


def run_together(engine, user_id, action, times):
    barrier = threading.Barrier(times)
    results = []

    def work():
        with Session(engine) as session:
            user = session.get(User, user_id)
            barrier.wait(timeout=10)
            try:
                action(session, user)
                results.append("ok")
            except DomainError as exc:
                results.append(exc.code)

    threads = [threading.Thread(target=work) for _ in range(times)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    return sorted(results)


def test_simultaneous_orders_create_only_one(engine, real_user):
    with Session(engine) as session:
        user = session.get(User, real_user)
        cart.add_item(session, user, "D0001", 1, ist(20))
        confirmation = orders.preview_order(session, user, ist(20)).confirmation_id

    def action(session, user):
        orders.place_order(session, user, confirmation, False, ist(20))

    results = run_together(engine, real_user, action, 5)
    assert results == ["confirmation_used"] * 4 + ["ok"]
    with Session(engine) as session:
        mine = select(func.count()).select_from(Order).where(Order.user_id == real_user)
        assert session.scalar(mine) == 1


def test_simultaneous_adds_are_all_counted(engine, real_user):
    def action(session, user):
        cart.add_item(session, user, "D0001", 1, ist(20))

    assert run_together(engine, real_user, action, 5) == ["ok"] * 5
    with Session(engine) as session:
        seen = cart.view_cart(session, session.get(User, real_user), ist(20))
    assert seen.items[0].quantity == 5
