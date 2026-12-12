from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from app.core.db import one, rows, scope, transaction
from app.notifications.matching import enqueue_current

from .passengers import account

router = APIRouter(prefix="/passengers/regular-journeys")
Days = Annotated[int, Field(ge=1, le=127)]


class Preferences(BaseModel):
    pickup_id: UUID
    destination_id: UUID
    weekdays: Days = 31
    pickup_alert: bool = True
    drop_alert: bool = True
    confirm_required: bool = True
    paused: bool = False

    @model_validator(mode="after")
    def valid(self):
        if self.pickup_id == self.destination_id or not (
            self.pickup_alert or self.drop_alert
        ):
            raise ValueError("Choose distinct stops and enable an alert")
        return self


class Create(Preferences):
    service_id: UUID


class Edit(Preferences):
    version: int = Field(ge=1)


SELECT_JOURNEY = """SELECT j.*,r.name AS route,v.label,v.public_ref,tr.id AS trip_id,
    p.name AS pickup,z.name AS destination,day.state AS daily_state
    FROM regular_journeys j JOIN services s ON s.id=j.service_id JOIN routes r ON r.id=j.route_id
    JOIN tenants t ON t.id=j.tenant_id LEFT JOIN trips tr ON tr.service_id=s.id AND tr.ended_at IS NULL
    JOIN vehicles v ON v.id=coalesce(tr.vehicle_id,s.vehicle_id)
    JOIN route_stops a ON a.id=j.pickup_id JOIN stops p ON p.id=a.stop_id
    JOIN route_stops b ON b.id=j.destination_id JOIN stops z ON z.id=b.stop_id
    LEFT JOIN journey_days day ON day.journey_id=j.id AND day.service_date=coalesce(tr.service_date,(now() AT TIME ZONE t.timezone)::date)
    WHERE j.account_id=:owner"""


async def operators(db):
    return await rows(
        db, "SELECT id FROM tenants WHERE sector='PRIVATE_OPERATOR' AND enabled"
    )


async def owned(db, identifier, owner):
    for t in await operators(db):
        await scope(db, t.id)
        item = await one(
            db,
            SELECT_JOURNEY + " AND j.id=:id FOR UPDATE OF j",
            owner=owner,
            id=identifier,
        )
        if item:
            return item
    raise HTTPException(404, "Journey unavailable")


async def valid_route(db, service, pickup, destination):
    return await one(
        db,
        """SELECT s.id,s.tenant_id,s.route_id FROM services s JOIN route_stops a ON a.route_id=s.route_id
        JOIN route_stops b ON b.route_id=s.route_id WHERE s.id=:s AND NOT s.archived AND a.id=:a AND b.id=:b AND a.sequence<b.sequence""",
        s=service,
        a=pickup,
        b=destination,
    )


@router.get("")
async def list_regular(owner=Depends(account)):
    async with transaction() as db:
        result = []
        for t in await operators(db):
            await scope(db, t.id)
            result.extend(
                await rows(
                    db, SELECT_JOURNEY + " ORDER BY r.name,s.departure", owner=owner
                )
            )
        return result


@router.post("", status_code=201)
async def create(body: Create, owner=Depends(account)):
    async with transaction() as db:
        for t in await operators(db):
            await scope(db, t.id)
            service = await valid_route(
                db, body.service_id, body.pickup_id, body.destination_id
            )
            if service:
                item = await one(
                    db,
                    """INSERT INTO regular_journeys(tenant_id,account_id,service_id,route_id,pickup_id,destination_id,
                  weekdays,pickup_alert,drop_alert,confirm_required,paused) VALUES(:t,:a,:service_id,:r,:pickup_id,:destination_id,
                  :weekdays,:pickup_alert,:drop_alert,:confirm_required,:paused)
                  ON CONFLICT(account_id,service_id,pickup_id,destination_id) DO NOTHING RETURNING id,version""",
                    t=t.id,
                    a=owner,
                    r=service.route_id,
                    **body.model_dump(),
                )
                if not item:
                    item = await one(
                        db,
                        """SELECT id,version FROM regular_journeys WHERE account_id=:a AND service_id=:s
                        AND pickup_id=:p AND destination_id=:d""",
                        a=owner,
                        s=service.id,
                        p=body.pickup_id,
                        d=body.destination_id,
                    )
                await enqueue_current(db, service.id, owner=owner)
                return item
    raise HTTPException(422, "Select ordered stops on a published private service")


@router.patch("/{identifier}")
async def edit(identifier: UUID, body: Edit, owner=Depends(account)):
    async with transaction() as db:
        item = await owned(db, identifier, owner)
        if body.version != item.version:
            raise HTTPException(409, "Journey changed. Reload before editing.")
        if not await valid_route(
            db, item.service_id, body.pickup_id, body.destination_id
        ):
            raise HTTPException(422, "Invalid stop order")
        duplicate = await one(
            db,
            """SELECT id FROM regular_journeys WHERE account_id=:a AND service_id=:s AND pickup_id=:p
            AND destination_id=:d AND id<>:id""",
            a=owner,
            s=item.service_id,
            p=body.pickup_id,
            d=body.destination_id,
            id=identifier,
        )
        if duplicate:
            raise HTTPException(409, "Journey already exists")
        result = await one(
            db,
            """UPDATE regular_journeys SET pickup_id=:pickup_id,destination_id=:destination_id,weekdays=:weekdays,
            pickup_alert=:pickup_alert,drop_alert=:drop_alert,confirm_required=:confirm_required,paused=:paused,version=version+1
            WHERE id=:id RETURNING id,version""",
            id=identifier,
            **body.model_dump(),
        )
        await enqueue_current(db, item.service_id, owner=owner)
        return result


@router.delete("/{identifier}")
async def delete(identifier: UUID, owner=Depends(account)):
    async with transaction() as db:
        await owned(db, identifier, owner)
        await db.execute(
            text("DELETE FROM regular_journeys WHERE id=:id"), {"id": identifier}
        )
    return {"deleted": True}


async def day_action(identifier, owner, state):
    async with transaction() as db:
        item = await owned(db, identifier, owner)
        if state == "confirmed" and not item.trip_id:
            raise HTTPException(409, "No running trip for this service")
        await db.execute(
            text("""INSERT INTO journey_days(tenant_id,journey_id,service_date,state,trip_id)
            SELECT t.id,:id,coalesce(tr.service_date,(now() AT TIME ZONE t.timezone)::date),:state,tr.id
            FROM tenants t LEFT JOIN trips tr ON tr.id=:trip AND tr.ended_at IS NULL WHERE t.id=:t
            ON CONFLICT(journey_id,service_date) DO UPDATE SET state=EXCLUDED.state,trip_id=EXCLUDED.trip_id"""),
            {
                "id": identifier,
                "trip": item.trip_id,
                "state": state,
                "t": item.tenant_id,
            },
        )
        if state == "confirmed":
            await enqueue_current(db, item.service_id, owner=owner)
        return {"state": state}


@router.post("/{identifier}/skip-today")
async def skip(identifier: UUID, owner=Depends(account)):
    return await day_action(identifier, owner, "skipped")


@router.post("/{identifier}/confirm")
async def confirm(identifier: UUID, owner=Depends(account)):
    return await day_action(identifier, owner, "confirmed")
