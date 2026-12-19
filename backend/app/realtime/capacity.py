"""Deployment-wide admission. A dead process leaves only short-lived leases."""

from uuid import uuid4

from fastapi import WebSocketException
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.db import cache

KEY = "ws:leases"
ACQUIRE = """
local now = tonumber(redis.call('TIME')[1])
redis.call('ZREMRANGEBYSCORE',KEYS[1],'-inf',now)
if not redis.call('ZSCORE',KEYS[1],ARGV[1]) and
    redis.call('ZCARD',KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD',KEYS[1],now+45,ARGV[1])
redis.call('EXPIRE',KEYS[1],60)
return 1
"""


async def connection_slot():
    member = str(uuid4())

    async def renew():
        try:
            if await cache.eval(ACQUIRE, 1, KEY, member, settings.websocket_limit):
                return
        except RedisError:
            pass
        raise WebSocketException(code=1013, reason="Tracking capacity unavailable")

    await renew()
    try:
        yield renew
    finally:
        try:
            await cache.zrem(KEY, member)
        except RedisError:
            pass
