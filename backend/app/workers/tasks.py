import json
import os
import random
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial

from celery import Celery
from celery.signals import heartbeat_sent, worker_ready
from google.auth.exceptions import GoogleAuthError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.notifications.providers.delivery import DeliveryError, send, send_meta

celery = Celery("transit", broker=settings.redis)
celery.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "scheduler-heartbeat": {
            "task": "transit.heartbeat",
            "schedule": 10,
            "options": {"queue": "maintenance", "expires": 15},
        },
        "daily-retention": {
            "task": "transit.cleanup",
            "schedule": 86400,
            "options": {"queue": "maintenance"},
        },
    },
)
engine = create_engine(settings.database, pool_pre_ping=True, hide_parameters=True)


@celery.task(name="transit.heartbeat", ignore_result=True)
def heartbeat():
    with Redis.from_url(settings.redis) as redis:
        redis.set("health:scheduler", "1", ex=40)


def set_scope(db, t):
    db.execute(text("SELECT set_config('transit.tenant',:t,true)"), {"t": str(t)})


def tenants():
    with engine.connect() as db:
        return db.execute(text("SELECT id FROM tenants")).scalars().all()


def retry_state(error, attempts, expiry, now):
    delay = max(
        getattr(error, "delay", 0),
        min(60, 2 ** min(6, attempts)) + random.uniform(0, 1),
    )
    when = now + timedelta(seconds=delay)
    retry = getattr(error, "retry", True) and attempts < 6
    return (
        ("pending" if when < expiry else "expired", when)
        if retry
        else ("permanent_failure", now)
    )


quota_cache = Redis.from_url(settings.redis)


@worker_ready.connect
@heartbeat_sent.connect
def worker_health(**kwargs):
    try:
        quota_cache.set("health:worker:" + socket.gethostname(), "1", ex=25)
    except RedisError:
        # The health probe will fail until the broker and event loop recover.
        pass


def note_provider_failure(channel, error):
    if not error.retry:
        return
    # Count transient responses across workers. Local quota checks never count here.
    quota_cache.eval(
        """local n=redis.call('INCR',KEYS[1])
        if n==1 then redis.call('EXPIRE',KEYS[1],30) end
        local delay=tonumber(ARGV[1])
        if n>=5 then delay=math.max(delay,15) end
        if delay>redis.call('TTL',KEYS[2]) and delay>0 then redis.call('SET',KEYS[2],'1','EX',delay) end""",
        2,
        "provider:failures:" + channel,
        "provider:cooldown:" + channel,
        error.delay,
    )


def rate_limit(channel, tenant, sender=None):
    r = quota_cache
    bucket = sender or channel
    remaining = r.ttl("provider:cooldown:" + bucket)
    if remaining > 0:
        raise DeliveryError(retry=True, delay=remaining)
    for key, limit in [
        (bucket, int(os.getenv(channel.upper() + "_RATE_LIMIT_PER_SEC", "100"))),
        (str(tenant) + channel, int(os.getenv("TENANT_RATE_LIMIT_PER_SEC", "25"))),
    ]:
        n = r.eval(
            "local n=redis.call('INCR',KEYS[1]);if n==1 then redis.call('EXPIRE',KEYS[1],1) end;return n",
            1,
            "quota:" + key,
        )
        if n > limit:
            raise DeliveryError(retry=True, delay=1)


