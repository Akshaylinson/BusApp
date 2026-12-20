import os
import secrets
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.audit.records import record
from app.core.auth import bearer, digest, require
from app.core.config import settings
from app.core.db import one, rows, transaction
from app.core.secrets import seal

from .guardians import school

router = APIRouter()
Channel = Literal["app", "whatsapp"]


class Selection(BaseModel):
    notification_channel: Channel


class Provision(Selection):
    whatsapp_phone_number_id: str | None = Field(
        None, pattern=r"^([0-9]{1,32}|demo-school[0-9]*)$"
    )


async def configure(tenant, actor, body):
    async with transaction(tenant) as db:
        school_row = await one(
            db,
            """SELECT notification_channel,whatsapp_phone_number_id
            FROM tenants WHERE sector='SCHOOL' AND id=:t FOR UPDATE""",
            t=tenant,
        )
        if not school_row:
            raise HTTPException(404, "School unavailable")
        number = (
            body.whatsapp_phone_number_id
            if isinstance(body, Provision)
            else school_row.whatsapp_phone_number_id
        )
        if body.notification_channel == "whatsapp" and not number:
            raise HTTPException(
                409, "Ask the platform team to provision a dedicated number first"
            )
        if number and settings.whatsapp == "live" and not number.isdecimal():
            raise HTTPException(422, "Enter a numeric Meta phone number ID")
        if number and number == os.getenv("META_PUBLIC_PHONE_NUMBER_ID", "demo-public"):
            raise HTTPException(409, "Public number is reserved")
        if (school_row.notification_channel, school_row.whatsapp_phone_number_id) != (
            body.notification_channel,
            number,
        ):
            try:
                await db.execute(
                    text("""UPDATE tenants SET notification_channel=:mode,
                    whatsapp_phone_number_id=:number WHERE id=:t"""),
                    {"t": tenant, "mode": body.notification_channel, "number": number},
                )
            except IntegrityError:
                raise HTTPException(409, "Number unavailable") from None
            for table in ("chat_sessions", "chat_inbox", "chat_replies"):
                await db.execute(
                    text(f"DELETE FROM {table} WHERE channel=:c"), {"c": str(tenant)}
                )
            await db.execute(
                text("DELETE FROM tracking_grants WHERE tenant_id=:t"), {"t": tenant}
            )
            if body.notification_channel != school_row.notification_channel:
                await db.execute(
                    text("DELETE FROM guardian_devices WHERE tenant_id=:t"),
                    {"t": tenant},
                )
            await db.execute(
                text("""UPDATE outbox SET status='cancelled',lease_until=NULL
                WHERE purpose='school' AND status IN ('pending','leased')""")
            )
            await db.execute(
                text("""INSERT INTO audit_log(tenant_id,actor_id,action,resource_id)
                VALUES(:t,:a,:action,:t)"""),
                {
                    "t": tenant,
                    "a": actor,
                    "action": "school.channel." + body.notification_channel,
                },
            )
        return {
            "notification_channel": body.notification_channel,
            "provisioned": bool(number),
        }


@router.put("/platform/tenants/{tenant}/delivery")
async def provision(tenant: UUID, body: Provision, user=Depends(require("platform"))):
    return await configure(tenant, user.id, body)


@router.get("/school/delivery")
async def current(user=Depends(school)):
    async with transaction(user.tenant_id) as db:
        return await one(
            db,
            "SELECT id,notification_channel,whatsapp_phone_number_id IS NOT NULL AS provisioned FROM tenants WHERE id=:t",
            t=user.tenant_id,
        )


@router.put("/school/delivery")
async def select(body: Selection, user=Depends(school)):
    return await configure(user.tenant_id, user.id, body)


