import io
import json
import os
import secrets
from typing import Annotated, Literal
from uuid import UUID

import segno
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.audit.records import record
from app.core.auth import hasher, require
from app.core.config import settings
from app.core.db import one, rows, transaction

router = APIRouter()
admin = require("admin")
platform = require("platform")
Label = Annotated[str, Field(min_length=1, max_length=100)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lon = Annotated[float, Field(ge=-180, le=180)]


class Stop(BaseModel):
    name: Label
    name_ml: Label
    locality: Label
    latitude: Lat
    aliases: list[Label] = Field(default_factory=list, max_length=20)
    longitude: Lon


@router.get("/admin/stops")
async def stops(user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        return await rows(
            db,
            """SELECT id,reference,name,name_ml,locality,ST_X(point) longitude,ST_Y(point) latitude
            FROM stops WHERE NOT archived AND (tenant_id=:t OR (tenant_id IS NULL AND :public)) ORDER BY name""",
            t=user.tenant_id,
            public=user.sector == "PRIVATE_OPERATOR",
        )


@router.post("/admin/stops")
async def add_stop(body: Stop, user=Depends(admin)):
    if user.sector != "SCHOOL":
        raise HTTPException(403, "Shared stops are managed by the platform")
    async with transaction(user.tenant_id) as db:
        return await insert_stop(db, user.tenant_id, body)


async def insert_stop(db, tenant, body):
    item = await one(
        db,
        """INSERT INTO stops(tenant_id,name,name_ml,locality,point) VALUES(:t,:name,:name_ml,:locality,
        ST_SetSRID(ST_Point(:longitude,:latitude),4326)) RETURNING id""",
        t=tenant,
        **body.model_dump(),
    )

    for alias in body.aliases:
        await db.execute(
            text(
                "INSERT INTO stop_aliases(stop_id,alias) VALUES(:id,:a) ON CONFLICT DO NOTHING"
            ),
            {"id": item.id, "a": alias.strip()},
        )
    return item


@router.post("/platform/stops")
async def public_stop(body: Stop, user=Depends(platform)):
    async with transaction() as db:
        await db.execute(text("SELECT set_config('transit.platform','on',true)"))
        return await insert_stop(db, None, body)


class Route(BaseModel):
    name: Label
    direction: Literal["outbound", "inbound"]
    coordinates: list[tuple[Lon, Lat]] = Field(min_length=2, max_length=10000)
    stop_ids: list[UUID] = Field(min_length=2, max_length=500)
    parent_id: UUID | None = None


@router.post("/admin/routes", status_code=201)
async def add_route(body: Route, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        version = 1
        if body.parent_id:
            root = await one(
                db,
                """WITH RECURSIVE ancestors AS (SELECT id,parent_id FROM routes WHERE id=:parent
                  UNION ALL SELECT r.id,r.parent_id FROM routes r JOIN ancestors a ON r.id=a.parent_id)
                SELECT r.id FROM routes r JOIN ancestors a ON r.id=a.id WHERE a.parent_id IS NULL FOR UPDATE OF r""",
                parent=body.parent_id,
            )
            if not root:
                raise HTTPException(404, "Source route unavailable")
            version = (
                await one(
                    db,
                    """WITH RECURSIVE family AS (
                SELECT id,version FROM routes WHERE id=:root UNION ALL
                SELECT r.id,r.version FROM routes r JOIN family f ON r.parent_id=f.id)
                SELECT max(version)+1 AS version FROM family""",
                    root=root.id,
                )
            ).version
        route = await one(
            db,
            """INSERT INTO routes(tenant_id,name,direction,shape,state,version,parent_id) VALUES(:t,:name,:direction,
            ST_SetSRID(ST_GeomFromGeoJSON(:geo),4326),'draft',:v,:parent) RETURNING id,version,state""",
            t=user.tenant_id,
            name=body.name,
            direction=body.direction,
            geo=json.dumps({"type": "LineString", "coordinates": body.coordinates}),
            v=version,
            parent=body.parent_id,
        )
        previous = -10.0
        for i, stop in enumerate(body.stop_ids):
            projection = await one(
                db,
                """WITH candidates AS (
                    SELECT seg.start_m + seg.length_m * ST_LineLocatePoint(seg.line,s.point) AS distance_m,
                    ST_Distance(seg.line::geography,s.point::geography) AS offset_m
                    FROM route_segments seg JOIN stops s ON s.id=:s AND NOT s.archived
                    WHERE seg.route_id=:r AND (s.tenant_id=:t OR (s.tenant_id IS NULL AND :public))
                    AND seg.start_m+seg.length_m>=:minimum
                ) SELECT distance_m FROM candidates WHERE distance_m>=:minimum AND offset_m<=100
                ORDER BY round(offset_m::numeric,1),distance_m LIMIT 1""",
                minimum=previous + 10,
                r=route.id,
                s=stop,
                t=user.tenant_id,
                public=user.sector == "PRIVATE_OPERATOR",
            )
            if not projection:
                raise HTTPException(
                    422, f"Stop {i + 1} is out of order or too far from the route"
                )
            previous = projection.distance_m
            await db.execute(
                text("""INSERT INTO route_stops(tenant_id,route_id,stop_id,sequence,distance_m)
                VALUES(:t,:r,:s,:i,:d)"""),
                {"t": user.tenant_id, "r": route.id, "s": stop, "i": i, "d": previous},
            )
        if previous < 50:
            raise HTTPException(422, "Route must cover at least 50 metres")
        await record(db, user, "route.drafted", route.id)
        return route


@router.get("/admin/routes/{identifier}")
async def route(identifier: UUID, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            "SELECT id,name,direction,state,version,ST_AsGeoJSON(shape)::json AS shape FROM routes WHERE id=:id",
            id=identifier,
        )
        if not item:
            raise HTTPException(404, "Route unavailable")
        return {
            **item,
            "stops": await rows(
                db,
                """SELECT a.id,a.stop_id,s.name,s.name_ml,a.sequence,a.distance_m FROM route_stops a
            JOIN stops s ON s.id=a.stop_id WHERE a.route_id=:r ORDER BY sequence""",
                r=identifier,
            ),
        }


@router.post("/admin/routes/{identifier}/publish")
async def publish_route(identifier: UUID, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            "UPDATE routes SET state='published' WHERE id=:id AND state IN ('draft','published') RETURNING id,version,state",
            id=identifier,
        )
        if not item:
            raise HTTPException(404, "Route unavailable")
        await record(db, user, "route.published", identifier)
        return item


class Driver(BaseModel):
    login: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=10, max_length=200)


@router.post("/admin/drivers", status_code=201)
async def add_driver(body: Driver, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            """INSERT INTO staff(tenant_id,role,login,password_hash) VALUES(:t,'driver',:login,:pw)
            ON CONFLICT(login) DO NOTHING RETURNING id,login""",
            t=user.tenant_id,
            login=body.login.strip().lower(),
            pw=hasher.hash(body.password),
        )
        if not item:
            raise HTTPException(409, "Login unavailable")
        await record(db, user, "driver.created", item.id)
        return item


class Substitute(BaseModel):
    vehicle_id: UUID
    driver_id: UUID


@router.patch("/admin/services/{identifier}")
async def substitute(identifier: UUID, body: Substitute, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:s,0))"),
            {"s": str(identifier)},
        )
        item = await one(
            db,
            """UPDATE services s SET vehicle_id=v.id,driver_id=d.id FROM vehicles v,staff d
            WHERE s.id=:id AND NOT s.archived AND v.id=:vehicle_id AND NOT v.archived AND d.tenant_id=s.tenant_id AND d.active
            AND d.role='driver' AND d.id=:driver_id AND NOT EXISTS(SELECT 1 FROM trips tr WHERE tr.service_id=s.id AND tr.ended_at IS NULL)
            RETURNING s.id""",
            id=identifier,
            **body.model_dump(),
        )
        if not item:
            raise HTTPException(409, "Service running or assignment unavailable")
        await record(db, user, "service.reassigned", item.id)
        return item


