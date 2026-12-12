"""Acceptance scenarios for a fresh, isolated Compose project after the baseline replay."""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import create_engine, text
from websockets.sync.client import connect

from app.core.config import settings
from app.scripts.replay import checked
from app.scripts.seed import STATIONS, uid

engine = create_engine(settings.database)


def local():
    return httpx.Client(base_url="http://api:8000/api/v1", timeout=8)


def login(name):
    c = local()
    auth = checked(
        c.post("/auth/login", json={"login": name, "password": "local-transit"})
    )
    c.headers["Authorization"] = "Bearer " + auth["access_token"]
    return c, auth


def start(driver, n, service):
    return checked(
        driver.post(
            "/driver/trips/start",
            json={"service_id": str(service), "vehicle_id": str(uid(f"t{n}/bus"))},
        )
    )["trip_id"]


def gps(driver, trip, n):
    _, _, x, y = STATIONS[0 if n % 2 else -1]
    checked(
        driver.post(
            f"/driver/trips/{trip}/location",
            json={
                "longitude": x,
                "latitude": y,
                "accuracy_m": 8,
                "speed_mps": 15,
                "sequence": 1,
                "recorded_at": datetime.now(UTC).isoformat(),
            },
        )
    )


def chat(channel, sender, message):
    mid = str(uuid4())
    body = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "metadata": {"phone_number_id": "demo-" + channel},
                                "messages": [
                                    {
                                        "id": mid,
                                        "from": sender,
                                        "text": {"body": message},
                                    }
                                ],
                            }
                        }
                    ]
                }
            ]
        }
    ).encode()
    sig = hmac.new(b"synthetic-app-secret", body, hashlib.sha256).hexdigest()
    with httpx.Client() as c:
        r = c.post(
            "http://api:8000/webhooks/whatsapp",
            content=body,
            headers={"X-Hub-Signature-256": "sha256=" + sig},
        )
        assert checked(r) == {"received": 1, "new": 1}
    for _ in range(60):
        with engine.connect() as db:
            result = db.execute(
                text(
                    "SELECT content FROM chat_replies WHERE channel=:c AND message_id=:m"
                ),
                {"c": channel, "m": mid},
            ).scalar()
            if result:
                return result
        time.sleep(0.15)
    raise AssertionError("Conversation reply timed out")


def accepted(admin, trip, channel, count):
    for _ in range(60):
        usage = checked(admin.get("/admin/billing/usage", params={"trip_id": trip}))
        hits = sum(
            r["units"]
            for r in usage
            if r["channel"] == channel and r["status"] == "fake_accepted"
        )
        if hits == count:
            return
        time.sleep(0.2)
    raise AssertionError(f"{channel} expected {count} receipts, got {usage}")


