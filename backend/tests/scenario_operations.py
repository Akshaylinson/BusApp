"""Exercise a newly onboarded synthetic operator, including a loop and a replacement bus."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from math import ceil
from time import perf_counter, sleep
from uuid import uuid4

from sqlalchemy import text
from websockets.sync.client import connect

from app.scripts.replay import checked
from tests.scenario_journeys import engine, local, login


def load_check(client, driver, trip, tenant, stop):
    for _ in range(3):
        with local() as passenger:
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
            checked(
                passenger.post(
                    "/passengers/journeys",
                    json={"trip_id": trip, "destination_id": stop},
                )
            )

    def observe_delivery():
        peak = 0
        deadline = perf_counter() + 12
        with engine.connect() as db:
            while perf_counter() < deadline:
                with db.begin():
                    db.execute(
                        text("SELECT set_config('transit.tenant',:t,true)"),
                        {"t": tenant},
                    )
                    capacity = db.execute(
                        text(
                            "SELECT count(*),current_setting('max_connections')::int FROM pg_stat_activity WHERE backend_type='client backend'"
                        )
                    ).one()
                    peak = max(peak, capacity[0])
                    delays = (
                        db.execute(
                            text("""SELECT extract(epoch FROM(o.accepted_at-e.created_at))*1000
                        FROM outbox o JOIN stop_events e ON e.id=o.event_id
                        WHERE e.trip_id=:trip AND o.status='fake_accepted'"""),
                            {"trip": trip},
                        )
                        .scalars()
                        .all()
                    )
                if len(delays) == 3:
                    return [float(x) for x in delays], peak, capacity[1]
                sleep(0.05)
        raise AssertionError("Missing fake worker receipts")

    def timed(path):
        before = perf_counter()
        assert client.get(path).is_success
        return (perf_counter() - before) * 1000

    def track():
        times = []
        with connect(f"ws://gateway/ws/public/trips/{trip}", open_timeout=6) as socket:
            socket.recv(timeout=5)
            for seq in range(1, 7):
                before = perf_counter()
                checked(
                    driver.post(
                        f"/driver/trips/{trip}/location",
                        json={
                            "longitude": 76.31,
                            "latitude": 10.04,
                            "speed_mps": 0,
                            "accuracy_m": 7,
                            "sequence": seq,
                            "recorded_at": datetime.now(UTC).isoformat(),
                        },
                    )
                )
                while json.loads(socket.recv(timeout=8))["version"] < seq:
                    pass
                times.append((perf_counter() - before) * 1000)
        return times

    with ThreadPoolExecutor(max_workers=8) as pool:
        receipts = pool.submit(observe_delivery)
        gps = pool.submit(track)
        requests = list(
            pool.map(
                timed, ["/public/buses/search", f"/public/trips/{trip}/status"] * 30
            )
        )
        samples = gps.result()
        deliveries, peak_connections, max_connections = receipts.result()

    def metrics(values):
        values = sorted(values)
        return {
            "samples": len(values),
            **{
                f"p{p}_ms": round(values[ceil(p * len(values) / 100) - 1], 1)
                for p in (50, 95, 99)
            },
        }

    print(
        "Synthetic load "
        + json.dumps(
            {
                "read_concurrency": 6,
                "errors": 0,
                "http": metrics(requests),
                "fake_alert": metrics(deliveries),
                "db_client_connections_peak": peak_connections,
                "db_max_connections": max_connections,
                "gps_to_websocket": metrics(samples),
            }
        ),
        flush=True,
    )


def main():
    platform, _ = login("platform")
    institution = checked(
        platform.post(
            "/platform/tenants",
            json={
                "name": "Loop Demo Transit",
                "sector": "PRIVATE_OPERATOR",
                "login": "loop-admin",
                "password": "local-transit",
            },
        )
    )["id"]
    admin, _ = login("loop-admin")
    ids = []
    coords = [[76.31, 10.04], [76.315, 10.043]]
    for i, (lon, lat) in enumerate(coords):
        ids.append(
            checked(
                platform.post(
                    "/platform/stops",
                    json={
                        "name": f"Loop stop {i}",
                        "name_ml": "സ്റ്റോപ്പ്",
                        "locality": "Synthetic district",
                        "aliases": [f"loop-alias-{i}"],
                        "latitude": lat,
                        "longitude": lon,
                    },
                )
            )["id"]
        )
    assert (
        checked(admin.get("/public/stops", params={"q": "loop-alias-0"}))[0]["id"]
        == ids[0]
    )
    route = checked(
        admin.post(
            "/admin/routes",
            json={
                "name": "Synthetic loop",
                "direction": "outbound",
                "coordinates": [*coords, coords[0]],
                "stop_ids": [*ids, ids[0]],
            },
        )
    )["id"]
    stops = checked(admin.get(f"/admin/routes/{route}"))["stops"]
    assert stops[0]["id"] != stops[-1]["id"] and stops[-1]["distance_m"] > 1000
    buses = [
        checked(admin.post("/admin/vehicles", json={"label": f"Loop bus {i}"}))
        for i in range(2)
    ]
    driver_id = checked(
        admin.post(
            "/admin/drivers", json={"login": "loop-driver", "password": "local-transit"}
        )
    )["id"]
    body = {
        "vehicle_id": buses[0]["id"],
        "driver_id": driver_id,
        "route_id": route,
        "departure": "11:30",
    }
    assert admin.post("/admin/services", json=body).status_code == 422
    checked(admin.post(f"/admin/routes/{route}/publish"))
    future = checked(
        admin.post("/admin/services", json={**body, "valid_from": "2099-01-01"})
    )["id"]
    previous = checked(admin.get(f"/admin/routes/{route}"))
    lineage = {
        "name": "Updated loop",
        "direction": "outbound",
        "coordinates": previous["shape"]["coordinates"],
        "stop_ids": [s["stop_id"] for s in previous["stops"]],
    }
    second = checked(admin.post("/admin/routes", json={**lineage, "parent_id": route}))
    third = checked(
        admin.post("/admin/routes", json={**lineage, "parent_id": second["id"]})
    )
    fourth = checked(admin.post("/admin/routes", json={**lineage, "parent_id": route}))
    assert [second["version"], third["version"], fourth["version"]] == [2, 3, 4]
    assert checked(admin.get(f"/admin/routes/{route}")) == previous
    service = checked(admin.post("/admin/services", json=body))["id"]
    bus = buses[1]
    checked(
        admin.patch(
            f"/admin/services/{service}",
            json={"driver_id": driver_id, "vehicle_id": bus["id"]},
        )
    )
    assert "<svg" in admin.get(f"/operator/vehicles/{bus['id']}/qr").text
    replacement = checked(admin.post(f"/operator/vehicles/{bus['id']}/qr"))[
        "public_ref"
    ]
    assert admin.get("/public/vehicles/" + bus["public_ref"]).status_code == 404
    driver, _ = login("loop-driver")
    assert future not in {
        s["service_id"] for s in checked(driver.get("/driver/services/today"))
    }
    trip = checked(
        driver.post(
            "/driver/trips/start", json={"vehicle_id": bus["id"], "service_id": service}
        )
    )["trip_id"]
    assert checked(admin.get("/public/vehicles/" + replacement))["trip_id"] == trip
    assert checked(driver.get(f"/driver/trips/{trip}/session"))["active"]
    load_check(admin, driver, trip, institution, stops[1]["id"])
    # Model the clock having crossed local midnight for a trip that is still running.
    with engine.begin() as db:
        db.execute(
            text("SELECT set_config('transit.tenant',:t,true)"), {"t": institution}
        )
        db.execute(
            text("UPDATE trips SET service_date=service_date-1 WHERE id=:id"),
            {"id": trip},
        )
        db.execute(
            text(
                "UPDATE services SET valid_until=(now() AT TIME ZONE 'Asia/Kolkata')::date-1 WHERE id=:id"
            ),
            {"id": service},
        )
    assert any(
        s["trip_id"] == trip for s in checked(driver.get("/driver/services/today"))
    )
    assert (
        checked(
            driver.post(
                "/driver/trips/start",
                json={"vehicle_id": bus["id"], "service_id": service},
            )
        )["trip_id"]
        == trip
    )
    assert any(s["trip_id"] == trip for s in checked(admin.get("/public/buses/search")))
    checked(driver.post(f"/driver/trips/{trip}/end"))
    assert not checked(driver.get(f"/driver/trips/{trip}/session"))["active"]
    dates = {
        "period_start": date.today().isoformat(),
        "period_end": date.today().isoformat(),
    }
    prefix = f"/platform/tenants/{institution}"
    checked(
        platform.put(
            prefix + "/subscription",
            json={
                **dates,
                "plan_name": "Trial",
                "vehicle_fee_minor": 100,
                "included_units": 4,
                "budget_minor": 100,
            },
        )
    )
    for _ in range(2):
        checked(
            platform.post(
                prefix + "/reconcile",
                json={
                    **dates,
                    "reference": "demo-invoice",
                    "cost_minor": 120,
                    "units": 2,
                },
            )
        )
    plan = checked(admin.get("/admin/billing/subscription"))
    assert (
        plan["over_budget"]
        and plan["reconciled_cost_minor"] == 120
        and plan["reconciled_units"] == 2
    )
    checked(platform.patch(prefix, json={"enabled": False}))
    assert admin.get("/admin/billing/subscription").status_code == 401
    print(
        "Verified operator onboarding, ordered repeated stops, draft publishing, reassignment, QR rotation, driver session recovery, reconciled budget and suspension."
    )


if __name__ == "__main__":
    main()
