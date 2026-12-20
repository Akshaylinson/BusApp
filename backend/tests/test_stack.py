"""Black-box tests against the local Compose API and its non-owner DB role."""

import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.scripts.seed import uid


@pytest.fixture
def client():
    with httpx.Client(
        base_url=os.getenv("API_ORIGIN", "http://api:8000") + "/api/v1"
    ) as c:
        yield c


def sign_in(c, login):
    r = c.post("/auth/login", json={"login": login, "password": "local-transit"})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_rls_real_postgis():
    engine = create_engine(settings.database)
    with engine.begin() as db:
        assert db.scalar(text("SELECT current_user")) == "transit_app"
        assert db.scalar(text("SELECT postgis_version()"))
        assert not db.scalar(
            text(
                "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname=current_user"
            )
        )
        assert db.scalar(text("SELECT count(*) FROM vehicles")) == 0
        db.execute(
            text("SELECT set_config('transit.tenant',:t,true)"),
            {"t": str(uid("t1/tenant"))},
        )
        assert (
            db.scalar(
                text("SELECT count(*) FROM vehicles WHERE tenant_id<>:t"),
                {"t": uid("t1/tenant")},
            )
            == 0
        )
        assert db.scalar(text("SELECT count(*) FROM vehicles")) >= 1
    with engine.begin() as db:
        assert db.scalar(text("SELECT count(*) FROM vehicles")) == 0
    engine.dispose()


def test_fleet_and_driver_scope(client):
    assert client.get("/admin/fleet/live").status_code == 401
    admin = sign_in(client, "admin1")
    fleet = client.get("/admin/fleet/live", headers=admin).json()
    assert "KL-DEMO-01" in {b["public_ref"] for b in fleet}
    assert "KL-DEMO-02" not in {b["public_ref"] for b in fleet}
    assert client.get("/school/guardians", headers=admin).status_code == 403
    driver = sign_in(client, "driver2")
    assert client.get("/admin/fleet/live", headers=driver).status_code == 403
    assert (
        client.post(
            "/driver/trips/start",
            headers=driver,
            json={
                "service_id": str(uid("t1/service")),
                "vehicle_id": str(uid("t1/bus")),
            },
        ).status_code
        == 403
    )
    assert client.post("/auth/logout", headers=driver).is_success
    assert client.get("/auth/me", headers=driver).status_code == 401


def test_public_order_and_sector_boundary(client):
    en = client.get("/public/stops", params={"q": "Market"}).json()
    ml = client.get("/public/stops", params={"q": "മാർക്കറ്റ്"}).json()
    assert len(en) == 1 and ml == en
    params = {
        "pickup_id": str(uid("public/East Fort")),
        "destination_id": str(uid("public/North Stand")),
    }
    found = client.get("/public/buses/search", params=params).json()
    # Completed departures rightfully disappear for this service day.
    assert all(
        x["direction"] == "outbound" and x["public_ref"] == "KL-DEMO-01" for x in found
    )
    assert client.get("/public/services/" + str(uid("t3/service"))).status_code == 404
    assert client.get("/public/vehicles/KL-DEMO-03").status_code == 404
    assert (
        client.get("/public/services/" + str(uid("t1/service"))).json()["stops"][1][
            "name"
        ]
        == "Market Junction"
    )
    assert (
        client.get(
            "/public/buses/search",
            params={**params, "destination_id": params["pickup_id"]},
        ).status_code
        == 422
    )


def test_device_ownership_and_account_deletion(client):
    tokens = [
        client.post("/passengers/register").json()["access_token"] for _ in range(2)
    ]
    a, b = ({"Authorization": "Bearer " + s} for s in tokens)
    body = {"installation_id": str(uuid4()), "fcm_token": "demo-" + str(uuid4())}
    try:
        first = client.post("/passengers/devices", headers=a, json=body)
        assert first.status_code == 200
        body["fcm_token"] += "-refresh"
        assert (
            client.post("/passengers/devices", headers=a, json=body).json()
            == first.json()
        )
        assert (
            client.post("/passengers/devices", headers=b, json=body).status_code == 409
        )
    finally:
        for header in (a, b):
            assert client.delete("/passengers/account", headers=header).is_success
    assert client.get("/passengers/journeys", headers=a).status_code == 401


