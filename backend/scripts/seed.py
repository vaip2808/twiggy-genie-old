"""Load restaurants and dishes from data/. Safe to run repeatedly.

Usage, from backend/:  python -m scripts.seed [--data-dir ../data]
"""

import argparse
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR
from app.db import get_engine
from app.domain import ALLERGENS, CITY_CENTRES
from app.models import Dish, Restaurant
from app.services.hours import parse_hours

DEFAULT_DATA_DIR = BACKEND_DIR.parent / "data"


def _check_hours(value: str) -> str:
    parse_hours(value)
    return value


class SeedRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RestaurantRow(SeedRow):
    id: str = Field(pattern=r"^R\d{3}$")
    name: str = Field(min_length=1)
    city: Literal[tuple(CITY_CENTRES)]
    cuisine: str = Field(min_length=1)
    description: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: Annotated[str, AfterValidator(_check_hours)]
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishRow(SeedRow):
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str
    name: str = Field(min_length=1)
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[Literal[ALLERGENS]]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


def _load(path: Path, row_type: type[SeedRow]) -> list[dict]:
    rows = TypeAdapter(list[row_type]).validate_json(path.read_bytes())
    ids = [row.id for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate ids in {path.name}")
    return [row.model_dump() for row in rows]


def _upsert(session: Session, model, rows: list[dict]) -> None:
    for start in range(0, len(rows), 1000):
        stmt = insert(model).values(rows[start : start + 1000])
        updates = {c: stmt.excluded[c] for c in rows[0] if c != "id"}
        session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=updates))


def seed(session: Session, data_dir: Path = DEFAULT_DATA_DIR) -> tuple[int, int]:
    """Validate everything first, then write. The caller commits."""
    restaurants = _load(data_dir / "restaurants.json", RestaurantRow)
    dishes = _load(data_dir / "dishes.json", DishRow)
    unknown = {d["restaurant_id"] for d in dishes} - {r["id"] for r in restaurants}
    if unknown:
        raise ValueError(f"dishes reference unknown restaurants: {sorted(unknown)}")
    _upsert(session, Restaurant, restaurants)
    _upsert(session, Dish, dishes)
    return len(restaurants), len(dishes)


def seed_if_empty(session: Session) -> bool:
    if session.scalar(select(Dish.id).limit(1)):
        return False
    seed(session)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()
    with Session(get_engine()) as session, session.begin():
        restaurants, dishes = seed(session, args.data_dir)
    print(f"Seeded {restaurants} restaurants and {dishes} dishes.")


if __name__ == "__main__":
    main()
