"""Thin REST layer. Business rules belong in app/services."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import ClientAddress, CurrentUser, Db, Now, Token
from app.schemas import (
    CartItemIn,
    CartOut,
    DishId,
    EvalProfileIn,
    LoginIn,
    MenuOut,
    OrderOut,
    OrdersOut,
    PlaceOrderIn,
    PreviewOut,
    ProfileOut,
    ProfilePatch,
    QuantityIn,
    SearchOut,
    SignupIn,
    TokenOut,
)
from app.services import auth, cart, catalog, limits, orders, profile

router = APIRouter(prefix="/api")


@router.post("/auth/signup", status_code=201, tags=["auth"])
def signup(data: SignupIn, address: ClientAddress, db: Db, now: Now) -> TokenOut:
    limits.check_login(db, address, data.email, now)
    return TokenOut(token=auth.signup(db, data, now))


@router.post("/auth/login", tags=["auth"])
def login(data: LoginIn, address: ClientAddress, db: Db, now: Now) -> TokenOut:
    limits.check_login(db, address, data.email, now)
    return TokenOut(token=auth.login(db, data.email, data.password, now))


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(user: CurrentUser, token: Token, db: Db, now: Now) -> None:
    auth.logout(db, token, now)


@router.post("/eval/token", tags=["eval"])
def eval_token(
    data: EvalProfileIn, address: ClientAddress, db: Db, now: Now
) -> TokenOut:
    limits.check_eval_token(db, address, now)
    return TokenOut(token=auth.create_eval_user(db, data, now))


@router.get("/profile", tags=["profile"])
def read_profile(user: CurrentUser) -> ProfileOut:
    return ProfileOut.model_validate(user)


@router.patch("/profile", tags=["profile"])
def patch_profile(patch: ProfilePatch, user: CurrentUser, db: Db) -> ProfileOut:
    return ProfileOut.model_validate(profile.update_profile(db, user, patch))


@router.get("/restaurants", tags=["catalog"])
def search_restaurants(
    user: CurrentUser,
    db: Db,
    now: Now,
    cuisine: Annotated[str | None, Query(max_length=50, pattern=r"^[^\x00]*$")] = None,
    dish: Annotated[
        str | None, Query(max_length=100, description="Words in the dish name")
    ] = None,
    restaurant: Annotated[
        str | None, Query(max_length=100, description="Words in the restaurant name")
    ] = None,
    veg: Annotated[bool, Query(description="Only count vegetarian dishes")] = False,
    max_price: Annotated[int | None, Query(gt=0, le=1_000_000)] = None,
    min_spice: Annotated[int | None, Query(ge=0, le=5)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta: Annotated[int | None, Query(gt=0, le=1440)] = None,
    include_closed: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchOut:
    filters = catalog.SearchFilters(
        cuisine=cuisine,
        dish=dish,
        restaurant=restaurant,
        veg=veg,
        max_price=max_price,
        min_spice=min_spice,
        min_rating=min_rating,
        max_eta=max_eta,
        include_closed=include_closed,
        limit=limit,
        offset=offset,
    )
    return catalog.search_restaurants(db, user, filters, now)


@router.get("/restaurants/{restaurant_id}/menu", tags=["catalog"])
def get_menu(
    restaurant_id: Annotated[str, Path(max_length=16, pattern=r"^[A-Za-z0-9]+$")],
    user: CurrentUser,
    db: Db,
    now: Now,
) -> MenuOut:
    return catalog.get_menu(db, user, restaurant_id, now)


@router.get("/cart", tags=["cart"])
def view_cart(user: CurrentUser, db: Db, now: Now) -> CartOut:
    return cart.view_cart(db, user, now)


@router.post("/cart/items", tags=["cart"])
def add_to_cart(data: CartItemIn, user: CurrentUser, db: Db, now: Now) -> CartOut:
    return cart.add_item(db, user, data.dish_id, data.quantity, now)


@router.patch("/cart/items/{dish_id}", tags=["cart"])
def set_quantity(
    dish_id: DishId, data: QuantityIn, user: CurrentUser, db: Db, now: Now
) -> CartOut:
    return cart.set_quantity(db, user, dish_id, data.quantity, now)


@router.delete("/cart/items/{dish_id}", tags=["cart"])
def remove_from_cart(dish_id: DishId, user: CurrentUser, db: Db, now: Now) -> CartOut:
    return cart.remove_item(db, user, dish_id, now)


@router.delete("/cart", tags=["cart"])
def clear_cart(user: CurrentUser, db: Db, now: Now) -> CartOut:
    return cart.clear_cart(db, user, now)


@router.post("/orders/preview", tags=["orders"])
def preview_order(user: CurrentUser, db: Db, now: Now) -> PreviewOut:
    return orders.preview_order(db, user, now)


@router.post("/orders", status_code=201, tags=["orders"])
def place_order(data: PlaceOrderIn, user: CurrentUser, db: Db, now: Now) -> OrderOut:
    return orders.place_order(
        db, user, data.confirmation_id, data.confirm_high_value, now
    )


@router.get("/orders", tags=["orders"])
def list_orders(
    user: CurrentUser,
    db: Db,
    now: Now,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> OrdersOut:
    return orders.list_orders(db, user, limit, offset, now)


@router.get("/orders/{order_id}", tags=["orders"])
def track_order(order_id: uuid.UUID, user: CurrentUser, db: Db, now: Now) -> OrderOut:
    return orders.track_order(db, user, order_id, now)


@router.post("/orders/{order_id}/cancel", tags=["orders"])
def cancel_order(order_id: uuid.UUID, user: CurrentUser, db: Db, now: Now) -> OrderOut:
    return orders.cancel_order(db, user, order_id, now)
