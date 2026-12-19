from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from app.core.db import one, rows, scope, transaction
from app.transport.contracts import LiveTrip, PublicService, PublicStop, PublicVehicle
from app.transport.driver import ELIGIBLE, TODAY
from app.transport.eta import eta_seconds, freshness, visible_position

router = APIRouter(prefix="/public")


@router.get("/stops", response_model=list[PublicStop])
async def stops(
    q: str = Query("", max_length=100), district: str = Query("", max_length=100)
):
    async with transaction() as db:
        return await rows(
            db,
            """SELECT id,name,name_ml,locality FROM stops WHERE tenant_id IS NULL AND NOT archived AND locality ILIKE :district
            AND (name ILIKE :q OR name_ml ILIKE :q OR EXISTS(SELECT 1 FROM stop_aliases sa WHERE sa.stop_id=stops.id AND sa.alias ILIKE :q)) ORDER BY name LIMIT 100""",
            q=f"%{q}%",
            district=f"%{district}%",
        )


@router.get("/buses/search", response_model=list[PublicService])
async def search(pickup_id: UUID | None = None, destination_id: UUID | None = None):
    if pickup_id and pickup_id == destination_id:
        raise HTTPException(422, "Choose two different stops")
    result = []
    async with transaction() as db:
        operators = await rows(db, "SELECT DISTINCT tenant_id FROM public_vehicles")
        for operator in operators:
            await scope(db, operator.tenant_id)
            services = await rows(
                db,
                f"""SELECT s.id AS service_id,s.departure,r.name,r.direction,v.label,v.public_ref,v.operator,tr.id AS trip_id,
                tr.recorded_at,tr.matched,tr.progress_m,tr.speed_mps,hit.distance_m FROM services s
                JOIN routes r ON s.route_id=r.id JOIN tenants t ON s.tenant_id=t.id
                LEFT JOIN LATERAL(SELECT tr.* FROM trips tr WHERE tr.service_id=s.id AND
                    (tr.ended_at IS NULL OR tr.service_date={TODAY}) ORDER BY (tr.ended_at IS NULL) DESC LIMIT 1) tr ON true
                JOIN public_vehicles v ON v.id=coalesce(tr.vehicle_id,s.vehicle_id)
                JOIN LATERAL(SELECT a.distance_m FROM route_stops a JOIN route_stops b ON b.route_id=a.route_id AND a.sequence<b.sequence
                    WHERE a.route_id=r.id AND (CAST(:pickup AS uuid) IS NULL OR a.stop_id=:pickup)
                    AND (CAST(:dest AS uuid) IS NULL OR b.stop_id=:dest) AND (CAST(:pickup AS uuid) IS NULL OR tr.progress_m IS NULL OR a.distance_m>=tr.progress_m)
                    ORDER BY a.sequence LIMIT 1) hit ON true
                WHERE (tr.id IS NOT NULL OR ({ELIGIBLE})) AND tr.ended_at IS NULL ORDER BY s.departure""",
                pickup=pickup_id,
                dest=destination_id,
            )
            for s in services:
                result.append(
                    {
                        **s,
                        "pickup_eta_seconds": eta_seconds(
                            s.distance_m, s.progress_m, s.speed_mps
                        )
                        if pickup_id
                        and s.matched
                        and freshness(s.recorded_at) == "LIVE"
                        else None,
                        "status": freshness(s.recorded_at)
                        if s.trip_id
                        else "SCHEDULED",
                    }
                )
    return sorted(
        result,
        key=lambda s: (
            s["status"] != "LIVE",
            s["pickup_eta_seconds"] if s["pickup_eta_seconds"] is not None else 10**8,
            s["departure"],
        ),
    )


async def active_scope(db, trip_id):
    public = await one(
        db, "SELECT tenant_id FROM public_active_trips WHERE id=:id", id=trip_id
    )
    if not public:
        raise HTTPException(404, "Trip is unavailable or has ended")
    await scope(db, public.tenant_id)


async def route_stops(db, route):
    return await rows(
        db,
        """SELECT a.id,a.stop_id,s.name,s.name_ml,a.sequence,a.distance_m,
        ST_X(s.point) AS longitude,ST_Y(s.point) AS latitude FROM route_stops a JOIN stops s ON a.stop_id=s.id
        WHERE a.route_id=:r AND s.tenant_id IS NULL ORDER BY a.sequence""",
        r=route,
    )


@router.get("/vehicles/{ref}", response_model=PublicVehicle)
async def vehicle(ref: str):
    async with transaction() as db:
        public = await one(
            db, "SELECT * FROM public_vehicles WHERE public_ref=:ref", ref=ref
        )
        if not public:
            raise HTTPException(404, "Bus unavailable")
        await scope(db, public.tenant_id)
        trip = await one(
            db,
            "SELECT id,route_id FROM trips WHERE vehicle_id=:v AND ended_at IS NULL",
            v=public.id,
        )
        return {
            "public_ref": ref,
            "label": public.label,
            "operator": public.operator,
            "trip_id": trip.id if trip else None,
        }


@router.get("/trips/{trip_id}/status", response_model=LiveTrip)
async def status(trip_id: UUID):
    async with transaction() as db:
        await active_scope(db, trip_id)
        trip = await one(
            db,
            """SELECT tr.*,ST_AsGeoJSON(r.shape)::json AS geometry,r.name,v.label,v.public_ref FROM trips tr JOIN routes r ON r.id=tr.route_id
            JOIN vehicles v ON v.id=tr.vehicle_id WHERE tr.id=:id AND tr.ended_at IS NULL""",
            id=trip_id,
        )
        if not trip:
            raise HTTPException(404, "Trip has ended")
        state = freshness(trip.recorded_at)
        upcoming = 0
        stations = []
        for s in await route_stops(db, trip.route_id):
            passed = trip.progress_m is not None and s.distance_m < trip.progress_m
            eta = None
            if not passed and state == "LIVE" and trip.matched:
                eta = eta_seconds(
                    s.distance_m, trip.progress_m, trip.speed_mps, upcoming
                )
                upcoming += 1
            stations.append({**s, "passed": passed, "eta_seconds": eta})
        return {
            "trip_id": trip_id,
            "label": trip.label,
            "route": trip.name,
            "status": state,
            "coordinates": trip.geometry["coordinates"],
            "confidence": "estimated"
            if state == "LIVE" and trip.matched
            else "unknown",
            "public_ref": trip.public_ref,
            "version": trip.sequence,
            "last_updated_at": trip.recorded_at,
            **visible_position(state, trip.latitude, trip.longitude),
            "stops": stations,
        }


@router.get("/services/{service_id}")
async def itinerary(service_id: UUID):
    async with transaction() as db:
        for tenant in await rows(db, "SELECT DISTINCT tenant_id FROM public_vehicles"):
            await scope(db, tenant.tenant_id)
            service = await one(
                db,
                """SELECT s.id,s.route_id,s.departure,r.name,r.direction,v.public_ref,v.label,v.operator
                FROM services s JOIN routes r ON s.route_id=r.id JOIN public_vehicles v ON v.id=s.vehicle_id
                WHERE s.id=:id""",
                id=service_id,
            )
            if service:
                return {**service, "stops": await route_stops(db, service.route_id)}
    raise HTTPException(404, "Service unavailable")
