from fastapi import APIRouter, Depends

from app.core.auth import require
from app.core.db import rows, transaction
from app.transport.contracts import FleetVehicle
from app.transport.eta import freshness

router = APIRouter(prefix="/admin")


@router.get("/fleet/live", response_model=list[FleetVehicle])
async def fleet(user=Depends(require("admin"))):
    async with transaction(user.tenant_id) as db:
        records = await rows(
            db,
            """SELECT v.id,v.label,v.public_ref,tr.id AS trip_id,tr.recorded_at,
            r.name AS route,tr.progress_m FROM vehicles v LEFT JOIN trips tr ON tr.vehicle_id=v.id
            AND tr.ended_at IS NULL LEFT JOIN routes r ON r.id=tr.route_id WHERE NOT v.archived ORDER BY v.label""",
        )
    return [
        {**r, "status": freshness(r.recorded_at) if r.trip_id else "IDLE"}
        for r in records
    ]
