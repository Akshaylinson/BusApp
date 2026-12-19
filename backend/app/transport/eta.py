from datetime import UTC, datetime
from math import cos, hypot, radians

from app.core.config import settings


def freshness(recorded, now=None):
    if recorded is None:
        return "UNKNOWN"
    age = ((now or datetime.now(UTC)) - recorded).total_seconds()
    if age <= settings.live_age:
        return "LIVE"
    return "DELAYED" if age <= settings.offline_age else "OFFLINE"


def distance_m(lat1, lon1, lat2, lon2):
    return 111195 * hypot(lat2 - lat1, (lon2 - lon1) * cos(radians((lat1 + lat2) / 2)))


def eta_seconds(distance, progress, speed, intervening=0):
    return round(
        max(0, distance - progress) / max(3, min(speed or 7, 22)) + intervening * 12
    )


def sampling_interval(speed_mps, nearby):
    """Approaches take priority, including buses crawling towards the stop."""
    return 5 if nearby else 10 if speed_mps > 2 else 30


def visible_position(state, latitude, longitude):
    """Use the same visibility policy for REST and WebSocket snapshots."""
    if state not in {"LIVE", "DELAYED"} or latitude is None or longitude is None:
        latitude = longitude = position = None
    else:
        position = {"latitude": latitude, "longitude": longitude}
    return {
        "position": position,
        "latitude": latitude,
        "longitude": longitude,
        "stale": state == "DELAYED",
    }
