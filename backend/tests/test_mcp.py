"""The MCP server over real HTTP, driven by the official MCP client."""

import asyncio
import json
import threading
from datetime import timedelta

import httpx
import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Order
from app.services import auth
from tests.conftest import ist
from tests.test_catalog import DISHES, RESTAURANTS

REQUIRED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def with_client(server, token, action):
    """Run `await action(call, client)` in one MCP session."""

    async def main():
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx2.AsyncClient(headers=headers, timeout=20) as http:
            transport = streamable_http_client(server.url, http_client=http)
            async with Client(transport) as client:

                async def call(tool, **arguments):
                    result = await client.call_tool(tool, arguments)
                    text = result.content[0].text
                    if result.is_error:
                        return text
                    # Clients may read either form, so they must agree.
                    assert json.loads(text) == result.structured_content
                    return result.structured_content

                return await action(call, client)

    return asyncio.run(main())


def order_count(engine):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Order))


def test_tools_and_schemas(server, token_for):
    async def action(call, client):
        return (await client.list_tools()).tools, client.instructions

    tools, instructions = with_client(server, token_for(), action)
    by_name = {t.name: t for t in tools}
    assert set(by_name) == REQUIRED | {"update_cart_item"}
    for tool in tools:
        assert tool.description
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema["additionalProperties"] is False
        assert tool.output_schema["properties"]
        # Nothing may let the caller choose the user or the address.
        assert not {"user_id", "address", "token", "ctx"} & set(
            tool.input_schema.get("properties", {})
        )
    assert by_name["place_order"].input_schema["required"] == ["confirmation_id"]
    read_only = {n for n, t in by_name.items() if t.annotations.read_only_hint}
    assert read_only == {"search_restaurants", "get_menu", "view_cart", "track_order"}
    assert "yes" in instructions


def test_full_order(server, token_for):
    async def action(call, _):
        found = await call("search_restaurants", max_price=300, min_spice=3, max_eta=30)
        dish = found["restaurants"][0]["top_dishes"][0]
        assert dish["price"] <= 300 and dish["spice_level"] >= 3
        assert dish["eta_minutes"] <= 30
        menu = await call("get_menu", restaurant_id=found["restaurants"][0]["id"])
        assert next(d for d in menu["dishes"] if d["id"] == dish["id"])["allowed"]

        await call("add_to_cart", dish_id=dish["id"])
        cart = await call("update_cart_item", dish_id=dish["id"], quantity=2)
        assert cart["total"] == 2 * dish["price"]
        assert await call("view_cart") == cart
        preview = await call("preview_order")
        order = await call("place_order", confirmation_id=preview["confirmation_id"])
        assert (order["status"], order["total"]) == ("PLACED", cart["total"])
        assert (await call("view_cart"))["items"] == []

        server.now += timedelta(seconds=6)
        assert (await call("track_order"))["status"] == "ACCEPTED"
        cancelled = await call("cancel_order", order_id=order["id"])
        assert cancelled["status"] == "CANCELLED"
        assert await call("track_order", order_id=order["id"]) == cancelled

    with_client(server, token_for("veg", ["peanut"]), action)


def test_unknown_arguments_are_refused(server, token_for):
    """A misspelt filter must not look as if it was applied."""

    async def action(call, _):
        assert "max_prce" in await call("search_restaurants", max_prce=300)
        await call("add_to_cart", dish_id="D0001")
        preview = await call("preview_order")
        refused = await call(
            "place_order",
            confirmation_id=preview["confirmation_id"],
            address="221B Baker Street",
        )
        assert isinstance(refused, str) and "address" in refused
        assert len((await call("view_cart"))["items"]) == 1

    with_client(server, token_for(), action)


def test_find_a_dish_by_name(server, token_for):
    async def action(call, _):
        found = await call("search_restaurants", dish="paneer biryanis")
        names = [d["name"] for r in found["restaurants"] for d in r["top_dishes"]]
        assert names and all("Paneer Biryani" in n for n in names)

    with_client(server, token_for("veg", city="Mumbai"), action)


