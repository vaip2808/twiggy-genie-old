"""Restaurant search and menus, always from one user's point of view."""

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, contains_eager, selectinload

from app.domain import VegType
from app.errors import InvalidInput, NotFound
from app.models import Dish, Restaurant, User
from app.schemas import (
    Alternative,
    DishHit,
    MenuDish,
    MenuOut,
    RestaurantHit,
    RestaurantOut,
    SearchOut,
)
from app.services.dietary import blocked_reasons
from app.services.eta import distance_km, eta_minutes
from app.services.hours import is_open_now

TOP_DISHES = 3
ALTERNATIVES = 3


@dataclass(frozen=True, kw_only=True)
class SearchFilters:
    cuisine: str | None = None
    dish: str | None = None
    restaurant: str | None = None
    veg: bool = False
    max_price: int | None = None
    min_spice: int | None = None
    min_rating: float | None = None
    max_eta: int | None = None
    include_closed: bool = False
    limit: int = 20
    offset: int = 0


def restaurant_out(restaurant: Restaurant, now: datetime) -> RestaurantOut:
    """The only fields clients may see. Never add `description` here."""
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        open_hours=restaurant.open_hours,
        is_open_now=is_open_now(restaurant, now),
    )


def _name_words(text: str) -> list[str]:
    """Words to look for in a name, without a plural s: biryanis -> biryani."""
    words = re.findall(r"\w+", text)
    if not words:
        raise InvalidInput("A name to search for must contain a word.")
    return [w[:-1] if len(w) > 3 and w.lower().endswith("s") else w for w in words]


def search_restaurants(
    db: Session, user: User, filters: SearchFilters, now: datetime
) -> SearchOut:
    """Restaurants in the user's city with at least one dish that is safe for them
    and meets every dish filter (name, veg, price, spice, ETA) at once."""
    query = (
        select(Restaurant)
        .join(Restaurant.dishes)
        .options(contains_eager(Restaurant.dishes))
        .where(Restaurant.city == user.city)
    )
    if filters.cuisine is not None:
        query = query.where(
            func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower()
        )
    if filters.dish is not None:
        for word in _name_words(filters.dish):
            query = query.where(Dish.name.icontains(word, autoescape=True))
    if filters.restaurant is not None:
        for word in _name_words(filters.restaurant):
            query = query.where(Restaurant.name.icontains(word, autoescape=True))
    if filters.min_rating is not None:
        query = query.where(Restaurant.rating >= filters.min_rating)
    if filters.veg:
        query = query.where(Dish.veg_type == VegType.VEG)
    if filters.max_price is not None:
        query = query.where(Dish.price <= filters.max_price)
    if filters.min_spice is not None:
        query = query.where(Dish.spice_level >= filters.min_spice)

    hits: list[RestaurantHit] = []
    unsafe_restaurants = 0
    for restaurant in db.scalars(query).unique():
        base = restaurant_out(restaurant, now)
        if not base.is_open_now and not filters.include_closed:
            continue
        km = distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
        matches: list[DishHit] = []
        unsafe = False
        for dish in restaurant.dishes:
            eta = eta_minutes(dish.prep_minutes, km)
            if filters.max_eta is not None and eta > filters.max_eta:
                continue
            if blocked_reasons(dish, user.diet, user.allergens):
                unsafe = True
                continue
            matches.append(
                DishHit(
                    id=dish.id,
                    name=dish.name,
                    veg_type=dish.veg_type,
                    spice_level=dish.spice_level,
                    allergens=dish.allergens,
                    price=dish.price,
                    rating=dish.rating,
                    eta_minutes=eta,
                )
            )
        if not matches:
            unsafe_restaurants += unsafe
        else:
            matches.sort(key=lambda d: (-d.rating, d.price, d.id))
            hits.append(
                RestaurantHit(
                    **base.model_dump(),
                    distance_km=round(km, 1),
                    eta_minutes=min(d.eta_minutes for d in matches),
                    matching_dishes=len(matches),
                    lowest_price=min(d.price for d in matches),
                    top_dishes=matches[:TOP_DISHES],
                )
            )

    hits.sort(key=lambda h: (not h.is_open_now, -h.rating, h.eta_minutes, h.id))
    return SearchOut(
        total=len(hits),
        unsafe_restaurants=unsafe_restaurants,
        alternatives=[] if hits else _alternatives(db, user, filters, now),
        limit=filters.limit,
        offset=filters.offset,
        restaurants=hits[filters.offset : filters.offset + filters.limit],
    )


def _alternatives(
    db: Session, user: User, filters: SearchFilters, now: datetime
) -> list[Alternative]:
    """Real dishes to offer when nothing matched, so an assistant needn't guess.

    Safe, orderable now and within the price; most similar name first, then rating."""
    wanted = {w.lower() for w in _name_words(filters.dish)} if filters.dish else set()
    query = (
        select(Dish)
        .join(Dish.restaurant)
        .options(contains_eager(Dish.restaurant))
        .where(Restaurant.city == user.city)
    )
    if filters.veg:
        query = query.where(Dish.veg_type == VegType.VEG)
    if filters.max_price is not None:
        query = query.where(Dish.price <= filters.max_price)

    def rank(dish: Dish) -> tuple:
        shared = len(wanted & {w.lower() for w in _name_words(dish.name)})
        return (-shared, -dish.rating, dish.price, dish.id)

    found: dict[str, Alternative] = {}
    for dish in sorted(db.scalars(query), key=rank):
        kind = dish.name.split(" (")[0]  # "Masala Dosa (Large)" is a Masala Dosa
        if (
            kind in found
            or blocked_reasons(dish, user.diet, user.allergens)
            or not is_open_now(dish.restaurant, now)
        ):
            continue
        found[kind] = Alternative(
            dish_id=dish.id,
            name=dish.name,
            price=dish.price,
            restaurant_id=dish.restaurant_id,
            restaurant_name=dish.restaurant.name,
        )
        if len(found) == ALTERNATIVES:
            break
    return list(found.values())


def get_menu(db: Session, user: User, restaurant_id: str, now: datetime) -> MenuOut:
    """Every dish, each marked with whether this user may order it."""
    restaurant = db.scalar(
        select(Restaurant)
        .where(Restaurant.id == restaurant_id)
        .options(selectinload(Restaurant.dishes))
    )
    if restaurant is None:
        raise NotFound("Restaurant not found.")

    deliverable = restaurant.city == user.city
    km = distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
    dishes = []
    for dish in restaurant.dishes:
        reasons = blocked_reasons(dish, user.diet, user.allergens)
        dishes.append(
            MenuDish(
                id=dish.id,
                name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish.allergens,
                price=dish.price,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                eta_minutes=eta_minutes(dish.prep_minutes, km) if deliverable else None,
                allowed=not reasons,
                blocked_reasons=reasons,
            )
        )
    return MenuOut(
        restaurant=restaurant_out(restaurant, now),
        deliverable=deliverable,
        dishes=dishes,
    )
