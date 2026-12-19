import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import WebSocketException
from redis.asyncio import Redis

from app.core.config import settings
from app.realtime import capacity


def test_shared_limit_release_and_crash_recovery(monkeypatch):
    key = "test:slots:" + str(uuid4())
    monkeypatch.setattr(capacity, "KEY", key)
    monkeypatch.setattr(capacity, "settings", SimpleNamespace(websocket_limit=1))

    async def exercise():
        async with Redis.from_url(settings.redis) as redis:
            monkeypatch.setattr(capacity, "cache", redis)
            await redis.zadd(key, {"crashed": 1})
            first = capacity.connection_slot()
            refresh = await anext(first)
            await refresh()
            assert await redis.zcard(key) == 1
            with pytest.raises(WebSocketException) as exc:
                await anext(capacity.connection_slot())
            assert exc.value.code == 1013
            await first.aclose()
            assert not await redis.exists(key)

    asyncio.run(exercise())
