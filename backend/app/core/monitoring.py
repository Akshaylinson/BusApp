import json
import logging
from time import perf_counter

from fastapi import APIRouter, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from app.core.db import rows, scope, transaction

router = APIRouter()
requests = Counter(
    "transit_http_requests", "Completed HTTP requests", ["method", "route", "status"]
)
latency = Histogram("transit_http_request_seconds", "API response latency", ["route"])
active = Gauge("transit_active_trips", "Currently running trips")
pending = Gauge(
    "transit_outbox_jobs",
    "Notification jobs by channel and state",
    ["channel", "state"],
)
age = Gauge("transit_oldest_pending_seconds", "Age of oldest unaccepted notification")
gps_age = Gauge(
    "transit_max_active_gps_age_seconds", "Oldest active GPS checkpoint age"
)
ws_count = Gauge("transit_websocket_connections", "Open authorized feeds", ["sector"])
log = logging.getLogger("uvicorn.error")


def observe(request, response, started):
    route = getattr(request.scope.get("route"), "path", "unmatched")
    duration = perf_counter() - started
    requests.labels(request.method, route, response.status_code).inc()
    latency.labels(route).observe(duration)
    if not route.startswith("/health/"):
        log.info(
            json.dumps(
                {
                    "request_id": request.state.request_id,
                    "route": route,
                    "method": request.method,
                    "status": response.status_code,
                    "ms": round(duration * 1000, 1),
                }
            )
        )


@router.get("/metrics", include_in_schema=False)
async def metrics():
    totals = {}
    trips = 0
    oldest = 0
    max_gps = 0
    async with transaction() as db:
        for tenant in await rows(db, "SELECT id FROM tenants"):
            await scope(db, tenant.id)
            for r in await rows(
                db,
                "SELECT count(*) n,max(extract(epoch FROM now()-coalesce(recorded_at,started_at))) gps FROM trips WHERE ended_at IS NULL",
            ):
                trips += r.n
                max_gps = max(max_gps, float(r.gps or 0))
            for r in await rows(
                db,
                """SELECT channel,status,count(*) n,max(extract(epoch FROM now()-e.created_at)) age FROM outbox o
                JOIN stop_events e ON e.id=o.event_id GROUP BY channel,status""",
            ):
                k = (r.channel, r.status)
                totals[k] = totals.get(k, 0) + r.n
                if r.status in {"pending", "leased"}:
                    oldest = max(oldest, float(r.age or 0))
    active.set(trips)
    age.set(oldest)
    gps_age.set(max_gps)
    pending.clear()
    for (ch, state), value in totals.items():
        pending.labels(ch, state).set(value)
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