@router.get("/operator/vehicles/{identifier}/qr")
async def qr(identifier: UUID, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        v = await one(
            db,
            "SELECT label,public_ref FROM public_vehicles WHERE id=:id AND tenant_id=:t",
            id=identifier,
            t=user.tenant_id,
        )
        if not v:
            raise HTTPException(404, "Vehicle QR unavailable")
        buf = io.BytesIO()
        segno.make_qr(settings.base_url + "/b/" + v.public_ref, error="m").save(
            buf, kind="svg", scale=8
        )
        return Response(
            buf.getvalue(),
            media_type="image/svg+xml",
            headers={
                "Content-Disposition": f'attachment; filename="bus-{identifier}.svg"'
            },
        )


@router.post("/operator/vehicles/{identifier}/qr")
async def rotate(identifier: UUID, user=Depends(admin)):
    if user.sector != "PRIVATE_OPERATOR":
        raise HTTPException(403, "Operator access required")
    async with transaction(user.tenant_id) as db:
        v = await one(
            db,
            "UPDATE vehicles SET public_ref=:ref WHERE id=:id AND NOT archived RETURNING id,public_ref",
            ref=secrets.token_urlsafe(9),
            id=identifier,
        )
        if not v:
            raise HTTPException(404, "Vehicle unavailable")
        await record(db, user, "qr.reissued", v.id)
        return v


@router.get("/public/links")
async def links():
    return {
        "whatsapp": os.getenv("META_PUBLIC_DISPLAY_NUMBER", ""),
        "android_store": os.getenv("ANDROID_STORE_URL", ""),
        "ios_store": os.getenv("IOS_STORE_URL", ""),
        "map_style": os.getenv("MAP_STYLE_URL", ""),
        "demo": settings.demo,
    }


@router.post("/admin/trips/{identifier}/cancel")
async def cancel_trip(identifier: UUID, user=Depends(admin)):
    from app.transport.driver import finish
    from app.transport.gps import close_feed

    async with transaction(user.tenant_id) as db:
        trip = await one(
            db,
            "SELECT id,ended_at,vehicle_id FROM trips WHERE id=:id FOR UPDATE",
            id=identifier,
        )
        if not trip:
            raise HTTPException(404, "Trip unavailable")
        if not trip.ended_at:
            await finish(db, identifier, "CANCELLED")
            await record(db, user, "trip.cancelled", identifier)
    await close_feed(identifier, trip.vehicle_id)
    return {"state": "CANCELLED"}


class VehicleUpdate(BaseModel):
    label: Label


@router.patch("/admin/vehicles/{identifier}")
async def rename_vehicle(identifier: UUID, body: VehicleUpdate, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            "UPDATE vehicles SET label=:v WHERE id=:id RETURNING id,label",
            v=body.label,
            id=identifier,
        )
        if not item:
            raise HTTPException(404, "Vehicle unavailable")
        return item


class DriverUpdate(BaseModel):
    login: Label
    password: str | None = Field(default=None, min_length=10, max_length=200)


@router.patch("/admin/drivers/{identifier}")
async def update_driver(identifier: UUID, body: DriverUpdate, user=Depends(admin)):
    async with transaction(user.tenant_id) as db:
        item = await one(
            db,
            """UPDATE staff SET login=:login,password_hash=coalesce(:pw,password_hash)
            WHERE id=:id AND role='driver' AND tenant_id=:t RETURNING id""",
            id=identifier,
            t=user.tenant_id,
            login=body.login.strip().lower(),
            pw=hasher.hash(body.password) if body.password else None,
        )
        if not item:
            raise HTTPException(404, "Driver unavailable")
        if body.password:
            await db.execute(
                text(
                    "UPDATE sessions SET expires_at=now(),refresh_hash=NULL WHERE user_id=:id"
                ),
                {"id": identifier},
            )
        await record(db, user, "driver.updated", identifier)
        return item


@router.delete("/admin/{resource}/{identifier}")
async def archive(
    resource: Literal["vehicles", "drivers", "stops", "routes", "services"],
    identifier: UUID,
    user=Depends(admin),
):
    fields = {
        "vehicles": ("vehicles", "archived=true"),
        "drivers": ("staff", "active=false"),
        "stops": ("stops", "archived=true"),
        "routes": ("routes", "state='archived'"),
        "services": ("services", "archived=true"),
    }
    async with transaction(user.tenant_id) as db:
        checks = {
            "vehicles": "SELECT 1 FROM services WHERE vehicle_id=:id AND NOT archived UNION ALL SELECT 1 FROM trips WHERE vehicle_id=:id AND ended_at IS NULL",
            "drivers": "SELECT 1 FROM services WHERE driver_id=:id AND NOT archived UNION ALL SELECT 1 FROM trips WHERE driver_id=:id AND ended_at IS NULL",
            "routes": "SELECT 1 FROM services WHERE route_id=:id AND NOT archived",
            "stops": "SELECT 1 FROM route_stops a JOIN routes r ON r.id=a.route_id WHERE a.stop_id=:id AND r.state<>'archived'",
            "services": "SELECT 1 FROM trips WHERE service_id=:id AND ended_at IS NULL",
        }
        if await one(db, checks[resource], id=identifier):
            raise HTTPException(409, "Reassign or archive the dependent service first")
        table, assignment = fields[resource]
        item = await one(
            db,
            f"UPDATE {table} SET {assignment} WHERE tenant_id=:t AND id=:id "
            + ("AND role='driver'" if resource == "drivers" else "")
            + " RETURNING id",
            id=identifier,
            t=user.tenant_id,
        )
        if not item:
            raise HTTPException(404, "Resource unavailable")
        await record(db, user, resource + ".archived", identifier)
        return item
