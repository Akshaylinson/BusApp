import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import AwareDatetime, BaseModel, Field
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.audit.records import record
from app.core.auth import limit, require
from app.core.config import settings
from app.core.db import cache, one, rows, transaction
from app.notifications.matching import approach_events
from app.transport.contracts import AcceptedLocation, Assignment, Started
from app.transport.eta import distance_m
from app.transport.progress import project, visits

router = APIRouter(prefix="/driver")
driver = require("driver")
TODAY = "(now() AT TIME ZONE t.timezone)::date"
ELIGIBLE = f"""NOT s.archived AND (s.valid_from IS NULL OR s.valid_from<={TODAY}) AND (s.valid_until IS NULL OR s.valid_until>={TODAY}) AND NOT EXISTS (SELECT 1 FROM school_holidays h WHERE h.tenant_id=s.tenant_id AND h.day={TODAY}) AND s.weekdays & (1 << (extract(isodow FROM {TODAY})::int-1)) <> 0
    AND NOT EXISTS (SELECT 1 FROM cancellations c WHERE c.service_id=s.id AND c.service_date={TODAY})"""


class Start(BaseModel):
    service_id: UUID
    vehicle_id: UUID


class Location(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(gt=0, le=70)
    speed_mps: float = Field(default=7, ge=0, le=45)
    heading_deg: float | None = Field(default=None, ge=0, le=360)
    sequence: int = Field(ge=0, le=2**53 - 1)
    recorded_at: AwareDatetime


@router.get("/services/today", response_model=list[Assignment])
@router.get("/assignments", response_model=list[Assignment])
async def assignments(user=Depends(driver)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            f"""SELECT s.id AS service_id,s.vehicle_id,v.label,r.name,s.departure,
            tr.id AS trip_id,tr.ended_at FROM services s JOIN vehicles v ON s.vehicle_id=v.id
            JOIN routes r ON r.id=s.route_id JOIN tenants t ON t.id=s.tenant_id
            LEFT JOIN LATERAL(SELECT tr.id,tr.ended_at,tr.service_date FROM trips tr WHERE tr.service_id=s.id
                AND (tr.ended_at IS NULL OR tr.service_date={TODAY}) ORDER BY (tr.ended_at IS NULL) DESC LIMIT 1) tr ON true
            WHERE s.driver_id=:driver AND (({ELIGIBLE}) OR (tr.service_date<{TODAY} AND tr.ended_at IS NULL)) ORDER BY s.departure""",
            driver=user.id,
        )


@router.post("/trips/start", response_model=Started)
async def start(data: Start, user=Depends(driver)):
    try:
        async with transaction(user.tenant_id) as db:
            await db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:service,0))"),
                {"service": str(data.service_id)},
            )
            service = await one(
                db,
                f"""SELECT s.*, {TODAY} AS today FROM services s
                JOIN tenants t ON t.id=s.tenant_id WHERE s.id=:s AND s.vehicle_id=:v AND s.driver_id=:d
                AND (({ELIGIBLE}) OR EXISTS(SELECT 1 FROM trips tr WHERE tr.service_id=s.id AND tr.ended_at IS NULL
                AND tr.service_date<{TODAY}))""",
                s=data.service_id,
                v=data.vehicle_id,
                d=user.id,
            )
            if not service:
                raise HTTPException(
                    403, "Service or vehicle is unavailable for this driver"
                )
            existing = await one(
                db,
                """SELECT id,ended_at,session_id FROM trips WHERE service_id=:s AND
                (ended_at IS NULL OR service_date=:today) ORDER BY (ended_at IS NULL) DESC LIMIT 1""",
                s=service.id,
                today=service.today,
            )
            if existing:
                if existing.ended_at or existing.session_id != user.session_id:
                    raise HTTPException(
                        409, "Departure completed or active on another session"
                    )
                return {"trip_id": existing.id}
            trip = await one(
                db,
                """INSERT INTO trips(tenant_id,service_id,route_id,vehicle_id,driver_id,session_id,service_date)
                VALUES(:t,:s,:r,:v,:d,:session,:today) RETURNING id""",
                t=user.tenant_id,
                s=service.id,
                r=service.route_id,
                v=service.vehicle_id,
                d=user.id,
                session=user.session_id,
                today=service.today,
            )
            await record(db, user, "trip.started", trip.id)
            return {"trip_id": trip.id}
    except IntegrityError:
        raise HTTPException(409, "Vehicle or driver is already active") from None


async def locked_trip(db, trip_id, user):
    trip = await one(
        db,
        """SELECT * FROM trips WHERE id=:id AND driver_id=:driver
        AND session_id=:session FOR UPDATE""",
        id=trip_id,
        driver=user.id,
        session=user.session_id,
    )
    if not trip:
        raise HTTPException(404, "Trip unavailable")
    return trip


@router.get("/trips/{trip_id}/session")
async def current_session(trip_id: UUID, user=Depends(driver)):
    async with transaction(user.tenant_id) as db:
        trip = await locked_trip(db, trip_id, user)
        return {"trip_id": trip.id, "active": trip.ended_at is None}