def commuter():
    driver, auth = login("driver2")
    admin, _ = login("admin2")
    p = local()
    other = local()
    trip = None
    try:
        for client in (p, other):
            token = checked(client.post("/passengers/register"))["access_token"]
            client.headers["Authorization"] = "Bearer " + token
        installation = str(uuid4())
        checked(
            p.post(
                "/passengers/devices",
                json={
                    "installation_id": installation,
                    "fcm_token": "demo-" + installation,
                },
            )
        )
        service = str(uid("t2/service"))
        pickup = str(uid("t2/1"))
        destination = str(uid("t2/2"))
        prefs = {
            "service_id": service,
            "pickup_id": pickup,
            "destination_id": destination,
            "weekdays": 127,
        }
        saved = checked(p.post("/passengers/regular-journeys", json=prefs))
        assert checked(p.post("/passengers/regular-journeys", json=prefs)) == saved
        path = "/passengers/regular-journeys/" + saved["id"]
        assert other.delete(path).status_code == 404
        assert p.post(path + "/confirm").status_code == 409
        checked(p.post(path + "/skip-today"))
        assert (
            checked(p.get("/passengers/regular-journeys"))[0]["daily_state"]
            == "skipped"
        )
        assert p.patch(path, json={**prefs, "version": 88}).status_code == 409
        trip = start(driver, 2, service)
        updated = checked(
            driver.post("/auth/refresh", json={"refresh_token": auth["refresh_token"]})
        )
        assert driver.get("/auth/me").status_code == 401
        assert (
            driver.post(
                "/auth/refresh", json={"refresh_token": auth["refresh_token"]}
            ).status_code
            == 401
        )
        driver.headers["Authorization"] = "Bearer " + updated["access_token"]
        # One-time pickup remains eligible on a skipped regular journey.
        checked(
            p.post(
                "/passengers/journeys",
                json={"trip_id": trip, "destination_id": pickup, "purpose": "pickup"},
            )
        )
        assert (
            "destination" in chat("public", "demo-guardian", "BOARD KL-DEMO-02").lower()
        )
        assert "YES" in chat("public", "demo-guardian", "3")
        assert "active" in chat("public", "demo-guardian", "YES")
        gps(driver, trip, 2)
        accepted(admin, trip, "fcm", 1)
        accepted(admin, trip, "whatsapp", 1)
        checked(p.post(path + "/confirm"))
        accepted(admin, trip, "fcm", 2)
        with engine.connect() as db:
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"),
                {"t": str(uid("t2/tenant"))},
            )
            jobs = db.execute(
                text("""SELECT o.purpose,o.payload FROM outbox o JOIN stop_events e ON e.id=o.event_id
               WHERE channel='fcm' AND trip_id=:tr"""),
                {"tr": trip},
            ).all()
            assert {j.purpose for j in jobs} == {"pickup", "dropoff"} and len(jobs) == 2
            assert all(
                j.payload["android"]["priority"] == "HIGH"
                and j.payload["apns"]["headers"]["apns-priority"] == "10"
                for j in jobs
            )
        edited = checked(p.patch(path, json={**prefs, "version": 1, "paused": True}))
        assert (
            edited["version"] == 2
            and checked(p.get("/passengers/regular-journeys"))[0]["paused"]
        )
        checked(driver.post(f"/driver/trips/{trip}/end"))
        jobs_trip = trip
        trip = None
        assert (
            checked(p.get("/passengers/journeys")) == []
            and len(checked(p.get("/passengers/regular-journeys"))) == 1
        )
        # Move only this synthetic trip beyond the retention period, then execute the real cleanup task.
        from app.workers.tasks import cleanup

        with engine.begin() as db:
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"),
                {"t": str(uid("t2/tenant"))},
            )
            db.execute(
                text(
                    "UPDATE journeys SET expires_at=now()-interval '6 days' WHERE trip_id=:id"
                ),
                {"id": jobs_trip},
            )
            db.execute(
                text(
                    "UPDATE wa_journeys SET ended_at=now()-interval '6 days' WHERE trip_id=:id"
                ),
                {"id": jobs_trip},
            )
        cleanup()
        with engine.begin() as db:
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"),
                {"t": str(uid("t2/tenant"))},
            )
            for table in ("journeys", "wa_journeys"):
                assert (
                    db.execute(
                        text(f"SELECT count(*) FROM {table} WHERE trip_id=:trip"),
                        {"trip": jobs_trip},
                    ).scalar_one()
                    == 0
                )
        assert len(checked(p.get("/passengers/regular-journeys"))) == 1
        checked(p.delete(path))
    finally:
        if trip:
            driver.post(f"/driver/trips/{trip}/end")
        for c in (p, other):
            c.delete("/passengers/account")
            c.close()
        driver.close()
        admin.close()
    print(
        "Verified recurring skip/confirm/pause, session rotation, late eligibility, overlapping pickup deduplication and QR destination conversation."
    )


