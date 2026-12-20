"""FCM HTTP v1 and Meta Cloud API wire contracts. Network calls are live-mode only."""

import math
import os
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache

import google.auth
import httpx
from google.auth.transport.requests import Request

from app.core.config import settings
from app.core.secrets import secret, unseal

from .fake import accept


class DeliveryError(Exception):
    def __init__(self, *, retry=False, delay=0, invalid_token=False):
        super().__init__("Provider did not accept the notification")
        self.retry = retry
        self.delay = delay
        self.invalid_token = invalid_token


def minutes_until_stop(row):
    seconds = max(
        0, (row.distance_m - row.progress_m) / max(3, min(row.speed_mps or 7, 22))
    )
    return max(1, math.ceil(seconds / 60))


def arrival(row, language, stop, ttl):
    minutes = minutes_until_stop(row)
    title = row.label
    body = (
        f"{stop} · ഏകദേശം {minutes} മിനിറ്റ്"
        if language == "ml"
        else f"{stop} in about {minutes} min"
    )
    data = {
        "event_id": str(row.event_id),
        "trip_id": str(row.trip_id),
        "route_stop_id": str(row.occurrence_id),
        "alert_type": row.purpose,
        "expires_at": row.expires_at.isoformat(),
        "deep_link": f"{settings.base_url}/b/{row.public_ref or ''}?trip={row.trip_id}",
    }
    if row.purpose == "school":
        data.pop("deep_link")
    return {
        "notification": {"title": title, "body": body},
        "data": data,
        "android": {
            "priority": "HIGH",
            "ttl": f"{ttl}s",
            "notification": {
                "channel_id": "bus_arrival_alerts",
                "sound": "default",
                "tag": str(row.id),
            },
        },
        "apns": {
            "headers": {
                "apns-push-type": "alert",
                "apns-priority": "10",
                "apns-expiration": str(int(row.expires_at.timestamp())),
            },
            "payload": {"aps": {"sound": "default"}},
        },
    }


@lru_cache
def credentials():
    return google.auth.default(
        scopes=["https://www.googleapis.com/auth/firebase.messaging"]
    )[0]


def retry_after(value):
    if not value:
        return 0
    try:
        return max(0, int(value))
    except ValueError:
        try:
            return max(
                0,
                int((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()),
            )
        except (TypeError, ValueError):
            return 0


def post(url, token, body):
    try:
        response = httpx.post(
            url, headers={"Authorization": "Bearer " + token}, json=body, timeout=5
        )
    except httpx.TransportError:
        raise DeliveryError(retry=True) from None
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not response.is_success:
        details = data.get("error", {}).get("details", [])
        invalid = any(
            d.get("errorCode") == "UNREGISTERED" for d in details if isinstance(d, dict)
        )
        raise DeliveryError(
            retry=response.status_code == 429 or response.status_code >= 500,
            delay=retry_after(response.headers.get("Retry-After")),
            invalid_token=invalid,
        )
    return data


def send_meta(number, recipient, message):
    if not number or not number.isascii() or not number.isdecimal():
        raise DeliveryError()
    version = os.environ["META_GRAPH_API_VERSION"]
    result = post(
        f"https://graph.facebook.com/{version}/{number}/messages",
        secret("META_ACCESS_TOKEN"),
        {"messaging_product": "whatsapp", "to": recipient, **message},
    )
    try:
        return result["messages"][0]["id"]
    except (KeyError, IndexError):
        raise DeliveryError(retry=True) from None


def send(row, target, ttl):
    language = target.language
    stop = row.name_ml if language == "ml" else row.name
    payload = arrival(row, language, stop, ttl)
    if row.channel == "fcm":
        if settings.fcm == "fake":
            return accept("fcm", row.id, ttl), payload
        cred = credentials()
        if not cred.valid:
            cred.refresh(Request())
        result = post(
            f"https://fcm.googleapis.com/v1/projects/{os.environ['FCM_PROJECT_ID']}/messages:send",
            cred.token,
            {"message": {**payload, "token": unseal(target.address)}},
        )
        if "name" not in result:
            raise DeliveryError(retry=True)
        return result["name"], payload
    channel = "school" if row.purpose == "school" else "public"
    template = os.getenv(
        "META_SCHOOL_TEMPLATE" if channel == "school" else "META_PUBLIC_TEMPLATE",
        "demo_arrival",
    )
    params = [row.label, payload["notification"]["body"]]
    if channel == "school":
        # Legacy live deployments can keep their approved two-parameter template.
        kind = {"inbound": "pickup", "outbound": "dropoff"}[row.direction]
        name = os.getenv(f"META_SCHOOL_{kind.upper()}_TEMPLATE")
        if name or settings.whatsapp == "fake":
            template = name or f"school_{kind}_reminder"
            minutes = minutes_until_stop(row)
            duration = (
                f"{minutes} മിനിറ്റിൽ"
                if language == "ml"
                else f"{minutes} minute" + ("s" if minutes != 1 else "")
            )
            params = [row.label, stop, duration]
    message = {
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language},
            "components": [
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": value} for value in params],
                }
            ],
        },
    }
    if settings.whatsapp == "fake":
        return accept("whatsapp", row.id, ttl), message
    number = (
        row.whatsapp_phone_number_id
        if channel == "school"
        else os.environ["META_PUBLIC_PHONE_NUMBER_ID"]
    )
    return send_meta(number, target.address, message), message
