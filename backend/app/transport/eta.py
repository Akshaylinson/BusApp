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
