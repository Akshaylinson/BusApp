from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.auth import require
from app.core.db import rows, transaction

router = APIRouter(prefix="/admin")


@router.get("/billing/usage")
async def usage(trip_id: UUID | None = None, user=Depends(require("admin"))):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            """SELECT channel,status,count(*) AS units FROM outbox o JOIN stop_events e ON e.id=o.event_id
            WHERE CAST(:trip AS uuid) IS NULL OR e.trip_id=:trip
            GROUP BY channel,status ORDER BY channel,status""",
            trip=trip_id,
        )
