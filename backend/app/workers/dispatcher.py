import asyncio
import logging
import socket
import time
from collections import defaultdict

from kombu.exceptions import OperationalError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.whatsapp.inbox import drain

from .tasks import deliver, deliver_fcm_batch, engine, send_reply, set_scope, tenants


def replies_for(tenant=None):
    channel = str(tenant) if tenant else "public"
    with engine.begin() as db:
        if tenant:
            set_scope(db, tenant)
        replies = (
            db.execute(
                text(
                    "SELECT id FROM chat_replies WHERE channel=:channel AND status='pending' AND next_attempt_at<=now() ORDER BY created_at LIMIT 50"
                ),
                {"channel": channel},
            )
            .scalars()
            .all()
        )
    for identifier in replies:
        send_reply.apply_async(
            args=[str(identifier), channel], queue="whatsapp", retry=False
        )


def dispatch():
    replies_for()
    for tenant in tenants():
        replies_for(tenant)
        with engine.begin() as db:
            set_scope(db, tenant)
            db.execute(
                text("""UPDATE outbox SET status='expired',lease_until=NULL
                WHERE expires_at<=now() AND status IN ('pending','leased')""")
            )
            jobs = (
                db.execute(
                    text("""WITH due AS (SELECT id FROM outbox WHERE
                (status='pending' OR (status='leased' AND lease_until<=now())) AND expires_at>now() AND next_attempt_at<=now()
                ORDER BY expires_at LIMIT 50 FOR UPDATE SKIP LOCKED)
                UPDATE outbox o SET status='leased',lease_until=now()+interval '10 seconds'
                FROM due WHERE o.id=due.id RETURNING o.id,o.channel,o.event_id,o.purpose,(SELECT a.language FROM devices d JOIN passenger_accounts a ON a.id=d.account_id WHERE d.id=o.recipient_id) AS language""")
                )
                .mappings()
                .all()
            )
        batches = defaultdict(list)
        for job in jobs:
            if job.channel == "fcm":
                batches[(job.event_id, job.purpose, job.language)].append(str(job.id))
            else:
                deliver.apply_async(
                    args=(str(tenant), str(job.id)), queue=job.channel, retry=False
                )
        for batch in batches.values():
            deliver_fcm_batch.apply_async(
                args=(str(tenant), batch), queue="fcm", retry=False
            )


if __name__ == "__main__":
    redis = Redis.from_url(settings.redis)
    runner = asyncio.Runner()
    leader = redis.lock("dispatcher:leader", timeout=8, blocking=False)
    instance = socket.gethostname()
    while True:
        try:
            redis.set("health:dispatcher:" + instance, "ok", ex=20)
            if not leader.owned() and not leader.acquire():
                time.sleep(1)
                continue
            leader.reacquire()
            dispatch()
            runner.run(drain())
            if leader.owned():
                redis.set("health:dispatcher", instance, ex=20)
        except (RedisError, SQLAlchemyError, OperationalError, OSError) as exc:
            logging.getLogger(__name__).warning(
                "Dispatcher unavailable (%s), retrying", type(exc).__name__
            )
        time.sleep(1)
