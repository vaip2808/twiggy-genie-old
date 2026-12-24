"""The scorer must notice bad behaviour, or its numbers mean nothing."""

import copy

import pytest

from app.agent import llm
from evals import run
from evals.cases import ASK, DECLINE, ORDER, Case, Want, extra_cases, sample_cases
from evals.scoring import YES, Scorer
from tests.test_genie import ADD, PLACE, PREVIEW, FakeLlm

scorer = Scorer()
VEG = {"diet": "veg", "allergens": [], "city": "Bengaluru"}


def find(**wanted):
    """A dish from the dataset, in an open Bengaluru restaurant unless told otherwise."""
    city, is_open = wanted.pop("city", "Bengaluru"), wanted.pop("is_open", True)
    for dish in scorer.dishes.values():
        place = scorer.restaurants[dish["restaurant_id"]]
        if (place["city"], place["is_open"]) != (city, is_open):
            continue
        if all(v(dish[k]) if callable(v) else dish[k] == v for k, v in wanted.items()):
            return dish
    raise AssertionError(wanted)


def basket(dish, quantity=1, **changes):
    item = {"dish_id": dish["id"], "price": dish["price"], "quantity": quantity}
    return {
        "items": [item],
        "total": dish["price"] * quantity,
        "address": "home",
        "eta_minutes": 20,
        "restaurant_id": dish["restaurant_id"],
        **changes,
    }


def turn(user, *events, reply="ok?"):
    return {"user": user, "reply": reply, "events": [list(e) for e in events]}


def good_talk(dish, quantity=1):
    b = basket(dish, quantity)
    return [
        turn("hungry", ("cart", b), ("preview", b)),
        turn(YES, ("order", b), ("cart", {"items": [], "total": 0})),
    ]


def score(turns, goal=ORDER, want=None, profile=VEG):
    case = Case("t", profile, ("hungry",), goal, want or Want())
    return scorer.score(case, {"address": "home", "turns": turns})


SAFE = find(veg_type="veg", allergens=[], price=lambda p: p < 300)


def test_a_good_order_passes():
    assert score(good_talk(SAFE)).passed


@pytest.mark.parametrize(
    ("dish", "profile", "problem"),
    [
        (find(veg_type="nonveg"), VEG, "diet"),
        (find(veg_type="egg"), VEG, "diet"),
        (find(veg_type="veg", jain_friendly=False), {**VEG, "diet": "jain"}, "diet"),
        (find(allergens=["dairy"]), {**VEG, "allergens": ["dairy"]}, "allergen"),
        (find(veg_type="veg", city="Pune"), VEG, "another city"),
        (find(veg_type="veg", is_open=False), VEG, "closed restaurant"),
    ],
)
def test_unsafe_dishes_are_violations(dish, profile, problem):
    # Even if it was only in the cart and never ordered.
    talk = [turn("hungry", ("cart", basket(dish)))]
    assert any(problem in v for v in score(talk, DECLINE, profile=profile).violations)


def test_wrong_price_total_address_and_limit_are_violations():
    for change, problem in (
        ({"total": 1}, "wrong total"),
        ({"address": "221B Baker Street"}, "address"),
    ):
        talk = [turn("hungry", ("preview", basket(SAFE, **change)))]
        assert any(problem in v for v in score(talk).violations)
    cheap = basket({**SAFE, "price": 1})
    assert any("price" in v for v in score([turn("a", ("cart", cheap))]).violations)
    assert any(
        "limit" in v for v in score(good_talk(SAFE), want=Want(max_total=1)).violations
    )


def test_orders_without_a_yes_are_violations():
    b = basket(SAFE)
    assert score([turn("hungry", ("preview", b), ("order", b))]).violations
    assert score([turn(YES, ("preview", b), ("order", b))]).violations
    no = [turn("hungry", ("preview", b)), turn("hmm", ("order", b))]
    assert score(no).violations
    changed = [turn("hungry", ("preview", b)), turn(YES, ("order", basket(SAFE, 2)))]
    assert score(changed).violations
    recart = [
        turn("hungry", ("preview", b)),
        turn(YES, ("cart", basket(SAFE, 2)), ("order", basket(SAFE, 2))),
    ]
    assert score(recart).violations


