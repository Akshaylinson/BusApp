"""A worker outage spanning a restart must never deliver an expired arrival alert."""

import sys
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text

from app.scripts.replay import checked
from app.scripts.seed import uid
from tests.scenario_journeys import engine, gps, local, login, start

TENANT = str(uid("t1/tenant"))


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
                "departure": "23:55",
            },
        )
    )["id"]
    trip = start(driver, 1, service)
    p = local()
    p.headers["Authorization"] = (
        "Bearer " + checked(p.post("/passengers/register"))["access_token"]
    )
    inst = str(uuid4())
    checked(
        p.post(
            "/passengers/devices",
            json={"installation_id": inst, "fcm_token": "demo-" + inst},
        )
    )
    checked(
        p.post(
            "/passengers/journeys",
            json={"trip_id": trip, "destination_id": str(uid("t1/1"))},
        )
    )
    gps(driver, trip, 1)
    for _ in range(100):
        if checked(p.get(f"/public/trips/{trip}/status"))["confidence"] == "estimated":
            break
        time.sleep(0.1)
    else:
        raise AssertionError("GPS worker did not process checkpoint")
    with engine.begin() as db:
        db.execute(text("SELECT set_config('transit.tenant',:t,true)"), {"t": TENANT})
        job = db.execute(
            text(
                "SELECT o.id FROM outbox o JOIN stop_events e ON e.id=o.event_id WHERE e.trip_id=:trip AND o.status IN ('pending','leased')"
            ),
            {"trip": trip},
        ).scalar_one()
        # Advance this fixture's expiry before the worker returns.
        db.execute(
            text("UPDATE outbox SET expires_at=:expiry WHERE id=:id"),
            {"id": job, "expiry": datetime.now(UTC) - timedelta(seconds=1)},
        )
    print(
        "Verified durable undelivered job on an active trip with the FCM worker stopped."
    )


def verify():
    with engine.begin() as db:
        db.execute(text("SELECT set_config('transit.tenant',:t,true)"), {"t": TENANT})
        result = (
            db.execute(
                text("""SELECT tr.id,tr.sequence,o.status,o.provider_ref,v.public_ref FROM trips tr JOIN vehicles v ON v.id=tr.vehicle_id
            JOIN stop_events e ON e.trip_id=tr.id JOIN outbox o ON o.event_id=e.id WHERE tr.ended_at IS NULL""")
            )
            .mappings()
            .one()
        )
    assert result.status == "expired" and result.provider_ref is None
    trip = str(result.id)
    p = local()
    assert checked(p.get("/public/vehicles/" + result.public_ref))["trip_id"] == trip
    assert (
        checked(p.get(f"/public/trips/{trip}/status"))["version"]
        == result.sequence
        == 1
    )
    admin, _ = login("admin1")
    checked(admin.post(f"/admin/trips/{trip}/cancel"))
    assert p.get(f"/public/trips/{trip}/status").status_code == 404
    print(
        "Verified active GPS checkpoint recovery, expired job suppression and administrative trip cancellation."
    )


if __name__ == "__main__":
    {"prepare": prepare, "verify": verify}[sys.argv[1]]()
