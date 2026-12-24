from sqlalchemy.orm import Session

from app.domain import CITY_CENTRES
from app.errors import InvalidInput
from app.models import User
from app.schemas import ProfilePatch
from app.services.confirmations import cancel_open_confirmations, lock_user
from app.services.dietary import normalise_allergens
from app.services.eta import distance_km

MAX_KM_FROM_CENTRE = 60


def resolve_location(
    city: str, lat: float | None, lng: float | None
) -> tuple[float, float]:
    """Use the given coordinates if they are in the city, else the city centre."""
    centre = CITY_CENTRES[city]
    if lat is None or lng is None:
        return centre
    if distance_km(*centre, lat, lng) > MAX_KM_FROM_CENTRE:
        raise InvalidInput(f"The coordinates are not in {city}.")
    return lat, lng


def update_profile(db: Session, user: User, patch: ProfilePatch) -> User:
    lock_user(db, user)
    changes = patch.model_dump(exclude_unset=True)
    lat, lng = changes.pop("lat", None), changes.pop("lng", None)

    if "allergens" in changes:
        changes["allergens"] = normalise_allergens(changes["allergens"])

    city = changes.get("city", user.city)
    if city != user.city:
        # The old street address can't belong to the new city.
        changes.setdefault("address", None)

    moved = city != user.city or changes.get("address", user.address) != user.address
    if lat is not None or moved:
        # Old coordinates would give a wrong ETA for the new address.
        user.lat, user.lng = resolve_location(city, lat, lng)

    for name, value in changes.items():
        setattr(user, name, value)
    # A preview made for the old profile must not be ordered.
    cancel_open_confirmations(db, user)
    db.commit()
    return user
