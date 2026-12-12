"""Write-path checks for the smoke script's disposable database."""

from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.scripts.replay import checked


def main():
    with httpx.Client(base_url="http://api:8000/api/v1") as client:
        token = checked(
            client.post(
                "/auth/login", json={"login": "admin2", "password": "local-transit"}
            )
        )["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        vehicle = checked(
            client.post("/admin/vehicles", json={"label": "Synthetic relief bus"})
        )
        assert (
            checked(client.get("/public/vehicles/" + vehicle["public_ref"]))["trip_id"]
            is None
        )
        service = {
            "driver_id": checked(client.get("/admin/drivers"))[0]["id"],
            "route_id": checked(client.get("/admin/routes"))[0]["id"],
            "vehicle_id": vehicle["id"],
            "departure": "22:00",
        }
        departure = checked(client.post("/admin/services", json=service))["id"]
        day = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        checked(
            client.post(
                f"/admin/services/{departure}/exceptions", json={"service_date": day}
            )
        )
        token = checked(
            client.post(
                "/auth/login", json={"login": "driver2", "password": "local-transit"}
            )
        )["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        assert departure not in {
            s["service_id"] for s in checked(client.get("/driver/services/today"))
        }
        assert (
            client.post(
                "/driver/trips/start",
                json={"service_id": departure, "vehicle_id": vehicle["id"]},
            ).status_code
            == 403
        )
    print("Verified vehicle registration, service creation and cancellation.")


if __name__ == "__main__":
    main()