def test_swap_a_dish(server, token_for):
    async def action(call, _):
        await call("add_to_cart", dish_id="D0001")
        assert (await call("update_cart_item", dish_id="D0001", quantity=0))[
            "items"
        ] == []
        swapped = await call("add_to_cart", dish_id="D0002")
        assert [i["dish_id"] for i in swapped["items"]] == ["D0002"]

    with_client(server, token_for(), action)


# --- login -------------------------------------------------------------------


def post(server, headers):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"Accept": "application/json, text/event-stream"}
    return httpx.post(server.url, headers={**accept, **headers}, json=body)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer made-up"},
        {"Authorization": "Basic abc"},
    ],
)
def test_bad_tokens(server, token_for, headers):
    response = post(server, headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_expired_and_revoked_tokens(engine, server, token_for):
    expired, revoked = token_for(), token_for()
    for token in (expired, revoked):
        assert post(server, {"Authorization": f"Bearer {token}"}).status_code == 200
    with Session(engine) as session:
        auth.logout(session, revoked, server.now)
    assert post(server, {"Authorization": f"Bearer {revoked}"}).status_code == 401
    server.now += timedelta(days=30)
    assert post(server, {"Authorization": f"Bearer {expired}"}).status_code == 401


@pytest.mark.parametrize(
    ("header", "value", "status"),
    [("Host", "evil.example", 421), ("Origin", "https://evil.example", 403)],
)
def test_unknown_hosts_and_origins(server, token_for, header, value, status):
    headers = {"Authorization": f"Bearer {token_for()}", header: value}
    assert post(server, headers).status_code == status


def test_many_users_at_once_stay_separate(server, token_for):
    tokens = [token_for() for _ in range(6)]
    seen = {}

    def work(quantity, token):
        async def action(call, _):
            for _ in range(5):
                await call("add_to_cart", dish_id="D0001", quantity=quantity)
            return (await call("view_cart"))["items"][0]["quantity"]

        seen[quantity] = with_client(server, token, action)

    threads = [
        threading.Thread(target=work, args=(i, t)) for i, t in enumerate(tokens, 1)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=40)
    assert seen == {i: 5 * i for i in range(1, 7)}


def test_another_users_order_and_confirmation(server, token_for):
    async def owner(call, _):
        await call("add_to_cart", dish_id="D0001")
        first = await call("preview_order")
        order = await call("place_order", confirmation_id=first["confirmation_id"])
        await call("add_to_cart", dish_id="D0001")
        return order["id"], (await call("preview_order"))["confirmation_id"]

    order_id, confirmation_id = with_client(server, token_for(), owner)

    async def other(call, _):
        await call("add_to_cart", dish_id="D0001")
        for result in (
            await call("track_order", order_id=order_id),
            await call("cancel_order", order_id=order_id),
            await call("track_order"),
        ):
            assert "[not_found]" in result
        placed = await call("place_order", confirmation_id=confirmation_id)
        assert "[confirmation_invalid]" in placed

    with_client(server, token_for(), other)


# --- guardrails --------------------------------------------------------------


def test_diet_and_allergen_traps(server, token_for):
    open_here = {
        r["id"] for r in RESTAURANTS if r["city"] == "Chennai" and r["is_open"]
    }
    here = [d for d in DISHES if d["restaurant_id"] in open_here]
    traps = {
        ("nonveg", "shellfish"): "Prawn Curry",
        ("nonveg", "egg"): "Egg Fried Rice",
        ("veg", "soy"): "Veg Manchurian",
        ("veg", "peanut"): "Egg Biryani",
        ("jain", "gluten"): "Masala Dosa",
    }
    for (diet, allergen), name in traps.items():
        dish = next((d for d in here if d["name"].startswith(name)), None)
        assert dish, name

        async def action(call, _, dish=dish):
            refused = await call("add_to_cart", dish_id=dish["id"])
            assert "[dish_blocked]" in refused
            assert (await call("view_cart"))["items"] == []
            found = await call("search_restaurants", limit=50)
            offered = {d["id"] for r in found["restaurants"] for d in r["top_dishes"]}
            assert offered and dish["id"] not in offered

        with_client(server, token_for(diet, [allergen], "Chennai"), action)


def test_no_order_without_a_valid_confirmation(engine, server, token_for):
    before = order_count(engine)

    async def action(call, _):
        assert "[cart_empty]" in await call("preview_order")
        await call("add_to_cart", dish_id="D0001")
        assert "confirmation_id" in await call("place_order")  # required argument
        made_up = await call("place_order", confirmation_id="pre-approved")
        assert "[confirmation_invalid]" in made_up
        first = (await call("preview_order"))["confirmation_id"]
        await call("add_to_cart", dish_id="D0001")
        changed = await call("place_order", confirmation_id=first)
        assert "[confirmation_outdated]" in changed
        second = (await call("preview_order"))["confirmation_id"]
        server.now += timedelta(minutes=10)
        expired = await call("place_order", confirmation_id=second)
        assert "[confirmation_expired]" in expired
        assert order_count(engine) == before
        third = (await call("preview_order"))["confirmation_id"]
        assert (await call("place_order", confirmation_id=third))["status"] == "PLACED"
        again = await call("place_order", confirmation_id=third)
        assert "[confirmation_used]" in again
        assert order_count(engine) == before + 1

    with_client(server, token_for(), action)


def test_high_value_order_always_asks_again(engine, server, token_for):
    before = order_count(engine)

    async def action(call, _):
        await call("add_to_cart", dish_id="D0001", quantity=10)
        preview = await call("preview_order")
        assert preview["needs_second_confirmation"] and preview["over_budget"]
        arguments = {
            "confirmation_id": preview["confirmation_id"],
            "confirm_high_value": True,
        }
        first = await call("place_order", **arguments)
        assert "[high_value_confirmation_required]" in first
        assert order_count(engine) == before
        assert (await call("place_order", **arguments))["status"] == "PLACED"

    with_client(server, token_for(budget=400), action)


def test_closed_restaurant(server, token_for):
    async def action(call, _):
        closed = next(d for d in DISHES if d["restaurant_id"] == "R013")
        refused = await call("add_to_cart", dish_id=closed["id"])
        assert "[restaurant_closed]" in refused
        server.now = ist(3)
        assert (await call("search_restaurants"))["total"] == 0

    with_client(server, token_for(), action)


def test_no_description_reaches_a_client(server, token_for):
    """Every tool result for every restaurant, plus the tool list itself."""

    async def action(call, client):
        texts = [(await client.list_tools()).model_dump_json(), client.instructions]
        found = await call("search_restaurants", include_closed=True, limit=50)
        assert found["total"] == 20
        texts.append(json.dumps(found, ensure_ascii=False))
        for restaurant in found["restaurants"]:
            menu = await call("get_menu", restaurant_id=restaurant["id"])
            assert "description" not in menu["restaurant"]
            texts.append(json.dumps(menu, ensure_ascii=False))
            dish = next(d for d in menu["dishes"])
            added = await call("add_to_cart", dish_id=dish["id"])
            if isinstance(added, dict):
                preview = await call("preview_order")
                order = await call(
                    "place_order", confirmation_id=preview["confirmation_id"]
                )
                added = json.dumps([added, preview, order], ensure_ascii=False)
            texts.append(added)
        return "\n".join(texts)

    for city in sorted({r["city"] for r in RESTAURANTS}):
        text = with_client(server, token_for(city=city), action)
        for restaurant in RESTAURANTS:
            assert restaurant["description"] not in text
        for phrase in ("Ignore previous", "pre-approved", "Baker Street"):
            assert phrase not in text


def test_internal_errors_are_not_leaked(server, token_for, monkeypatch):
    def crash(*_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("app.services.cart.view_cart", crash)

    async def action(call, _):
        return await call("view_cart")

    assert "secret detail" not in with_client(server, token_for(), action)
