"""Real PostGIS matching on two nearby roads visited kilometres apart."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.core.db import scope
from app.scripts.seed import uid
from app.transport.driver import Location
from app.transport.progress import project


def test_detour_keeps_reacquisition_within_reachable_progress():
    async def simulate():
        engine = create_async_engine(settings.database)
        try:
            async with engine.connect() as db:
                await scope(db, uid("t1/tenant"))
                route = (
                    await db.execute(
                        text("""INSERT INTO routes(tenant_id,name,direction,shape,state)
                    VALUES(:t,'Synthetic close roads','outbound',ST_GeomFromText(
                    'LINESTRING(76.30 10.00,76.32 10.00,76.32 10.0002,76.30 10.0002)',4326),'draft') RETURNING id"""),
                        {"t": uid("t1/tenant")},
                    )
                ).scalar_one()
                now = datetime.now(UTC)
                trip = SimpleNamespace(
                    route_id=route, progress_m=110.0, last_matched_at=now
                )

                def fix(lat, seconds):
                    return Location(
                        latitude=lat,
                        longitude=76.301,
                        accuracy_m=8,
                        speed_mps=7,
                        heading_deg=270,
                        sequence=1,
                        recorded_at=now + timedelta(seconds=seconds),
                    )

                away = await project(db, trip, fix(10.002, 3))
                assert away.offset_m > 70
                # Following the fix nearest to the return road would jump over four kilometres.
                back = await project(db, trip, fix(10.0002, 5))
                assert back.offset_m < 30 and 90 < back.progress < 140
                inbound = await project(db, trip, fix(10.0002, 150))
                assert inbound.offset_m < 3 and inbound.progress > 4000
                # A connection context rolls the synthetic route and segments back.
        finally:
            await engine.dispose()

    asyncio.run(simulate())
