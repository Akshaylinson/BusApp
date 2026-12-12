import asyncio
import secrets
from uuid import UUID

from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    HTTPException,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.auth import digest
from app.core.config import settings
from app.core.db import cache, one, scope, transaction
from app.core.monitoring import ws_count
from app.realtime.capacity import connection_slot
from app.transport.eta import eta_seconds, freshness

router = APIRouter(prefix="/school/tracking")
ws_router = APIRouter()
ENTITLEMENT = """ FROM tracking_grants k JOIN school_assignments a ON a.id=k.assignment_id AND a.tenant_id=k.tenant_id
    JOIN guardians g ON g.id=a.guardian_id AND g.verified AND g.consent AND NOT g.paused
    JOIN trips tr ON tr.id=k.trip_id AND tr.service_id=a.service_id AND tr.ended_at IS NULL
    JOIN tenants t ON t.id=tr.tenant_id AND t.enabled AND t.sector='SCHOOL'
    JOIN vehicles v ON v.id=tr.vehicle_id JOIN route_stops rs ON rs.id=a.occurrence_id JOIN stops s ON s.id=rs.stop_id
    WHERE (a.valid_from IS NULL OR a.valid_from<=tr.service_date) AND (a.valid_until IS NULL OR a.valid_until>=tr.service_date) AND k.expires_at>now() AND NOT EXISTS(SELECT 1 FROM school_holidays h WHERE h.day=tr.service_date AND h.tenant_id=t.id)"""


class Exchange(BaseModel):
    token: str = Field(min_length=24, max_length=120)


async def resolve(db, key, column):
    found = await one(
        db, f"SELECT tenant_id FROM tracking_keys WHERE {column}=:key", key=key
    )
    if not found:
        raise HTTPException(403, "Tracking access has expired")
    await scope(db, found.tenant_id)


@router.post("/exchange")
async def exchange(body: Exchange, response: Response):
    key = digest(body.token)
    async with transaction() as db:
        await resolve(db, key, "token_hash")
        grant = await one(
            db,
            "SELECT k.id,k.trip_id "
            + ENTITLEMENT
            + " AND k.token_hash=:key AND k.redeemed_at IS NULL FOR UPDATE OF k",
            key=key,
        )
        if not grant:
            raise HTTPException(403, "Tracking link unavailable")
        session = secrets.token_urlsafe(32)
        await db.execute(
            text(
                "UPDATE tracking_grants SET session_hash=:key,redeemed_at=now() WHERE id=:id"
            ),
            {"key": digest(session), "id": grant.id},
        )
    response.set_cookie(
        "school_tracking",
        session,
        httponly=True,
        samesite="strict",
        max_age=900,
        secure=settings.base_url.startswith("https://"),
        path="/",
    )
    return {"trip_id": grant.trip_id}


async def projection(trip, session):
    if not session:
        raise HTTPException(403, "Open an authorized school link")
    async with transaction() as db:
        key = digest(session)
        await resolve(db, key, "session_hash")
        row = await one(
            db,
            """SELECT tr.id AS trip_id,v.label,s.name AS stop,s.name_ml AS stop_ml,rs.id AS occurrence_id,
            tr.sequence AS version,tr.latitude,tr.longitude,tr.recorded_at AS last_updated_at,
            tr.progress_m,tr.speed_mps,rs.distance_m,tr.matched"""
            + ENTITLEMENT
            + " AND k.session_hash=:key AND tr.id=:trip",
            key=key,
            trip=trip,
        )
        if not row:
            raise HTTPException(403, "Tracking access has ended")
        health = freshness(row.last_updated_at)
        return {
            k: row[k]
            for k in (
                "trip_id",
                "label",
                "stop",
                "stop_ml",
                "occurrence_id",
                "version",
                "latitude",
                "longitude",
                "last_updated_at",
            )
        } | {
            "status": health,
            "eta_seconds": eta_seconds(row.distance_m, row.progress_m, row.speed_mps)
            if row.matched and health == "LIVE" and row.distance_m > row.progress_m
            else None,
        }


@router.get("/trips/{trip_id}/status")
async def status(trip_id: UUID, school_tracking: str | None = Cookie(None)):
    return await projection(trip_id, school_tracking)


@ws_router.websocket(
    "/ws/school/trips/{trip_id}", dependencies=[Depends(connection_slot)]
)
async def feed(ws: WebSocket, trip_id: UUID):
    from fastapi.encoders import jsonable_encoder

    accepted = False
    session = ws.cookies.get("school_tracking")
    try:
        await projection(trip_id, session)
        await ws.accept()
        accepted = True
        ws_count.labels("school").inc()
        async with cache.pubsub() as sub:
            await sub.subscribe(f"trip:{trip_id}")
            while True:
                await asyncio.wait_for(
                    ws.send_json(jsonable_encoder(await projection(trip_id, session))),
                    3,
                )
                await sub.get_message(ignore_subscribe_messages=True, timeout=5)
    except HTTPException:
        await ws.close(code=1008)
    except (WebSocketDisconnect, TimeoutError):
        return

    finally:
        if accepted:
            ws_count.labels("school").dec()
