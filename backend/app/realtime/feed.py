import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder

from app.core.db import cache
from app.core.monitoring import ws_count
from app.realtime.capacity import connection_slot
from app.sectors.private_bus.discovery import status

router = APIRouter()


@router.websocket("/ws/public/trips/{trip_id}")
async def watch(ws: WebSocket, trip_id: UUID, renew=Depends(connection_slot)):
    try:
        await status(trip_id)
    except HTTPException:
        await ws.close(code=1008)
        return
    await ws.accept()
    ws_count.labels("public").inc()
    try:
        async with cache.pubsub() as sub:
            await sub.subscribe(f"trip:{trip_id}")
            while True:
                await renew()
                snapshot = await status(trip_id)
                await asyncio.wait_for(
                    ws.send_json(jsonable_encoder(snapshot)), timeout=3
                )
                await sub.get_message(ignore_subscribe_messages=True, timeout=10)
    except HTTPException:
        await ws.close(code=1000, reason="Trip ended")
    except (WebSocketDisconnect, TimeoutError):
        return

    finally:
        ws_count.labels("public").dec()
