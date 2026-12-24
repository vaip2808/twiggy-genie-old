"""Delivery ETA = prep time + distance-based travel time."""

import math

from app.config import get_settings

EARTH_RADIUS_KM = 6371.0


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (haversine) distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def travel_minutes(km: float) -> int:
    return math.ceil(km / get_settings().travel_speed_kmh * 60)


def eta_minutes(prep_minutes: int, km: float) -> int:
    return prep_minutes + travel_minutes(km)
