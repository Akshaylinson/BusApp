import csv
import io
from datetime import date
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from app.core.auth import hasher, require
from app.core.db import one, rows, scope, transaction

router = APIRouter()
platform = require("platform")
admin = require("admin")


class Tenant(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    sector: Literal["SCHOOL", "PRIVATE_OPERATOR"]
    timezone: str = "Asia/Kolkata"
    login: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=10, max_length=200)


@router.get("/platform/tenants")
async def tenants(user=Depends(platform)):
    async with transaction() as db:
        return await rows(
            db,
            "SELECT id,name,sector,enabled,timezone,notification_channel,whatsapp_phone_number_id FROM tenants ORDER BY name",
        )


@router.post("/platform/tenants", status_code=201)
async def onboard(body: Tenant, user=Depends(platform)):
    try:
        ZoneInfo(body.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Unknown timezone") from None
    async with transaction() as db:
        t = await one(
            db,
            """INSERT INTO tenants(name,sector,timezone) VALUES(:name,:sector,:tz) ON CONFLICT(name) DO NOTHING
            RETURNING id,name,sector""",
            name=body.name.strip(),
            sector=body.sector,
            tz=body.timezone,
        )
        if not t:
            raise HTTPException(409, "Institution name in use")
        await scope(db, t.id)
        account = await one(
            db,
            """INSERT INTO staff(tenant_id,login,password_hash,role) VALUES(:t,:login,:pw,'admin')
            ON CONFLICT(login) DO NOTHING RETURNING id""",
            t=t.id,
            login=body.login.strip().lower(),
            pw=hasher.hash(body.password),
        )
        if not account:
            raise HTTPException(409, "Login unavailable")
        await db.execute(
            text(
                "INSERT INTO audit_log(tenant_id,actor_id,action,resource_id) VALUES(:t,:actor,'tenant.created',:t)"
            ),
            {"t": t.id, "actor": user.id},
        )
        return t


class Enabled(BaseModel):
    enabled: bool


@router.patch("/platform/tenants/{identifier}")
async def set_status(identifier: UUID, body: Enabled, user=Depends(platform)):
    async with transaction(identifier) as db:
        t = await one(
            db,
            "UPDATE tenants SET enabled=:enabled WHERE id=:t RETURNING id,enabled",
            t=identifier,
            enabled=body.enabled,
        )
        if not t:
            raise HTTPException(404, "Institution unavailable")
        await db.execute(
            text(
                "INSERT INTO audit_log(tenant_id,actor_id,action,resource_id) VALUES(:t,:a,'tenant.status',:t)"
            ),
            {"t": t.id, "a": user.id},
        )
        return t


class Plan(BaseModel):
    plan_name: str = Field(min_length=1, max_length=80)
    vehicle_fee_minor: int = Field(ge=0)
    included_units: int = Field(ge=0)
    budget_minor: int | None = Field(default=None, ge=0)
    period_start: date
    period_end: date

    @model_validator(mode="after")
    def period(self):
        if self.period_end < self.period_start:
            raise ValueError("Invalid billing period")
        return self


@router.put("/platform/tenants/{identifier}/subscription")
async def plan(identifier: UUID, body: Plan, user=Depends(platform)):
    async with transaction(identifier) as db:
        if not await one(db, "SELECT id FROM tenants WHERE id=:id", id=identifier):
            raise HTTPException(404, "Institution unavailable")
        return await one(
            db,
            """INSERT INTO institution_plans(tenant_id,plan_name,vehicle_fee_minor,included_units,period_start,period_end,budget_minor)
            VALUES(:t,:plan_name,:vehicle_fee_minor,:included_units,:period_start,:period_end,:budget_minor) ON CONFLICT(tenant_id) DO UPDATE
            SET plan_name=EXCLUDED.plan_name,vehicle_fee_minor=EXCLUDED.vehicle_fee_minor,included_units=EXCLUDED.included_units,
            period_start=EXCLUDED.period_start,period_end=EXCLUDED.period_end,budget_minor=EXCLUDED.budget_minor RETURNING *""",
            t=identifier,
            **body.model_dump(),
        )


@router.get("/admin/billing/subscription")
async def subscription(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        return await one(
            db,
            """SELECT p.*,c.units AS reconciled_units,c.cost AS reconciled_cost_minor,
            CASE WHEN p.budget_minor IS NULL THEN NULL ELSE c.cost > p.budget_minor END AS over_budget
            FROM institution_plans p CROSS JOIN LATERAL (SELECT coalesce(sum(units),0)::bigint AS units,
            coalesce(sum(cost_minor),0)::bigint AS cost FROM reconciliations r WHERE r.tenant_id=p.tenant_id
            AND r.period_start>=p.period_start AND r.period_end<=p.period_end) c""",
        )


@router.get("/admin/billing/usage.csv")
async def export(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        data = await rows(
            db,
            """SELECT e.created_at::date AS event_day,o.channel,o.purpose,o.status,o.delivery_status,count(*) AS units
            FROM outbox o JOIN stop_events e ON e.id=o.event_id GROUP BY 1,2,3,4,5 ORDER BY 1,2""",
        )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        ["event_day", "channel", "purpose", "worker_status", "provider_status", "units"]
    )
    w.writerows(r.values() for r in data)
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="usage.csv"'},
    )


@router.get("/platform/tenants/{identifier}/audit")
async def audit(identifier: UUID, user=Depends(platform)):
    async with transaction(identifier) as db:
        return await rows(
            db,
            "SELECT action,resource_id,created_at FROM audit_log ORDER BY created_at DESC LIMIT 100",
        )


class Reconciliation(BaseModel):
    reference: str = Field(min_length=1, max_length=120)
    units: int = Field(ge=0)
    cost_minor: int = Field(ge=0)
    period_start: date
    period_end: date


@router.post("/platform/tenants/{identifier}/reconcile")
async def reconcile(identifier: UUID, body: Reconciliation, user=Depends(platform)):
    if body.period_start > body.period_end:
        raise HTTPException(422, "Invalid billing period")
    async with transaction(identifier) as db:
        if not await one(db, "SELECT id FROM tenants WHERE id=:id", id=identifier):
            raise HTTPException(404, "Institution unavailable")
        return await one(
            db,
            """INSERT INTO reconciliations(tenant_id,reference,units,cost_minor,period_start,period_end)
            VALUES(:t,:reference,:units,:cost_minor,:period_start,:period_end) ON CONFLICT(tenant_id,reference) DO UPDATE
            SET units=EXCLUDED.units,cost_minor=EXCLUDED.cost_minor,period_start=EXCLUDED.period_start,period_end=EXCLUDED.period_end RETURNING id""",
            t=identifier,
            **body.model_dump(),
        )


@router.get("/operator/usage")
async def passengers(user=Depends(admin)):
    if user.sector != "PRIVATE_OPERATOR":
        raise HTTPException(403, "Operator access required")
    async with transaction(user.tenant_id) as db:
        return await one(
            db,
            """SELECT (SELECT count(DISTINCT account_id) FROM regular_journeys WHERE NOT paused) AS regular_passengers,
            (SELECT count(*) FROM journeys WHERE expires_at IS NULL) AS temporary_app_reminders,
            (SELECT count(*) FROM wa_journeys WHERE ended_at IS NULL) AS whatsapp_reminders""",
        )
