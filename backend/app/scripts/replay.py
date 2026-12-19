"""Exercise the same HTTP, Redis, WebSocket and durable worker path as clients."""

import argparse
import os
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from redis import Redis
from websockets.sync.client import connect

from app.core.config import settings
from app.scripts.seed import uid


def checked(response):
    if response.is_error:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text}"
        )
    return response.json()


def run(school=False):
    if os.getenv("DEMO_MODE", "true").lower() != "true":
        raise RuntimeError("Synthetic replay requires DEMO_MODE=true")
    n = 3 if school else 1
    origin = os.getenv("API_ORIGIN", "http://api:8000")
    base = origin + "/api/v1"
    driver = httpx.Client(base_url=base, timeout=10)
    passenger = httpx.Client(base_url=base, timeout=10)
    admin = httpx.Client(base_url=base, timeout=10)
    cache = Redis.from_url(settings.redis, decode_responses=True)
    session_key = f"demo:simulator:{n}:session"
    trip = None
    try:
        token = cache.get(session_key)
        if token:
            driver.headers["Authorization"] = "Bearer " + token
        if not token or driver.get("/auth/me").status_code != 200:
            token = checked(
                driver.post(
                    "/auth/login",
                    json={"login": f"driver{n}", "password": "local-transit"},
                )
            )["access_token"]
            driver.headers["Authorization"] = "Bearer " + token
            cache.set(session_key, token, ex=12 * 3600)
        token = checked(
            admin.post(
                "/auth/login", json={"login": f"admin{n}", "password": "local-transit"}
            )
        )["access_token"]
        admin.headers["Authorization"] = "Bearer " + token
        services = checked(driver.get("/driver/services/today"))
        service = next(
            (s for s in services if s["service_id"] == str(uid(f"t{n}/service"))), None
        )
        if service is None:
            raise RuntimeError("The seeded departure is unavailable today")
        if service["ended_at"]:
            print(
                "Today's synthetic departure has already completed. Use make smoke for a fresh scenario."
            )
            return
        body = {k: service[k] for k in ("service_id", "vehicle_id")}
        trip = checked(driver.post("/driver/trips/start", json=body))["trip_id"]
        assert checked(driver.post("/driver/trips/start", json=body))["trip_id"] == trip
        path = f"/driver/trips/{trip}"
        assert any(
            v["trip_id"] == trip for v in checked(admin.get("/admin/fleet/live"))
        )
        if school:
            assert driver.get(f"/public/trips/{trip}/status").status_code == 404
        else:
            assert checked(driver.get("/public/vehicles/KL-DEMO-01"))["trip_id"] == trip
            token = checked(passenger.post("/passengers/register"))["access_token"]
            passenger.headers["Authorization"] = "Bearer " + token
            installation = str(uuid4())
            checked(
                passenger.post(
                    "/passengers/devices",
                    json={
                        "installation_id": installation,
                        "fcm_token": "demo-" + installation,
                    },
                )
            )
        start = datetime.now(UTC)
        gps = {
            "latitude": 10.523,
            "longitude": 76.229,
            "speed_mps": 7,
            "accuracy_m": 8,
            "sequence": int(start.timestamp() * 1000),
            "recorded_at": start.isoformat(),
        }
        checked(driver.post(path + "/location", json=gps))
        assert driver.post(path + "/location", json=gps).status_code == 409
        assert (
            driver.post(
                path + "/location",
                json={**gps, "recorded_at": (start - timedelta(minutes=5)).isoformat()},
            ).status_code
            == 422
        )
        assert cache.hget(f"trip:{trip}", "snapshot")
        if not school:
            # Subscribe after the first approach event, as a passenger scanning a
            # bus already in service would. Repetition must reuse the logical job.
            selection = {"trip_id": trip, "destination_id": str(uid("t1/1"))}
            saved = checked(passenger.post("/passengers/journeys", json=selection))
            assert (
                checked(passenger.post("/passengers/journeys", json=selection)) == saved
            )
            import json

            with connect(
                origin.replace("http", "ws", 1) + f"/ws/public/trips/{trip}"
            ) as ws:
                snapshot = json.loads(ws.recv(timeout=5))
                for _ in range(5):
                    if snapshot["confidence"] == "estimated":
                        break
                    snapshot = json.loads(ws.recv(timeout=5))
                assert (
                    snapshot["status"] == "LIVE"
                    and snapshot["stops"][1]["eta_seconds"] > 0
                )
                gps.update(
                    latitude=10.52302,
                    longitude=76.22892,
                    sequence=gps["sequence"] + 1,
                    recorded_at=datetime.now(UTC).isoformat(),
                )
                checked(driver.post(path + "/location", json=gps))
                for _ in range(4):
                    if json.loads(ws.recv(timeout=5))["version"] == gps["sequence"]:
                        break
                else:
                    raise AssertionError("WebSocket did not advance")
        deadline = time.monotonic() + 20
        channel = "whatsapp" if school else "fcm"
        while time.monotonic() < deadline:
            usage = checked(admin.get("/admin/billing/usage", params={"trip_id": trip}))
            if any(
                r["channel"] == channel
                and r["status"] == "fake_accepted"
                and r["units"] == 1
                for r in usage
            ):
                break
            time.sleep(0.3)
        else:
            raise AssertionError(f"No single fake {channel} acceptance: {usage}")
        print(
            f"Verified {channel} fake receipt, GPS ordering, ETA event and fleet for synthetic trip {trip}",
            flush=True,
        )
    finally:
        if trip:
            checked(driver.post(f"/driver/trips/{trip}/end"))
            assert driver.get(f"/public/trips/{trip}/status").status_code == 404
        if "Authorization" in passenger.headers:
            checked(passenger.delete("/passengers/account"))
        driver.close()
        passenger.close()
        admin.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--school", action="store_true")
    run(parser.parse_args().school)
