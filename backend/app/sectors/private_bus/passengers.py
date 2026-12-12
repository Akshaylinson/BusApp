import secrets
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.auth import bearer, digest, limit
from app.core.config import settings
from app.core.db import one, rows, scope, transaction
from app.core.secrets import seal
from app.transport.eta import eta_seconds, freshness

from .discovery import active_scope

router = APIRouter(prefix="/passengers")


async def account(key=Depends(bearer)):
    async with transaction() as db:
        result = await one(
            db, "SELECT id FROM passenger_accounts WHERE secret_hash=:key", key=key
        )
    if not result:
        raise HTTPException(401, "Passenger credential required")
    return result.id


@router.post("/register", status_code=201)
async def register(request: Request):
    await limit("register:" + request.client.host, 30)
    token = secrets.token_urlsafe(32)
    async with transaction() as db:
        result = await one(
            db,
            "INSERT INTO passenger_accounts(secret_hash) VALUES(:key) RETURNING id",
            key=digest(token),
        )
    return {"account_id": result.id, "access_token": token}


class Device(BaseModel):
    installation_id: UUID
    fcm_token: str = Field(min_length=4, max_length=4096)


@router.post("/devices")
async def device(data: Device, owner=Depends(account)):
    if (settings.fcm == "fake") != data.fcm_token.startswith("demo-"):
        raise HTTPException(422, "Device token does not match provider mode")
    try:
        async with transaction() as db:
            item = await one(
                db,
                """INSERT INTO devices(account_id,installation_id,token,token_hash) VALUES(:owner,:inst,:token,:hash)
                ON CONFLICT(installation_id) DO UPDATE SET token=EXCLUDED.token,token_hash=EXCLUDED.token_hash
                WHERE devices.account_id=EXCLUDED.account_id RETURNING id""",
                owner=owner,
                inst=data.installation_id,
                token=seal(data.fcm_token),
                hash=digest(data.fcm_token),
            )
            if not item:
                raise HTTPException(409, "Installation unavailable")
            return item
    except IntegrityError:
        raise HTTPException(409, "Device token unavailable") from None


class Journey(BaseModel):
    trip_id: UUID
    destination_id: UUID
    purpose: Literal["pickup", "dropoff"] = "dropoff"


@router.post("/journeys")
async def subscribe(data: Journey, owner=Depends(account)):
    async with transaction() as db:
        await active_scope(db, data.trip_id)
        row = await one(
            db,
            """SELECT tr.id,tr.route_id,tr.tenant_id,tr.recorded_at,tr.progress_m,tr.speed_mps,
                   tr.matched,s.distance_m,(SELECT count(*) FROM route_stops prior
                   WHERE prior.route_id=tr.route_id AND prior.sequence<s.sequence
                   AND prior.distance_m>tr.progress_m) AS intervening
                   FROM trips tr JOIN route_stops s ON s.route_id=tr.route_id
            WHERE tr.id=:trip AND tr.ended_at IS NULL AND s.id=:occ AND (tr.progress_m IS NULL OR tr.progress_m<s.distance_m)
            FOR UPDATE OF tr""",
            trip=data.trip_id,
            occ=data.destination_id,
        )
        if not row:
            raise HTTPException(409, "Destination unavailable")
        journey = await one(
            db,
            """INSERT INTO journeys(tenant_id,route_id,trip_id,occurrence_id,account_id,purpose)
            VALUES(:tenant,:route,:trip,:occ,:owner,:purpose) ON CONFLICT(account_id,trip_id,occurrence_id,purpose)
            DO UPDATE SET expires_at=NULL RETURNING id""",
            tenant=row.tenant_id,
            route=row.route_id,
            trip=row.id,
            occ=data.destination_id,
            owner=owner,
            purpose=data.purpose,
        )

        if row.matched and freshness(row.recorded_at) == "LIVE":
            eta = eta_seconds(
                row.distance_m, row.progress_m, row.speed_mps, row.intervening
            )
            if 30 <= eta <= settings.threshold:
                # An eligible GPS event may predate this subscription. Attach only
                # this account's devices while the destination is still upcoming.
                await db.execute(
                    text("""INSERT INTO outbox(tenant_id,event_id,channel,recipient_id,purpose,expires_at)
                    SELECT e.tenant_id,e.id,'fcm',d.id,:purpose,CAST(:at AS timestamptz)+make_interval(secs=>:ttl)
                    FROM stop_events e CROSS JOIN devices d WHERE e.trip_id=:trip
                    AND e.occurrence_id=:occ AND d.account_id=:owner ON CONFLICT DO NOTHING"""),
                    {
                        "purpose": data.purpose,
                        "at": row.recorded_at,
                        "ttl": min(eta, settings.alert_ttl),
                        "trip": row.id,
                        "occ": data.destination_id,
                        "owner": owner,
                    },
                )
        return journey


@router.get("/journeys")
async def journeys(owner=Depends(account)):
    async with transaction() as db:
        result = []
        for t in await rows(db, "SELECT DISTINCT tenant_id FROM public_vehicles"):
            await scope(db, t.tenant_id)
            result.extend(
                await rows(
                    db,
                    """SELECT j.id,j.trip_id,s.name AS destination,v.public_ref,v.label
                FROM journeys j JOIN route_stops rs ON rs.id=j.occurrence_id JOIN stops s ON s.id=rs.stop_id
                JOIN trips tr ON tr.id=j.trip_id JOIN vehicles v ON v.id=tr.vehicle_id
                WHERE j.account_id=:a AND j.expires_at IS NULL""",
                    a=owner,
                )
            )
        return result


@router.delete("/account")
async def remove(owner=Depends(account)):
    async with transaction() as db:
        await db.execute(
            text("DELETE FROM passenger_accounts WHERE id=:a"), {"a": owner}
        )
    return {"deleted": True}


class Language(BaseModel):
    language: Literal["en", "ml"]


@router.patch("/preferences")
async def preferences(body: Language, owner=Depends(account)):
    async with transaction() as db:
        await db.execute(
            text("UPDATE passenger_accounts SET language=:lang WHERE id=:id"),
            {"lang": body.language, "id": owner},
        )
    return body


@router.delete("/devices/{installation_id}")
async def forget(installation_id: UUID, owner=Depends(account)):
    async with transaction() as db:
        await db.execute(
            text("DELETE FROM devices WHERE account_id=:a AND installation_id=:i"),
            {"a": owner, "i": installation_id},
        )
    return {"deleted": True}


@router.delete("/journeys/{identifier}")
async def cancel(identifier: UUID, owner=Depends(account)):
    async with transaction() as db:
        for t in await rows(
            db, "SELECT id FROM tenants WHERE sector='PRIVATE_OPERATOR'"
        ):
            await scope(db, t.id)
            item = await one(
                db,
                "DELETE FROM journeys WHERE account_id=:a AND id=:id RETURNING id",
                a=owner,
                id=identifier,
            )
            if item:
                return item
    raise HTTPException(404, "Journey unavailable")