@router.post("/school/guardians/{guardian}/pair")
async def issue(guardian: UUID, user=Depends(school)):
    code = secrets.token_urlsafe(24)
    async with transaction(user.tenant_id) as db:
        row = await one(
            db,
            """INSERT INTO guardian_devices(tenant_id,guardian_id,pairing_hash,pairing_until)
          SELECT g.tenant_id,g.id,:hash,now()+interval '15 minutes' FROM guardians g JOIN tenants t ON t.id=g.tenant_id
          WHERE g.id=:id AND t.enabled AND t.notification_channel='app' AND g.verified AND g.consent AND NOT g.paused
          ON CONFLICT(guardian_id) DO UPDATE SET pairing_hash=excluded.pairing_hash,pairing_until=excluded.pairing_until
          RETURNING guardian_id""",
            hash=digest(code),
            id=guardian,
        )
        if not row:
            raise HTTPException(409, "Verified app guardian required")
        await record(db, user, "guardian.pairing", guardian)
    return {"code": code}


class Pair(BaseModel):
    code: str = Field(min_length=24, max_length=100)


@router.post("/school/app/{tenant}/pair")
async def pair(tenant: UUID, body: Pair):
    session = secrets.token_urlsafe(32)
    async with transaction(tenant) as db:
        row = await one(
            db,
            """UPDATE guardian_devices d SET pairing_hash=NULL,pairing_until=NULL,
            session_hash=:session,token=NULL,token_hash=NULL FROM guardians g JOIN tenants t ON t.id=g.tenant_id
            WHERE d.guardian_id=g.id AND g.verified AND g.consent AND NOT g.paused AND t.enabled
            AND t.notification_channel='app' AND d.pairing_hash=:code AND d.pairing_until>now() RETURNING d.guardian_id""",
            session=digest(session),
            code=digest(body.code),
        )
        if not row:
            raise HTTPException(403, "Invalid or expired pairing code")
    return {"session": session}


class Device(BaseModel):
    token: str | None = Field(None, min_length=10, max_length=4096)


@router.put("/school/app/{tenant}/device")
async def register(tenant: UUID, body: Device, key=Depends(bearer)):
    async with transaction(tenant) as db:
        try:
            result = await one(
                db,
                """UPDATE guardian_devices d SET token=:token, token_hash=:hash FROM tenants t
                WHERE t.id=d.tenant_id AND t.enabled AND t.notification_channel='app' AND d.session_hash=:key RETURNING guardian_id""",
                key=key,
                token=seal(body.token) if body.token else None,
                hash=digest(body.token) if body.token else None,
            )
        except IntegrityError:
            raise HTTPException(409, "Device already registered") from None
        if not result:
            raise HTTPException(403, "Pair again")
    return {"registered": bool(body.token), "mode": settings.fcm}


@router.get("/school/app/{tenant}/trips")
async def active(tenant: UUID, key=Depends(bearer)):
    async with transaction(tenant) as db:
        guardian = await one(
            db,
            """SELECT d.guardian_id FROM guardian_devices d JOIN tenants t ON t.id=d.tenant_id
          JOIN guardians g ON g.id=d.guardian_id WHERE d.session_hash=:key AND t.enabled AND t.notification_channel='app'
          AND g.verified AND g.consent AND NOT g.paused""",
            key=key,
        )
        if not guardian:
            raise HTTPException(403, "Pair again")
        return await rows(
            db,
            """SELECT a.id AS assignment_id,st.display_name AS student_name,tr.id AS trip_id,v.label,s.name AS stop,a.occurrence_id
            FROM school_assignments a JOIN students st ON st.tenant_id=a.tenant_id AND st.reference=a.student_ref
            JOIN trips tr ON tr.service_id=a.service_id AND tr.ended_at IS NULL
            JOIN vehicles v ON v.id=tr.vehicle_id JOIN route_stops rs ON rs.id=a.occurrence_id JOIN stops s ON s.id=rs.stop_id
            WHERE a.guardian_id=:id AND (a.valid_from IS NULL OR a.valid_from<=tr.service_date)
            AND (a.valid_until IS NULL OR a.valid_until>=tr.service_date)
            AND NOT EXISTS(SELECT 1 FROM school_holidays h WHERE h.day=tr.service_date AND h.tenant_id=a.tenant_id)
            ORDER BY st.display_name,v.label,s.name,a.id""",
            id=guardian.guardian_id,
        )