def test_signed_channel_receipts(client):
    import hashlib
    import hmac
    import json

    origin = str(client.base_url).split("/api/v1")[0]
    url = origin + "/webhooks/whatsapp"

    def body(phone, message):
        return json.dumps(
            {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "metadata": {"phone_number_id": phone},
                                    "messages": [
                                        {"id": message, "from": "synthetic-sender"}
                                    ],
                                }
                            }
                        ]
                    }
                ]
            }
        ).encode()

    def send(content):
        sig = hmac.new(
            os.getenv("META_DEMO_APP_SECRET", "synthetic-app-secret").encode(),
            content,
            hashlib.sha256,
        ).hexdigest()
        return client.post(
            url, content=content, headers={"X-Hub-Signature-256": "sha256=" + sig}
        )

    message = str(uuid4())
    assert client.post(url, content=body("demo-school", message)).status_code == 403
    for phone in ["demo-school", "demo-school4", "demo-public"]:
        assert send(body(phone, message)).json() == {"received": 1, "new": 1}
        assert send(body(phone, message)).json() == {"received": 1, "new": 0}
    assert send(body("unknown", message)).status_code == 403


def test_service_creation_rejects_foreign_assignment(client):
    headers = sign_in(client, "admin1")
    r = client.post(
        "/admin/services",
        headers=headers,
        json={
            "route_id": str(uid("t1/route")),
            "vehicle_id": str(uid("t1/bus")),
            "driver_id": str(uid("t2/driver")),
            "departure": "08:00:00",
        },
    )
    assert r.status_code == 422


def test_staff_and_session_rls(client):
    from sqlalchemy import create_engine, text

    from app.core.auth import digest
    from app.core.config import settings
    from app.scripts.seed import uid

    token = client.post(
        "/auth/login", json={"login": "driver1", "password": "local-transit"}
    ).json()["access_token"]
    engine = create_engine(settings.database)
    try:
        with engine.begin() as db:
            assert db.execute(text("SELECT count(*) FROM staff")).scalar_one() == 0
            assert db.execute(text("SELECT count(*) FROM sessions")).scalar_one() == 0
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"),
                {"t": str(uid("t2/tenant"))},
            )
            assert not db.execute(
                text("SELECT 1 FROM staff WHERE login='driver1'")
            ).first()
            assert not db.execute(
                text("SELECT 1 FROM sessions WHERE secret_hash=:key"),
                {"key": digest(token)},
            ).first()
            assert db.execute(text("SELECT 1 FROM staff WHERE login='driver2'")).first()
    finally:
        engine.dispose()


def test_school_stop_import(client):
    path = "/school/stops/import/"
    a, b = sign_in(client, "admin3"), sign_in(client, "admin4")
    header = "reference,name,name_ml,locality,latitude,longitude\n"
    data = 'S1,"Bridge, West",പാലം,Kochi,10.04,76.25\nS2,Park,പാർക്ക്,Kochi,10,76'

    def send(step, content, who=a):
        return client.post(
            path + step, headers=who, json={"csv_text": header + content}
        )

    assert send("preview", data, sign_in(client, "admin1")).status_code == 403
    bad = data + "\nS1,Duplicate,പാലം,Kochi,10,76\nS3,Bad,പാലം,Kochi,91,76"
    assert [e["row"] for e in send("preview", bad).json()["errors"]] == [4, 5]
    assert send("commit", bad).status_code == 422
    assert send("preview", data).json() == {"valid": 2, "errors": [], "unchanged": 0}
    assert send("commit", data).json()["imported"] == 2
    assert send("commit", data).json() == {"imported": 0, "unchanged": 2}
    assert send("commit", data.replace("10.04", "10.01")).status_code == 422

    def imported(h):
        return [
            s
            for s in client.get("/admin/stops", headers=h).json()
            if s.get("reference") == "S1"
        ]

    assert not imported(b)
    assert imported(a)[0]["latitude"] == 10.04
    assert send("preview", data, b).json()["valid"] == 2
