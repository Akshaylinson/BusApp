from contextlib import asynccontextmanager

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from .config import settings

engine = create_async_engine(
    settings.database, pool_pre_ping=True, hide_parameters=True
)
cache = Redis.from_url(settings.redis, decode_responses=True, socket_connect_timeout=2)


async def rows(db, sql, **params):
    return (await db.execute(text(sql), params)).mappings().all()


async def one(db, sql, **params):
    return (await db.execute(text(sql), params)).mappings().first()


async def scope(db, tenant):
    await db.execute(
        text("SELECT set_config('transit.tenant',:tenant,true)"),
        {"tenant": str(tenant)},
    )


@asynccontextmanager
async def transaction(tenant=None):
    async with engine.begin() as db:
        if tenant:
            await scope(db, tenant)
        yield db
