import asyncio
import logging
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


def dispatch():
    with engine.begin() as db:
        replies = (
            db.execute(
                text(
                    "SELECT id FROM chat_replies WHERE status='pending' AND next_attempt_at<=now() ORDER BY created_at LIMIT 50"
                )
            )
            .scalars()
            .all()
        )
    for identifier in replies:
        send_reply.apply_async(args=[str(identifier)], queue="whatsapp", retry=False)
    for tenant in tenants():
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
    while True:
        try:
            dispatch()
            runner.run(drain())
            redis.set("health:dispatcher", "ok", ex=20)
        except (RedisError, SQLAlchemyError, OperationalError, OSError) as exc:
            logging.getLogger(__name__).warning(
                "Dispatcher unavailable (%s), retrying", type(exc).__name__
            )
        time.sleep(1)
