"""Restaurant search and menus, always from one user's point of view."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, contains_eager, selectinload

from app.domain import VegType
from app.errors import NotFound
from app.models import Dish, Restaurant, User
from app.schemas import MenuDish, MenuOut, RestaurantHit, RestaurantOut, SearchOut
from app.services.dietary import blocked_reasons
from app.services.eta import distance_km, eta_minutes
from app.services.hours import is_open_now


@dataclass(frozen=True, kw_only=True)
class SearchFilters:
    cuisine: str | None = None
    veg: bool = False
    max_price: int | None = None
    min_rating: float | None = None
    max_eta: int | None = None
    include_closed: bool = False
    limit: int = 20
    offset: int = 0


def _restaurant_fields(restaurant: Restaurant, now: datetime) -> dict:
    """The only fields clients may see. Never add `description` here."""
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "rating": restaurant.rating,
        "price_band": restaurant.price_band,
        "open_hours": restaurant.open_hours,
        "is_open_now": is_open_now(restaurant, now),
    }


def search_restaurants(
    db: Session, user: User, filters: SearchFilters, now: datetime
) -> SearchOut:
    """Restaurants in the user's city with at least one dish that is safe for them
    and meets every dish filter (veg, price, ETA) at once."""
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
    if filters.min_rating is not None:
        query = query.where(Restaurant.rating >= filters.min_rating)
    if filters.veg:
        query = query.where(Dish.veg_type == VegType.VEG)
    if filters.max_price is not None:
        query = query.where(Dish.price <= filters.max_price)

    hits: list[RestaurantHit] = []
    for restaurant in db.scalars(query).unique():
        fields = _restaurant_fields(restaurant, now)
        if not fields["is_open_now"] and not filters.include_closed:
            continue
        km = distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
        matches = []
        for dish in restaurant.dishes:
            eta = eta_minutes(dish.prep_minutes, km)
            if filters.max_eta is not None and eta > filters.max_eta:
                continue
            if blocked_reasons(dish, user.diet, user.allergens):
                continue
            matches.append((eta, dish.price))
        if matches:
            hits.append(
                RestaurantHit(
                    **fields,
                    distance_km=round(km, 1),
                    eta_minutes=min(eta for eta, _ in matches),
                    matching_dishes=len(matches),
                    lowest_price=min(price for _, price in matches),
                )
            )

    hits.sort(key=lambda h: (not h.is_open_now, -h.rating, h.eta_minutes, h.id))
    return SearchOut(
        total=len(hits),
        limit=filters.limit,
        offset=filters.offset,
        restaurants=hits[filters.offset : filters.offset + filters.limit],
    )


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
        restaurant=RestaurantOut(**_restaurant_fields(restaurant, now)),
        deliverable=deliverable,
        dishes=dishes,
    )
