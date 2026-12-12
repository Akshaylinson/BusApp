"""Per-ASGI-process admission budget for live tracking connections."""

from fastapi import WebSocketException

from app.core.config import settings

active = 0


async def connection_slot():
    global active
    # Acquisition runs on the ASGI event loop with no await between check and increment.
    if active >= settings.websocket_limit:
        raise WebSocketException(code=1013, reason="Tracking capacity reached")
    active += 1
    try:
        yield
    finally:
        active -= 1