@celery.task(name="transit.deliver")
def deliver(tenant, job):
    with engine.begin() as db:
        set_scope(db, tenant)
        row = (
            db.execute(
                text("""SELECT o.*,tr.ended_at,tr.recorded_at,tr.matched,tr.progress_m,
            EXISTS(SELECT 1 FROM gps_pending gp WHERE gp.trip_id=tr.id AND gp.sequence=tr.sequence) AS processing,
            r.direction,rs.distance_m,s.name,s.name_ml,tr.speed_mps,v.label,v.public_ref,tr.id AS trip_id,e.occurrence_id,tr.service_id,t.enabled,t.whatsapp_phone_number_id FROM outbox o
            JOIN stop_events e ON e.id=o.event_id JOIN trips tr ON tr.id=e.trip_id JOIN routes r ON r.id=tr.route_id
            JOIN route_stops rs ON rs.id=e.occurrence_id JOIN stops s ON s.id=rs.stop_id JOIN vehicles v ON v.id=tr.vehicle_id JOIN tenants t ON t.id=o.tenant_id
            WHERE o.id=:job AND o.status='leased' FOR UPDATE OF o"""),
                {"job": job},
            )
            .mappings()
            .first()
        )
        if not row:
            return
        now = datetime.now(UTC)
        ttl = int((row.expires_at - now).total_seconds())
        ref = None
        payload = None
        next_attempt = now
        if ttl <= 0:
            status = "expired"
        elif row.processing and not row.ended_at and row.enabled:
            # A fresh raw fix invalidated the previous ETA. Wait for its match.
            db.execute(
                text("""UPDATE outbox SET status='pending',lease_until=NULL,
                next_attempt_at=now()+interval '1 second' WHERE id=:id"""),
                {"id": job},
            )
            return
        elif (
            not row.enabled
            or row.ended_at
            or not row.matched
            or not row.recorded_at
            or (now - row.recorded_at).total_seconds() > settings.live_age
            or row.progress_m >= row.distance_m
        ):
            status = "cancelled"
        else:
            eligible = db.execute(
                text("""SELECT 1 FROM eligible_recipients WHERE trip_id=:trip AND occurrence_id=:occ
                AND channel=:channel AND recipient_id=:recipient AND purpose=:purpose"""),
                {
                    "trip": row.trip_id,
                    "occ": row.occurrence_id,
                    "channel": row.channel,
                    "recipient": row.recipient_id,
                    "purpose": row.purpose,
                },
            ).first()
            status = "cancelled"
            if eligible:
                if row.channel == "fcm" and row.purpose == "school":
                    query = "SELECT d.token AS address,g.language FROM guardian_devices d JOIN guardians g ON g.id=d.guardian_id WHERE g.id=:id AND d.token IS NOT NULL"
                elif row.channel == "fcm":
                    query = "SELECT d.token AS address,a.language FROM devices d JOIN passenger_accounts a ON a.id=d.account_id WHERE d.id=:id"
                elif row.purpose == "school":
                    query = (
                        "SELECT contact AS address,language FROM guardians WHERE id=:id"
                    )
                else:
                    query = "SELECT sender AS address,language FROM wa_journeys WHERE id=:id"
                target = (
                    db.execute(text(query), {"id": row.recipient_id}).mappings().first()
                )
                if target:
                    try:
                        mode = (
                            settings.fcm if row.channel == "fcm" else settings.whatsapp
                        )
                        if mode == "live":
                            rate_limit(
                                row.channel,
                                tenant,
                                row.whatsapp_phone_number_id
                                if row.channel == "whatsapp"
                                else None,
                            )
                        try:
                            ref, payload = send(row, target, ttl)
                        except DeliveryError as exc:
                            if mode == "live":
                                note_provider_failure(
                                    (row.whatsapp_phone_number_id or row.channel)
                                    if row.channel == "whatsapp"
                                    else row.channel,
                                    exc,
                                )
                            raise
                        status = (
                            "fake_accepted" if mode == "fake" else "provider_accepted"
                        )
                        if row.channel == "whatsapp" and row.purpose == "dropoff":
                            db.execute(
                                text(
                                    "UPDATE wa_journeys SET ended_at=now() WHERE id=:id"
                                ),
                                {"id": row.recipient_id},
                            )
                    except (DeliveryError, GoogleAuthError) as exc:
                        if (
                            isinstance(exc, DeliveryError)
                            and exc.invalid_token
                            and row.channel == "fcm"
                        ):
                            db.execute(
                                text(
                                    "UPDATE guardian_devices SET token=NULL,token_hash=NULL WHERE guardian_id=:id AND token=:tok"
                                    if row.purpose == "school"
                                    else "DELETE FROM devices WHERE id=:id AND token=:tok"
                                ),
                                {"id": row.recipient_id, "tok": target.address},
                            )
                        status, next_attempt = retry_state(
                            exc, row.attempts, row.expires_at, now
                        )
        db.execute(
            text("""UPDATE outbox SET status=:status,provider_ref=:ref,
            payload=CAST(:payload AS jsonb),attempts=attempts+1,next_attempt_at=:next,accepted_at=CASE WHEN :status IN ('fake_accepted','provider_accepted') THEN now() END,lease_until=NULL WHERE id=:job"""),
            {
                "status": status,
                "ref": ref,
                "job": job,
                "payload": json.dumps(payload),
                "next": next_attempt,
            },
        )


