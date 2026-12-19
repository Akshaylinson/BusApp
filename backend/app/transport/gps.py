"""Publish raw fixes only after the scoped checkpoint and recovery row commit."""

import json
import logging

from redis.exceptions import RedisError

from app.core.config import settings
from app.core.db import cache

STREAM = "gps:processing"
log = logging.getLogger(__name__)

# Enqueue even when a newer post-commit publisher won the race. Consumers
# serialize work per trip. Never let a late publisher rewind the live view.
PUBLISH = """
local prev=redis.call('HGET',KEYS[1],'seq')
if prev and tonumber(prev)>=tonumber(ARGV[1]) then return 0 end
redis.call('HSET',KEYS[1],'seq',ARGV[1],'snapshot',ARGV[2])
redis.call('PEXPIREAT',KEYS[1],ARGV[3])
local old=redis.call('GET',KEYS[2])
if not old or cjson.decode(old).started_at_us <= tonumber(ARGV[4]) then
    redis.call('SET',KEYS[2],ARGV[2],'PXAT',ARGV[3])
end
redis.call('PUBLISH',KEYS[1],ARGV[1])
return 1
"""


async def publish(trip, gps):
    fields = {
        "tenant_id": str(trip.tenant_id),
        "trip_id": str(trip.id),
        "lat": gps.latitude,
        "lng": gps.longitude,
        "speed": gps.speed_mps,
        "heading": gps.heading_deg if gps.heading_deg is not None else "",
        "accuracy": gps.accuracy_m,
        "recorded_at": gps.recorded_at.isoformat(),
        "sequence": gps.sequence,
    }
    started = int(trip.started_at.timestamp() * 1_000_000)
    snapshot = json.dumps(
        {
            **gps.model_dump(mode="json"),
            "trip_id": str(trip.id),
            "started_at_us": started,
        }
    )
    expires = int((gps.recorded_at.timestamp() + settings.offline_age) * 1000)
    try:
        async with cache.pipeline() as pipeline:
            pipeline.eval(
                PUBLISH,
                2,
                f"trip:{trip.id}",
                f"vehicle:{trip.vehicle_id}:location",
                gps.sequence,
                snapshot,
                expires,
                started,
            )
            pipeline.xadd(STREAM, fields, maxlen=10000, approximate=False)
            await pipeline.execute()
    except RedisError:
        log.warning("GPS handoff interrupted, pending checkpoint will be recovered")


async def close_feed(trip_id, vehicle_id):
    try:
        await cache.eval(
            """
            redis.call('HSET',KEYS[1],'seq',ARGV[1],'snapshot','{"ended":true}')
            redis.call('EXPIRE',KEYS[1],ARGV[3])
            local old=redis.call('GET',KEYS[2])
            if old and cjson.decode(old).trip_id==ARGV[2] then redis.call('DEL',KEYS[2]) end
            redis.call('PUBLISH',KEYS[1],ARGV[1])
        """,
            2,
            f"trip:{trip_id}",
            f"vehicle:{vehicle_id}:location",
            2**53,
            str(trip_id),
            settings.offline_age + 6,
        )
    except RedisError:
        log.warning("Trip closed in PostgreSQL while Redis unavailable")
