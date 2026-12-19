"""Synthetic checkpoint, push, recovery and age checks on an isolated stack."""

import json
import sys
import time
from datetime import UTC, datetime

from redis import Redis
from sqlalchemy import text
from websockets.sync.client import connect

from app.core.config import settings
from app.scripts.replay import checked
from app.scripts.seed import uid
from app.transport.gps import STREAM
from app.workers.gps import GROUP
from tests.scenario_journeys import engine, local, login, start

redis = Redis.from_url(settings.redis, decode_responses=True)
vehicle_key = f"vehicle:{uid('t1/bus')}:location"


def prepare():
    admin, _ = login("admin1")
    driver, _ = login("driver1")
    service = checked(
        admin.post(
            "/admin/services",
            json={
                "route_id": str(uid("t1/route")),
                "vehicle_id": str(uid("t1/bus")),
                "driver_id": str(uid("t1/driver")),
                "departure": "22:14",
            },
        )
    )["id"]
    trip = start(driver, 1, service)
    with connect(f"ws://api:8000/ws/public/trips/{trip}") as ws:
        assert json.loads(ws.recv(timeout=5))["position"] is None
        for seq, (fraction, speed, expected) in enumerate(
            [(0.64, 2, 30), (0.66, 5, 10), (0.71, 5, 5)], 1
        ):
            payload = {
                "latitude": 10.523 + fraction * 0.002,
                "longitude": 76.229 - fraction * 0.0085,
                "speed_mps": speed,
                "accuracy_m": 6,
                "sequence": seq,
                "recorded_at": datetime.now(UTC).isoformat(),
            }
            accepted = checked(
                driver.post(f"/driver/trips/{trip}/location", json=payload)
            )
            assert accepted["interval_seconds"] == expected, accepted
            assert accepted["matched"] is None
            while True:
                snap = json.loads(ws.recv(timeout=5))
                if snap["version"] == seq:
                    break
            assert (
                snap["position"]["latitude"] == payload["latitude"]
                and snap["confidence"] == "unknown"
            )
    assert 0 < redis.ttl(vehicle_key) <= settings.offline_age
    assert json.loads(redis.get(vehicle_key))["sequence"] == 3
    # Simulate a consumer dying after read and before acknowledgment.
    messages = redis.xreadgroup(GROUP, "failed-consumer", {STREAM: ">"}, count=100)
    assert len([m for _, m in messages[0][1] if m["trip_id"] == trip]) == 3
    print(
        "Verified 30/10/5 sampling, immediate raw WebSocket and Redis expiry with GPS worker stopped."
    )


def verify():
    admin, _ = login("admin1")
    p = local()
    trip = checked(p.get("/public/vehicles/KL-DEMO-01"))["trip_id"]
    path = f"/public/trips/{trip}/status"
    for _ in range(120):
        data = checked(p.get(path))
        if (
            data["confidence"] == "estimated"
            and not redis.xpending(STREAM, GROUP)["pending"]
        ):
            break
        time.sleep(0.15)
    else:
        raise AssertionError("Pending GPS not recovered")
    assert data["version"] == 3 and data["stops"][1]["eta_seconds"] > 0
    for age, state in [
        (settings.live_age + 1, "DELAYED"),
        (settings.offline_age + 1, "OFFLINE"),
    ]:
        with engine.begin() as db:
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"),
                {"t": str(uid("t1/tenant"))},
            )
            db.execute(
                text(
                    "UPDATE trips SET recorded_at=now()-make_interval(secs=>:age) WHERE id=:id"
                ),
                {"age": age, "id": trip},
            )
        with connect(f"ws://api:8000/ws/public/trips/{trip}") as ws:
            for snap in [checked(p.get(path)), json.loads(ws.recv(timeout=5))]:
                assert snap["status"] == state and snap["confidence"] == "unknown"
                if state == "DELAYED":
                    assert snap["stale"] and snap["position"] == data["position"]
                else:
                    assert (
                        snap["position"]
                        is snap["latitude"]
                        is snap["longitude"]
                        is None
                    )
    checked(admin.post(f"/admin/trips/{trip}/cancel"))
    assert not redis.exists(vehicle_key)
    print(
        "Verified GPS reclaim, derived ETA, delayed warning and offline coordinate removal on both transports."
    )


if __name__ == "__main__":
    {"prepare": prepare, "verify": verify}[sys.argv[1]]()
