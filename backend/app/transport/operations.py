import secrets
from datetime import date, time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.audit.records import record
from app.core.auth import require
from app.core.db import one, rows, transaction

router = APIRouter(prefix="/admin")
admin = require("admin")


class Vehicle(BaseModel):
    label: str = Field(min_length=1, max_length=60, pattern=r"\S")


@router.get("/vehicles")
async def vehicles(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            "SELECT id,label,public_ref FROM vehicles WHERE NOT archived ORDER BY label",
        )


@router.post("/vehicles", status_code=201)
async def vehicle(body: Vehicle, user=Depends(admin)):
    try:
        async with transaction(user.tenant_id) as db:
            ref = (
                secrets.token_urlsafe(9) if user.sector == "PRIVATE_OPERATOR" else None
            )
            v = await one(
                db,
                "INSERT INTO vehicles(tenant_id,label,public_ref) VALUES(:t,:label,:ref) RETURNING id,label,public_ref",
                t=user.tenant_id,
                label=body.label.strip(),
                ref=ref,
            )
            await record(db, user, "vehicle.created", v.id)
            return v
    except IntegrityError:
        raise HTTPException(409, "Vehicle label already in use") from None


@router.get("/drivers")
async def drivers(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            "SELECT id,login FROM staff WHERE tenant_id=:t AND active AND role='driver' ORDER BY login",
            t=user.tenant_id,
        )


@router.get("/routes")
async def routes(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            "SELECT id,name,direction,version,state FROM routes WHERE state<>'archived' ORDER BY name",
        )


@router.get("/services")
async def services(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            """SELECT s.id,s.route_id,s.vehicle_id,s.driver_id,s.departure,s.weekdays,s.valid_from,s.valid_until,v.label,r.name AS route,d.login AS driver
            FROM services s JOIN routes r ON r.id=s.route_id JOIN vehicles v ON v.id=s.vehicle_id
            JOIN staff d ON d.id=s.driver_id WHERE NOT s.archived ORDER BY s.departure""",
        )


class Service(BaseModel):
    driver_id: UUID
    vehicle_id: UUID
    route_id: UUID
    departure: time
    weekdays: int = Field(default=127, ge=1, le=127)
    valid_from: date | None = None
    valid_until: date | None = None


@router.post("/services", status_code=201)
async def create_service(body: Service, user=Depends(admin)):
    if body.valid_from and body.valid_until and body.valid_until < body.valid_from:
        raise HTTPException(422, "Invalid service date range")
    async with transaction(user.tenant_id) as db:
        service = await one(
            db,
            """INSERT INTO services(tenant_id,driver_id,vehicle_id,route_id,departure,weekdays,valid_from,valid_until)
            SELECT :t,d.id,v.id,r.id,:departure,:weekdays,:valid_from,:valid_until FROM staff d, vehicles v, routes r
            WHERE NOT v.archived AND r.state='published' AND d.active AND d.tenant_id=:t AND d.role='driver' AND d.id=:driver_id AND v.id=:vehicle_id AND r.id=:route_id
            RETURNING id""",
            t=user.tenant_id,
            **body.model_dump(),
        )
        if not service:
            raise HTTPException(
                422, "Select a driver, route and vehicle from this fleet"
            )
        await record(db, user, "service.created", service.id)
        return service


class ExceptionDate(BaseModel):
    service_date: date


@router.post("/services/{service_id}/exceptions")
async def cancel_service(service_id: UUID, body: ExceptionDate, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:s,0))"),
            {"s": str(service_id)},
        )
        if not await one(db, "SELECT id FROM services WHERE id=:s", s=service_id):
            raise HTTPException(404, "Service unavailable")
        if await one(
            db,
            "SELECT id FROM trips WHERE service_id=:s AND service_date=:d",
            s=service_id,
            d=body.service_date,
        ):
            raise HTTPException(409, "Departure already started")
        await db.execute(
            text("""INSERT INTO cancellations(tenant_id,service_id,service_date)
            VALUES(:t,:s,:d) ON CONFLICT DO NOTHING"""),
            {"t": user.tenant_id, "s": service_id, "d": body.service_date},
        )
        await record(db, user, "service.cancelled", service_id)
        return {"cancelled": body.service_date}
