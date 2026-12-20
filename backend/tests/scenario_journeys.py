"""Acceptance scenarios for a fresh, isolated Compose project after the baseline replay."""

import hashlib
import hmac
import json
import time
from contextlib import closing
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
    if n == 2:
        # About 24 seconds before Town Hall at 15 m/s.
        x, y = 76.2122, 10.5326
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
    if channel.startswith("school"):
        channel = str(uid("t4/tenant" if channel == "school4" else "t3/tenant"))
    for _ in range(60):
        with engine.begin() as db:
            if channel != "public":
                db.execute(
                    text("SELECT set_config('transit.tenant',:t,true)"), {"t": channel}
                )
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
        assert "Town Hall" in chat("public", "late-synthetic", "BOARD KL-DEMO-02")
        assert "YES" in chat("public", "late-synthetic", "1")
        assert "active" in chat("public", "late-synthetic", "YES")
        accepted(admin, trip, "whatsapp", 2)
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
            "Anu" in menu
            and "Manu" in menu
            and "Hillview" not in menu
            and "Orchid" in menu
        )
        assert "Anu" not in chat("school", "unknown-synthetic", "TRACK")
        other_menu = chat("school4", "demo-guardian", "TRACK")
        assert "Hillview" in other_menu and "Orchid" not in other_menu
        checked(b.put("/school/delivery", json={"notification_channel": "app"}))
        code = checked(b.post("/school/guardians/" + str(uid("t4/guardian")) + "/pair"))
        path = "/school/app/" + str(uid("t4/tenant"))
        with local() as app:
            assert (
                app.post(
                    "/school/app/" + str(uid("t3/tenant")) + "/pair", json=code
                ).status_code
                == 403
            )
            session = checked(app.post(path + "/pair", json=code))["session"]
            assert app.post(path + "/pair", json=code).status_code == 403
            app.headers["Authorization"] = "Bearer " + session
            checked(
                app.put(path + "/device", json={"token": "synthetic-school-device"})
            )
            (assignment,) = checked(app.get(path + "/trips"))
            assert assignment["trip_id"] == u and assignment["student_name"] == "Ravi"
            checked(
                b.post(
                    "/school/students",
                    json={"reference": "SYN-X", "display_name": "Devi"},
                )
            )
            extra = checked(
                b.post(
                    "/school/assignments",
                    json={
                        "reference": "SYN-X",
                        "guardian_id": str(uid("t4/guardian")),
                        "service_id": str(uid("t4/service")),
                        "occurrence_id": assignment["occurrence_id"],
                    },
                )
            )["id"]
            assert {x["student_name"] for x in checked(app.get(path + "/trips"))} == {
                "Ravi",
                "Devi",
            }
            saved = next(
                x for x in checked(b.get("/school/assignments")) if x["id"] == extra
            )
            assert (
                saved["student_name"] == "Devi" and saved["stop"] == assignment["stop"]
            )
            assert a.delete("/school/assignments/" + extra).status_code == 404
            checked(b.delete("/school/assignments/" + extra))
            assert checked(app.get(path + "/trips")) == [assignment]
            gps(other, u, 4)
            accepted(b, u, "fcm", 1)
            with connect(
                "ws://api:8000/ws/school/trips/"
                + u
                + "?tenant="
                + str(uid("t4/tenant"))
                + "&occurrence="
                + assignment["occurrence_id"],
                additional_headers={"Authorization": "Bearer " + session},
            ) as socket:
                view = json.loads(socket.recv(timeout=5))
                assert view["trip_id"] == u and "student_name" not in view
                assert (
                    view["coordinates"]
                    == checked(b.get("/admin/routes/" + str(uid("t4/route"))))["shape"][
                        "coordinates"
                    ]
                )
            checked(
                b.put("/school/delivery", json={"notification_channel": "whatsapp"})
            )
            assert app.get(path + "/trips").status_code == 403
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
        with engine.begin() as db:
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"),
                {"t": str(uid("t3/tenant"))},
            )
            ttl = db.scalar(
                text(
                    "SELECT extract(epoch FROM expires_at-now()) FROM tracking_grants WHERE trip_id=:trip"
                ),
                {"trip": t},
            )
            assert 5000 < ttl <= 5400
            db.execute(
                text(
                    "UPDATE tracking_grants SET expires_at=now()+interval '2 minutes' WHERE trip_id=:trip"
                ),
                {"trip": t},
            )
        refreshed = parent.get(f"/school/tracking/trips/{t}/status")
        assert "Max-Age=5400" in refreshed.headers["set-cookie"]
        status = checked(refreshed)
        assert (
            status["stop"] == "Market Junction"
            and "students" not in status
            and "student_name" not in status
            and len(status["coordinates"]) >= 2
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
        with closing(login("platform")[0]) as platform:
            data = {
                "notification_channel": "whatsapp",
                "whatsapp_phone_number_id": "123456789",
            }
            path = "/platform/tenants/" + str(uid("t3/tenant")) + "/delivery"
            assert a.put(path, json=data).status_code == 403
            checked(platform.put(path, json=data))
            duplicate = path.replace(str(uid("t3/tenant")), str(uid("t4/tenant")))
            assert platform.put(duplicate, json=data).status_code == 409
            assert checked(a.get("/school/delivery"))["provisioned"]
    finally:
        for c, trip in trips:
            c.post(f"/driver/trips/{trip}/end")
        for c in (a, b, d, other, parent):
            c.close()
    print(
        "Verified CSV import, isolated school menus, guardian pairing, school FCM and sibling menus, one-use tracking exchange, scoped WebSocket revocation, sibling grouping and holiday suppression."
    )


if __name__ == "__main__":
    commuter()
    school()