def school():
    a, _ = login("admin3")
    b, _ = login("admin4")
    d, _ = login("driver3")
    other, _ = login("driver4")
    parent = local()
    trips = []
    try:
        service = checked(
            a.post(
                "/admin/services",
                json={
                    "route_id": str(uid("t3/route")),
                    "vehicle_id": str(uid("t3/bus")),
                    "driver_id": str(uid("t3/driver")),
                    "departure": "09:00",
                },
            )
        )["id"]
        upload = {"csv_text": "reference,display_name\nSYN-101,Anu\nSYN-102,Manu"}
        assert (
            checked(a.post("/school/students/import/preview", json=upload))["valid"]
            == 2
        )
        assert (
            checked(a.post("/school/students/import/commit", json=upload))["imported"]
            == 2
        )
        checked(a.post("/school/students/import/commit", json=upload))
        for ref in ["SYN-101", "SYN-102"]:
            checked(
                a.post(
                    "/school/assignments",
                    json={
                        "reference": ref,
                        "guardian_id": str(uid("t3/guardian")),
                        "service_id": service,
                        "occurrence_id": str(uid("t3/1")),
                    },
                )
            )
        t = start(d, 3, service)
        trips.append((d, t))
        u = start(other, 4, uid("t4/service"))
        trips.append((other, u))
        menu = chat("school", "demo-guardian", "TRACK")
        assert (
            "Anu" in menu and "Manu" in menu and "Hillview" in menu and "Orchid" in menu
        )
        assert "Anu" not in chat("school", "unknown-synthetic", "TRACK")
        # Menu order is school-name then student-name; select a specific entitlement.
        number = next(line.split(".")[0] for line in menu.splitlines() if "Anu" in line)
        link = chat("school", "demo-guardian", number)
        token = link.split("#")[-1]
        assert (
            checked(parent.post("/school/tracking/exchange", json={"token": token}))[
                "trip_id"
            ]
            == t
        )
        assert (
            parent.post("/school/tracking/exchange", json={"token": token}).status_code
            == 403
        )
        assert parent.get(f"/school/tracking/trips/{u}/status").status_code == 403
        gps(d, t, 3)
        accepted(a, t, "whatsapp", 1)
        status = checked(parent.get(f"/school/tracking/trips/{t}/status"))
        assert (
            status["stop"] == "Market Junction"
            and "students" not in status
            and status["status"] == "LIVE"
        )
        with connect(
            "ws://api:8000/ws/school/trips/" + t,
            additional_headers={
                "Cookie": "school_tracking=" + parent.cookies["school_tracking"]
            },
        ) as ws:
            assert json.loads(ws.recv(timeout=5))["trip_id"] == t
            checked(a.post("/school/guardians/" + str(uid("t3/guardian")) + "/revoke"))
            from websockets.exceptions import ConnectionClosed

            try:
                for _ in range(4):
                    ws.recv(timeout=8)
            except ConnectionClosed as e:
                assert e.rcvd.code == 1008
            else:
                raise AssertionError("Guardian feed survived revocation")
        assert parent.get(f"/school/tracking/trips/{t}/status").status_code == 403
        checked(
            a.post(
                "/school/guardians", json={"contact": "demo-guardian", "consent": True}
            )
        )
        checked(a.post("/school/guardians/" + str(uid("t3/guardian")) + "/verify"))
        assert parent.get(f"/school/tracking/trips/{t}/status").status_code == 403
        for c, trip in trips:
            checked(c.post(f"/driver/trips/{trip}/end"))
        trips.clear()
        checked(
            a.post(
                "/school/calendar",
                json={
                    "day": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
                    "reason": "Demo holiday",
                },
            )
        )
        assert checked(d.get("/driver/services/today")) == []
    finally:
        for c, trip in trips:
            c.post(f"/driver/trips/{trip}/end")
        for c in (a, b, d, other, parent):
            c.close()
    print(
        "Verified CSV import, multi-school and sibling menus, one-use tracking exchange, scoped WebSocket revocation, sibling grouping and holiday suppression."
    )


if __name__ == "__main__":
    commuter()
    school()
