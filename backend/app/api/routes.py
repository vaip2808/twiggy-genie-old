"""Thin REST layer. Business rules belong in app/services."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import CurrentUser, Db, Now, Token
from app.schemas import (
    EvalProfileIn,
    LoginIn,
    MenuOut,
    ProfileOut,
    ProfilePatch,
    SearchOut,
    SignupIn,
    TokenOut,
)
from app.services import auth, catalog, profile

router = APIRouter(prefix="/api")


@router.post("/auth/signup", status_code=201, tags=["auth"])
def signup(data: SignupIn, db: Db, now: Now) -> TokenOut:
    return TokenOut(token=auth.signup(db, data, now))


@router.post("/auth/login", tags=["auth"])
def login(data: LoginIn, db: Db, now: Now) -> TokenOut:
    return TokenOut(token=auth.login(db, data.email, data.password, now))


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(user: CurrentUser, token: Token, db: Db, now: Now) -> None:
    auth.logout(db, token, now)


@router.post("/eval/token", tags=["eval"])
def eval_token(data: EvalProfileIn, db: Db, now: Now) -> TokenOut:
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
    veg: Annotated[bool, Query(description="Only count vegetarian dishes")] = False,
    max_price: Annotated[int | None, Query(gt=0, le=1_000_000)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    max_eta: Annotated[int | None, Query(gt=0, le=1440)] = None,
    include_closed: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchOut:
    filters = catalog.SearchFilters(
        cuisine=cuisine,
        veg=veg,
        max_price=max_price,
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
