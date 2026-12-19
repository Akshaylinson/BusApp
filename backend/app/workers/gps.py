"""Redis Streams consumer. Acknowledge only after the scoped SQL effects commit."""

import asyncio
import logging
import socket
from time import monotonic
from uuid import UUID

from redis.exceptions import RedisError, ResponseError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import cache, one, rows, transaction
from app.notifications.matching import approach_events
from app.transport.driver import Location
from app.transport.eta import freshness
from app.transport.gps import STREAM
from app.transport.progress import project, visits

GROUP = "gps-workers"
CONSUMER = socket.gethostname()
log = logging.getLogger(__name__)


async def process(tenant, trip_id, through):
    """Drain in validated sequence order even for reordered or reclaimed messages."""
    while True:
        async with transaction(tenant) as db:
            # Serialize consumers, without locking out HTTP checkpoint writes
            # during the expensive projection.
            await db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                {"key": "gps/" + str(trip_id)},
            )
            item = await one(
                db,
                """SELECT sequence,packet FROM gps_pending
                 WHERE trip_id=:id AND sequence<=:seq ORDER BY sequence LIMIT 1""",
                id=trip_id,
                seq=through,
            )
            if not item:
                return
            gps = Location.model_validate(item.packet)
            trip = await one(
                db, "SELECT * FROM trips WHERE id=:id AND ended_at IS NULL", id=trip_id
            )
            if trip:
                position = await project(db, trip, gps)
                previous = trip.progress_m or 0
                matched = (
                    position is not None
                    and position.offset_m <= max(90, gps.accuracy_m * 2)
                    and position.progress >= previous - 70
                )
                progress = (
                    max(previous, position.progress) if matched else trip.progress_m
                )
                speed = (
                    trip.speed_mps * 0.65 + gps.speed_mps * 0.35
                    if trip.speed_mps is not None
                    else gps.speed_mps
                )
                current = await one(
                    db,
                    """UPDATE trips SET progress_m=:progress,speed_mps=:speed,
                    matched=(:matched AND sequence=:seq),
                    last_matched_at=CASE WHEN :matched THEN :at ELSE last_matched_at END
                    WHERE id=:id AND ended_at IS NULL RETURNING sequence""",
                    progress=progress,
                    speed=speed,
                    matched=matched,
                    seq=gps.sequence,
                    at=gps.recorded_at,
                    id=trip.id,
                )
                if current and matched:
                    await visits(db, trip, gps, progress)
                    if freshness(gps.recorded_at) == "LIVE":
                        stops = await rows(
                            db,
                            "SELECT id,distance_m FROM route_stops WHERE route_id=:r ORDER BY sequence",
                            r=trip.route_id,
                        )
                        await approach_events(
                            db, trip, stops, progress, speed, gps.recorded_at
                        )
            await db.execute(
                text("DELETE FROM gps_pending WHERE trip_id=:id AND sequence=:seq"),
                {"id": trip_id, "seq": item.sequence},
            )
        if trip and current and current.sequence == item.sequence:
            await cache.publish(f"trip:{trip_id}", str(item.sequence))
        if item.sequence == through:
            return


async def recover():
    # An API crash between commit and XADD, Redis loss or stream trimming
    # cannot orphan a checkpoint. The normal path never needs this sweep.
    async with transaction() as db:
        tenants = await rows(db, "SELECT id FROM tenants")
    for tenant in tenants:
        async with transaction(tenant.id) as db:
            pending = await rows(
                db,
                """SELECT trip_id,sequence FROM gps_pending
                WHERE created_at<now()-interval '5 seconds' ORDER BY created_at LIMIT 100""",
            )
        for item in pending:
            await process(tenant.id, item.trip_id, item.sequence)


async def ensure_group():
    try:
        await cache.xgroup_create(STREAM, GROUP, id="0-0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def handle(messages):
    for message_id, fields in messages:
        try:
            await process(
                UUID(fields["tenant_id"]),
                UUID(fields["trip_id"]),
                int(fields["sequence"]),
            )
        except (KeyError, ValueError):
            log.warning("Invalid stream entry, falling back to database recovery")
        except SQLAlchemyError as exc:
            log.warning(
                "Retrying unacknowledged GPS entry after %s", type(exc).__name__
            )
            continue
        async with cache.pipeline() as pipe:
            pipe.xack(STREAM, GROUP, message_id)
            pipe.xdel(STREAM, message_id)
            await pipe.execute()


async def run():
    cursor = "0-0"
    while True:
        try:
            await ensure_group()
            check = 0
            while True:
                if monotonic() >= check:
                    claimed = await cache.xautoclaim(
                        STREAM, GROUP, CONSUMER, 5000, cursor, count=100
                    )
                    cursor = claimed[0]
                    await handle(claimed[1])
                    await recover()
                    await cache.set("health:gps:" + CONSUMER, "ok", ex=25)
                    check = monotonic() + 5
                for _, messages in await cache.xreadgroup(
                    GROUP, CONSUMER, {STREAM: ">"}, count=50, block=1000
                ):
                    await handle(messages)
        except (RedisError, SQLAlchemyError, OSError) as exc:
            log.warning("GPS worker retrying after %s", type(exc).__name__)
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(run())
