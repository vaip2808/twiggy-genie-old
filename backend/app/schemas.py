from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.domain import CITY_CENTRES, Diet, VegType


def _canonical_city(value: object) -> object:
    if isinstance(value, str):
        return {c.lower(): c for c in CITY_CENTRES}.get(value.strip().lower(), value)
    return value


def _no_nul(value: str) -> str:
    if "\x00" in value:  # Postgres text can't store it
        raise ValueError("must not contain NUL characters")
    return value


City = Annotated[Literal[tuple(CITY_CENTRES)], BeforeValidator(_canonical_city)]
Address = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(_no_nul),
]
AllergenInput = Annotated[
    list[Annotated[str, StringConstraints(max_length=50)]], Field(max_length=50)
]
Budget = Annotated[int, Field(gt=0, le=1_000_000)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Coordinates(_Input):
    lat: Lat | None = None
    lng: Lng | None = None

    @model_validator(mode="after")
    def _both_or_neither(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class SignupIn(_Coordinates):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    city: City
    diet: Diet  # required: guessing a diet would be unsafe
    address: Address | None = None
    allergens: AllergenInput = []
    budget: Budget | None = None


class LoginIn(_Input):
    email: EmailStr
    password: str = Field(max_length=128)


class ProfilePatch(_Coordinates):
    """Only the fields sent are changed. address and budget may be cleared with null."""

    address: Address | None = None
    city: City | None = None
    diet: Diet | None = None
    allergens: AllergenInput | None = None
    budget: Budget | None = None

    @model_validator(mode="after")
    def _required_fields_not_null(self):
        for name in ("city", "diet", "allergens", "lat", "lng"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self


class EvalProfileIn(BaseModel):
    diet: Diet
    allergens: AllergenInput = []
    city: City
    budget: Budget | None = None


class TokenOut(BaseModel):
    token: str


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str | None
    address: str | None
    city: str
    lat: float
    lng: float
    diet: Diet
    allergens: list[str]
    budget: int | None


# Restaurant output deliberately has no `description`: it is untrusted text.
class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    is_open_now: bool


class RestaurantHit(RestaurantOut):
    distance_km: float
    eta_minutes: int = Field(description="ETA of the fastest matching dish")
    matching_dishes: int = Field(description="Dishes that match and are safe for you")
    lowest_price: int = Field(description="Cheapest matching dish, in rupees")


class SearchOut(BaseModel):
    total: int
    limit: int
    offset: int
    restaurants: list[RestaurantHit]


class MenuDish(BaseModel):
    id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int | None = Field(description="Null outside your city")
    allowed: bool
    blocked_reasons: list[str]


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    deliverable: bool = Field(description="The restaurant is in your city")
    dishes: list[MenuDish]
