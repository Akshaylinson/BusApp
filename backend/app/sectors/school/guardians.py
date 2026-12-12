from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.audit.records import record
from app.core.auth import require
from app.core.db import one, rows, transaction

router = APIRouter(prefix="/school")


async def school(user=Depends(require("admin"))):
    if user.sector != "SCHOOL":
        raise HTTPException(403, "School administrator access required")
    return user


@router.get("/guardians")
async def guardians(user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db, "SELECT id,contact,language,verified,consent FROM guardians ORDER BY id"
        )


@router.post("/guardians/{guardian_id}/revoke")
async def revoke(guardian_id: UUID, user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        result = await one(
            db,
            "UPDATE guardians SET verified=false,consent=false WHERE id=:id RETURNING id",
            id=guardian_id,
        )
        if not result:
            raise HTTPException(404, "Guardian unavailable")
        await record(db, user, "guardian.revoked", guardian_id)
        return result
