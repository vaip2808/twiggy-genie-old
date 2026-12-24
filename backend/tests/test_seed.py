import json

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select

from app.models import Base, Dish, Restaurant
from scripts.seed import DEFAULT_DATA_DIR, seed


def _snapshot(db):
    db.expire_all()
    return [
        db.execute(select(model.__table__).order_by(model.id)).all()
        for model in (Restaurant, Dish)
    ]


def test_counts_and_original_ids(db):
    assert db.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert db.scalar(select(func.count()).select_from(Dish)) == 3000
    for model, filename in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
        source = json.loads((DEFAULT_DATA_DIR / filename).read_text("utf-8"))
        rows = db.execute(select(model.__table__).order_by(model.id)).mappings()
        assert [dict(r) for r in rows] == sorted(source, key=lambda r: r["id"])


def test_second_run_changes_nothing(db):
    before = _snapshot(db)
    assert seed(db) == (120, 3000)
    assert _snapshot(db) == before


def test_rerun_repairs_changed_rows(db):
    db.get(Dish, "D0001").price = 1
    db.flush()
    seed(db)
    db.expire_all()
    assert db.get(Dish, "D0001").price == 343


def test_bad_data_is_rejected(db, tmp_path):
    for name in ("restaurants.json", "dishes.json"):
        rows = json.loads((DEFAULT_DATA_DIR / name).read_text("utf-8"))
        if name == "dishes.json":
            rows[0]["allergens"] = ["mystery"]
        (tmp_path / name).write_text(json.dumps(rows), "utf-8")
    with pytest.raises(ValueError, match="allergens"):
        seed(db, tmp_path)


def test_migration_matches_models(db):
    context = MigrationContext.configure(db.connection())
    assert compare_metadata(context, Base.metadata) == []
