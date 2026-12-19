from sqlalchemy import text

from app.core.db import one


async def project(db, trip, gps):
    elapsed = (
        (gps.recorded_at - trip.last_matched_at).total_seconds()
        if trip.last_matched_at
        else None
    )
    previous = trip.progress_m
    return await one(
        db,
        """WITH point AS (SELECT ST_SetSRID(ST_Point(:x,:y),4326) AS p),candidates AS
        (SELECT idx,start_m+ST_LineLocatePoint(line,p)*length_m AS progress,ST_Distance(line::geography,p::geography) AS offset_m,
          degrees(ST_Azimuth(ST_StartPoint(line)::geography,ST_EndPoint(line)::geography)) bearing
         FROM route_segments,point WHERE route_id=:r AND start_m+length_m>=:low AND start_m<=:high)
        SELECT progress,offset_m FROM candidates WHERE progress BETWEEN :low AND :high
        ORDER BY offset_m+CASE WHEN CAST(:heading AS float8) IS NULL THEN 0 ELSE
        25*(1-cos(radians(bearing-CAST(:heading AS float8)))) END,progress LIMIT 1""",
        r=trip.route_id,
        x=gps.longitude,
        y=gps.latitude,
        low=max(0, (previous or 0) - 75),
        high=(previous + elapsed * 45 + 80)
        if previous is not None and elapsed is not None
        else 1e9,
        heading=gps.heading_deg if gps.speed_mps >= 0.8 else None,
    )


async def visits(db, trip, gps, progress):
    await db.execute(
        text("""INSERT INTO stop_visits(tenant_id,trip_id,route_id,occurrence_id,first_seen,arrived_at)
        SELECT :t,:trip,:r,a.id,:at,CASE WHEN CAST(:speed AS float8)<2 THEN CAST(:at AS timestamptz) END
        FROM route_stops a JOIN stops s ON s.id=a.stop_id WHERE a.route_id=:r AND abs(a.distance_m-:progress)<=70
        AND ST_DWithin(s.point::geography,ST_SetSRID(ST_Point(:x,:y),4326)::geography,70)
        ON CONFLICT(trip_id,occurrence_id) DO UPDATE SET arrived_at=coalesce(stop_visits.arrived_at,
        CASE WHEN EXCLUDED.first_seen-stop_visits.first_seen BETWEEN interval '3 seconds' AND interval '90 seconds' THEN EXCLUDED.first_seen
        ELSE EXCLUDED.arrived_at END),first_seen=CASE WHEN EXCLUDED.first_seen-stop_visits.first_seen>interval '90 seconds'
        THEN EXCLUDED.first_seen ELSE stop_visits.first_seen END"""),
        {
            "t": trip.tenant_id,
            "trip": trip.id,
            "r": trip.route_id,
            "at": gps.recorded_at,
            "speed": gps.speed_mps,
            "progress": progress,
            "x": gps.longitude,
            "y": gps.latitude,
        },
    )
    await db.execute(
        text("""UPDATE stop_visits v SET departed_at=:at FROM route_stops a WHERE v.occurrence_id=a.id
        AND v.trip_id=:trip AND v.arrived_at IS NOT NULL AND v.departed_at IS NULL AND :progress>a.distance_m+70"""),
        {"at": gps.recorded_at, "trip": trip.id, "progress": progress},
    )