async def publish(trip_id, sequence, snapshot):
    # A post-commit writer can race a later GPS update or trip end. Fence by sequence.
    try:
        await cache.eval(
            """local prev=redis.call('HGET',KEYS[1],'seq')
            if prev and tonumber(prev)>=tonumber(ARGV[1]) then return 0 end
            redis.call('HSET',KEYS[1],'seq',ARGV[1],'snapshot',ARGV[2])
            redis.call('EXPIRE',KEYS[1],600)
            redis.call('PUBLISH',KEYS[1],ARGV[1]) return 1""",
            1,
            f"trip:{trip_id}",
            sequence,
            json.dumps(jsonable_encoder(snapshot)),
        )
    except RedisError:
        # The committed checkpoint remains authoritative. Subscribers resync on heartbeat.
        pass


@router.post("/trips/{trip_id}/location", response_model=AcceptedLocation)
async def location(trip_id: UUID, gps: Location, user=Depends(driver)):
    await limit("gps:" + str(user.session_id), 90)
    async with transaction(user.tenant_id) as db:
        trip = await locked_trip(db, trip_id, user)
        if trip.ended_at:
            raise HTTPException(409, "Trip has ended")
        age = (datetime.now(UTC) - gps.recorded_at).total_seconds()
        if not -5 <= age <= settings.live_age or gps.recorded_at < trip.started_at:
            raise HTTPException(422, "GPS timestamp is outside the live window")
        if gps.sequence <= trip.sequence or (
            trip.recorded_at and gps.recorded_at <= trip.recorded_at
        ):
            raise HTTPException(409, "GPS update is out of order")
        if trip.recorded_at:
            elapsed = (gps.recorded_at - trip.recorded_at).total_seconds()
            if (
                distance_m(trip.latitude, trip.longitude, gps.latitude, gps.longitude)
                > elapsed * 45 + 70
            ):
                raise HTTPException(422, "Implausible GPS movement")
        position = await project(db, trip, gps)
        previous = trip.progress_m or 0
        matched = (
            position is not None
            and position.offset_m <= max(90, gps.accuracy_m * 2.0)
            and position.progress >= previous - 70
        )
        progress = max(previous, position.progress) if matched else trip.progress_m
        speed = (
            (trip.speed_mps * 0.65 + gps.speed_mps * 0.35)
            if trip.speed_mps is not None
            else gps.speed_mps
        )
        await db.execute(
            text("""UPDATE trips SET sequence=:seq, recorded_at=:at,latitude=:lat,longitude=:lon,
            progress_m=:progress,speed_mps=:speed,matched=:matched,
            last_matched_at=CASE WHEN :matched THEN :at ELSE last_matched_at END WHERE id=:id"""),
            {
                "seq": gps.sequence,
                "at": gps.recorded_at,
                "lat": gps.latitude,
                "lon": gps.longitude,
                "progress": progress,
                "speed": speed,
                "matched": matched,
                "id": trip_id,
            },
        )
        near = False
        if matched:
            stops = await rows(
                db,
                "SELECT id,distance_m FROM route_stops WHERE route_id=:r ORDER BY sequence",
                r=trip.route_id,
            )
            near = any(0 < s.distance_m - progress < 500 for s in stops)
            await visits(db, trip, gps, progress)
            await approach_events(db, trip, stops, progress, speed, gps.recorded_at)
    snapshot = {**gps.model_dump(), "progress_m": progress, "matched": matched}
    await publish(trip_id, gps.sequence, snapshot)
    return {
        "interval_seconds": 30 if gps.speed_mps < 0.6 else 5 if near else 10,
        "sequence": gps.sequence,
        "matched": matched,
        "progress_m": progress,
    }


async def finish(db, trip_id, state):
    await db.execute(
        text("""UPDATE trips SET ended_at=now(),final_state=:state,latitude=NULL,longitude=NULL,
        progress_m=NULL,matched=false,recorded_at=NULL,last_matched_at=NULL WHERE id=:id"""),
        {"id": trip_id, "state": state},
    )
    await db.execute(
        text(
            "UPDATE journeys SET expires_at=now() WHERE trip_id=:id AND expires_at IS NULL"
        ),
        {"id": trip_id},
    )
    await db.execute(
        text("""UPDATE outbox SET status='cancelled' WHERE status IN ('pending','leased')
        AND event_id IN (SELECT id FROM stop_events WHERE trip_id=:id)"""),
        {"id": trip_id},
    )
    await db.execute(
        text(
            "UPDATE wa_journeys SET ended_at=now() WHERE trip_id=:id AND ended_at IS NULL"
        ),
        {"id": trip_id},
    )


@router.post("/trips/{trip_id}/end")
async def end(trip_id: UUID, user=Depends(driver)):
    async with transaction(user.tenant_id) as db:
        trip = await locked_trip(db, trip_id, user)
        if not trip.ended_at:
            await finish(db, trip_id, "COMPLETED")
            await record(db, user, "trip.ended", trip_id)
    await publish(trip_id, 2**53, {"ended": True})
    return {"state": "COMPLETED"}


class Batch(BaseModel):
    locations: list[Location] = Field(min_length=1, max_length=100)


@router.post("/trips/{trip_id}/locations/batch")
async def offline_batch(trip_id: UUID, body: Batch, user=Depends(driver)):
    # Raw GPS history is disabled. Acknowledge offline points without promoting
    # them to a live checkpoint or creating retrospective stop events.
    async with transaction(user.tenant_id) as db:
        trip = await locked_trip(db, trip_id, user)
        if trip.ended_at:
            raise HTTPException(409, "Trip has ended")
        if any(p.recorded_at > datetime.now(UTC) for p in body.locations):
            raise HTTPException(422, "Future replay timestamp")
    return {"acknowledged": len(body.locations), "live_updates": 0}
