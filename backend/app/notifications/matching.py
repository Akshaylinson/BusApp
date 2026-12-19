from sqlalchemy import text

from app.core.config import settings
from app.core.db import one
from app.transport.eta import eta_seconds


async def approach_events(db, trip, stops, progress, speed, recorded):
    for index, stop in enumerate(s for s in stops if s.distance_m > progress):
        eta = eta_seconds(stop.distance_m, progress, speed, index)
        if eta < 10 or eta > settings.threshold:
            continue
        event = await one(
            db,
            """INSERT INTO stop_events(tenant_id,trip_id,route_id,occurrence_id,eta_seconds)
            VALUES(:tenant,:trip,:route,:occ,:eta) ON CONFLICT DO NOTHING RETURNING id""",
            tenant=trip.tenant_id,
            trip=trip.id,
            route=trip.route_id,
            occ=stop.id,
            eta=eta,
        )
        if not event:
            continue
        await db.execute(
            text("""INSERT INTO outbox(tenant_id,event_id,channel,recipient_id,purpose,expires_at)
            SELECT :tenant,:event,channel,recipient_id,purpose,CAST(:recorded AS timestamptz)+make_interval(secs=>:ttl)
            FROM eligible_recipients WHERE trip_id=:trip AND occurrence_id=:occ ON CONFLICT DO NOTHING"""),
            {
                "tenant": trip.tenant_id,
                "event": event.id,
                "trip": trip.id,
                "occ": stop.id,
                "service": trip.service_id,
                "recorded": recorded,
                "ttl": min(eta, settings.alert_ttl),
            },
        )


async def enqueue_current(db, service_id, *, owner=None, wa_recipient=None):
    """Attach newly eligible recipients to an already observed, still-useful approach."""
    if owner is None and wa_recipient is None:
        return
    from app.core.db import rows
    from app.transport.eta import freshness

    # While a raw fix awaits projection, use the last confirmed estimate
    # only to queue the job. Delivery waits and rechecks the latest match.
    events = await rows(
        db,
        """SELECT e.id,e.tenant_id,e.trip_id,e.occurrence_id,tr.last_matched_at AS recorded_at,tr.progress_m,tr.speed_mps,s.distance_m,
        (SELECT count(*) FROM route_stops p WHERE p.route_id=tr.route_id AND p.sequence<s.sequence AND p.distance_m>tr.progress_m) intervening
        FROM trips tr JOIN stop_events e ON e.trip_id=tr.id JOIN route_stops s ON s.id=e.occurrence_id
        WHERE tr.service_id=:s AND tr.ended_at IS NULL AND tr.progress_m<s.distance_m
        AND (tr.matched OR EXISTS (SELECT 1 FROM gps_pending gp WHERE gp.trip_id=tr.id AND gp.sequence=tr.sequence))
        FOR UPDATE OF tr""",
        s=service_id,
    )
    for event in events:
        eta = eta_seconds(
            event.distance_m, event.progress_m, event.speed_mps, event.intervening
        )
        if freshness(event.recorded_at) != "LIVE" or not (
            (10 <= eta <= 600) if wa_recipient else (30 <= eta <= settings.threshold)
        ):
            continue
        await db.execute(
            text("""INSERT INTO outbox(tenant_id,event_id,channel,recipient_id,purpose,expires_at)
            SELECT :t,:event,channel,recipient_id,purpose,CAST(:at AS timestamptz)+make_interval(secs=>:ttl)
            FROM eligible_recipients WHERE trip_id=:trip AND occurrence_id=:occ
            AND ((channel='fcm' AND recipient_id IN (SELECT id FROM devices WHERE account_id=:owner))
            OR (channel='whatsapp' AND recipient_id=:wa)) ON CONFLICT DO NOTHING"""),
            {
                "t": event.tenant_id,
                "event": event.id,
                "at": event.recorded_at,
                "ttl": min(eta, settings.alert_ttl),
                "trip": event.trip_id,
                "occ": event.occurrence_id,
                "owner": owner,
                "wa": wa_recipient,
            },
        )