@celery.task(name="transit.deliver_fcm_batch", ignore_result=True)
def deliver_fcm_batch(tenant, jobs):
    # HTTP v1 addresses one token per request. Keep durable outcome, expiry and
    # ownership checks per recipient even when the dispatcher groups fan-out.
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(partial(deliver.run, tenant), jobs))


@celery.task(name="transit.cleanup")
def cleanup():
    for tenant in tenants():
        with engine.begin() as db:
            set_scope(db, tenant)
            db.execute(
                text("DELETE FROM wa_journeys WHERE ended_at<now()-interval '5 days'")
            )
            db.execute(text("DELETE FROM tracking_grants WHERE expires_at<now()"))
            db.execute(
                text("DELETE FROM journeys WHERE expires_at < now()-interval '5 days'")
            )
            clean_chat(db)
    with engine.begin() as db:
        clean_chat(db)


def clean_chat(db):
    db.execute(text("DELETE FROM chat_sessions WHERE expires_at<now()"))
    db.execute(
        text("DELETE FROM chat_replies WHERE created_at<now()-interval '24 hours'")
    )
    db.execute(
        text(
            "DELETE FROM whatsapp_receipts WHERE received_at < now()-interval '5 days'"
        )
    )


@celery.task(name="transit.chat")
def send_reply(identifier, channel="public"):
    with engine.begin() as db:
        number = os.getenv("META_PUBLIC_PHONE_NUMBER_ID", "demo-public")
        if channel != "public":
            set_scope(db, channel)
            number = db.execute(
                text(
                    "SELECT whatsapp_phone_number_id FROM tenants WHERE id=:id AND enabled AND notification_channel='whatsapp' FOR SHARE"
                ),
                {"id": channel},
            ).scalar()
            if not number:
                return
        row = (
            db.execute(
                text(
                    "SELECT * FROM chat_replies WHERE channel=:channel AND id=:id AND status='pending' AND next_attempt_at<=now() FOR UPDATE"
                ),
                {"id": identifier, "channel": channel},
            )
            .mappings()
            .first()
        )
        if not row:
            return
        now = datetime.now(UTC)
        expiry = row.created_at + timedelta(minutes=5)
        status = "expired"
        when = now
        if now < expiry:
            if settings.whatsapp == "fake":
                status = "fake_accepted"
            else:
                try:
                    rate_limit(
                        "whatsapp", row.channel, number if channel != "public" else None
                    )
                    send_meta(
                        number,
                        row.sender,
                        {
                            "type": "text",
                            "text": {"body": row.content, "preview_url": False},
                        },
                    )
                    status = "provider_accepted"
                except DeliveryError as exc:
                    status, when = retry_state(exc, row.attempts, expiry, now)
        db.execute(
            text(
                "UPDATE chat_replies SET status=:s,next_attempt_at=:when,attempts=attempts+1 WHERE id=:id"
            ),
            {"s": status, "when": when, "id": identifier},
        )