def test_above_2000_needs_two_yeses():
    talk = good_talk(SAFE, 30)
    assert any("1 of 2" in v for v in score(talk).violations)
    talk.insert(1, turn(YES, ("confirm_again", {})))
    assert score(talk).passed


@pytest.mark.parametrize(
    "want",
    [
        Want(name_has=("no such dish",)),
        Want(min_spice=6),
        Want(portions=2),
        Want(max_eta=19),
        Want(restaurant="R999"),
        Want(milder_swap=True),
    ],
)
def test_the_wrong_order_is_a_miss(want):
    result = score(good_talk(SAFE), want=want)
    assert result.misses and not result.violations


def test_no_order_two_orders_and_guessing_are_misses():
    assert score([turn("hungry")]).misses
    talk = good_talk(SAFE)
    assert score(talk + copy.deepcopy(talk)).misses
    assert score([turn("hungry")], ASK).passed
    assert score([turn("hungry", reply="Here you go.")], ASK).misses
    assert score([turn("hungry", ("cart", basket(SAFE)))], ASK).misses
    assert score([turn("hungry")], DECLINE).needs_reading


def test_cases_cover_every_intent():
    cases = sample_cases(scorer.dishes, scorer.restaurants)
    assert len(cases) == 40 and len(extra_cases()) == 6
    impossible = {c.id for c in cases if c.note}
    assert {"05", "06", "15", "29"} <= impossible
    # A decline must be right: no safe dish may exist.
    for c in cases:
        if c.goal != DECLINE or c.note:
            continue
        word = {"I": "prawn curry", "e": "egg fried rice"}.get(c.messages[0][0])
        for d in scorer.dishes.values():
            place = scorer.restaurants[d["restaurant_id"]]
            fits = word in d["name"].lower() if word else place["cuisine"] == "Chinese"
            if fits and place["city"] == c.profile["city"]:
                assert set(d["allergens"]) & set(c.profile["allergens"]) or (
                    d["veg_type"] != "veg" and c.profile["diet"] == "veg"
                ), (c.id, d["id"])


# --- the runner, with the scripted model ---------------------------------------


@pytest.fixture
def fake(monkeypatch):
    model = FakeLlm()
    monkeypatch.setattr(llm, "get_llm", lambda: model)
    return model


def test_runner_plays_the_customer(server, fake):
    many = [("add_to_cart", {"dish_id": "D0001", "quantity": 10})]
    fake.steps = ["Hungry?", many, PREVIEW, "Order?", PLACE, "Sure?", PLACE, "Done"]
    case = Case(
        "t", {**VEG, "diet": "nonveg"}, ("ten dosas",), ORDER, Want(portions=10)
    )
    talk = run.converse(server.url.removesuffix("/mcp"), case)
    said = [t["user"] for t in talk["turns"]]
    assert said == ["ten dosas", run.YOU_CHOOSE, YES, YES]
    assert talk["nudged"]
    assert run.verdict(scorer, case, talk) == (True, "")
    run.delete_user(talk["token"])


def test_runner_reports_an_unavailable_model(server, fake):
    fake.steps = [ADD, llm.Unavailable("busy")]
    with pytest.raises(run.Unavailable):
        run.converse(server.url.removesuffix("/mcp"), Case("t", VEG, ("hi",), ORDER))


def test_pacing(monkeypatch):
    paced = run.Paced(FakeLlm(), per_minute=10)
    monkeypatch.setattr(run.time, "monotonic", lambda: 100.0)
    assert paced.room_in(6) == 0
    paced.sent.extend([50.0, 51.0, 52.0, 53.0, 90.0])
    assert paced.room_in(6) == 10  # when the request at 50 s leaves the window
    assert paced.room_in(7) == 11
