"""Idempotent, synthetic local fixtures. Run only via the privileged seed container."""

import os
from uuid import NAMESPACE_URL, uuid5

from argon2 import PasswordHasher
from sqlalchemy import create_engine, text

from app.core.config import settings

NAMES = [
    "Riverline Transit",
    "Coastal Transit",
    "Orchid Demo School",
    "Hillview Demo School",
]
STATIONS = [
    ("East Fort", "കിഴക്കേ കോട്ട", 76.2290, 10.5230),
    ("Market Junction", "മാർക്കറ്റ് ജംഗ്ഷൻ", 76.2205, 10.5250),
    ("Town Hall", "ടൗൺ ഹാൾ", 76.2150, 10.5310),
    ("North Stand", "വടക്കേ സ്റ്റാൻഡ്", 76.2080, 10.5350),
]


def uid(name):
    return uuid5(NAMESPACE_URL, "codeless-transit/demo/" + name)


def seed():
    if os.getenv("DEMO_MODE", "true").lower() != "true":
        return
    engine = create_engine(settings.database)
    password = PasswordHasher().hash("local-transit")
    with engine.begin() as db:

        def put(table, columns, values, **params):
            db.execute(
                text(
                    f"INSERT INTO {table} ({columns}) VALUES ({values}) ON CONFLICT DO NOTHING"
                ),
                params,
            )

        for i, name in enumerate(NAMES, 1):
            school = i > 2
            prefix = f"t{i}/"
            t, vehicle, driver, route, service = [
                uid(prefix + k) for k in ("tenant", "bus", "driver", "route", "service")
            ]
            put(
                "tenants",
                "id,name,sector,notification_channel,whatsapp_phone_number_id",
                ":t,:name,:sector,:channel,:number",
                channel="whatsapp" if school else "app",
                number=("demo-school" if i == 3 else "demo-school4")
                if school
                else None,
                t=t,
                name=name,
                sector="SCHOOL" if school else "PRIVATE_OPERATOR",
            )
            db.execute(
                text("SELECT set_config('transit.tenant',:t,true)"), {"t": str(t)}
            )
            for role in ("admin", "driver"):
                put(
                    "staff",
                    "id,tenant_id,login,password_hash,role",
                    ":id,:t,:login,:pw,:role",
                    id=uid(prefix + role),
                    t=t,
                    login=f"{role}{i}",
                    pw=password,
                    role=role,
                )
            if i == 1:
                put(
                    "staff",
                    "id,tenant_id,login,password_hash,role",
                    ":id,:t,'platform',:pw,'platform'",
                    id=uid("platform"),
                    t=t,
                    pw=password,
                )
            put(
                "vehicles",
                "id,tenant_id,label,public_ref",
                ":id,:t,:label,:ref",
                id=vehicle,
                t=t,
                label=f"Bus {i:02}",
                ref=None if school else f"KL-DEMO-{i:02}",
            )
            stations = list(reversed(STATIONS)) if i % 2 == 0 else STATIONS
            shape = (
                "LINESTRING(" + ",".join(f"{x} {y}" for _, _, x, y in stations) + ")"
            )
            put(
                "routes",
                "id,tenant_id,name,direction,shape",
                ":id,:t,:name,:direction,ST_GeomFromText(:shape,4326)",
                id=route,
                t=t,
                name=stations[0][0] + " → " + stations[-1][0],
                direction="inbound" if i % 2 == 0 else "outbound",
                shape=shape,
            )
            for seq, (label, ml, x, y) in enumerate(stations):
                stop = uid((prefix if school else "public/") + label)
                put(
                    "stops",
                    "id,tenant_id,name,name_ml,locality,point",
                    ":id,:t,:name,:ml,'Thrissur',ST_SetSRID(ST_Point(:x,:y),4326)",
                    id=stop,
                    t=t if school else None,
                    name=label,
                    ml=ml,
                    x=x,
                    y=y,
                )
                db.execute(
                    text("""INSERT INTO route_stops(id,tenant_id,route_id,stop_id,sequence,distance_m)
                    SELECT :id,r.tenant_id,r.id,s.id,:seq,ST_Length(ST_LineSubstring(r.shape,0,
                    ST_LineLocatePoint(r.shape,s.point))::geography) FROM routes r,stops s
                    WHERE r.id=:route AND s.id=:stop ON CONFLICT DO NOTHING"""),
                    {
                        "id": uid(prefix + str(seq)),
                        "seq": seq,
                        "route": route,
                        "stop": stop,
                    },
                )
            put(
                "services",
                "id,tenant_id,route_id,vehicle_id,driver_id,departure",
                ":id,:t,:r,:v,:d,:time",
                id=service,
                t=t,
                r=route,
                v=vehicle,
                d=driver,
                time="07:30" if i % 2 else "16:15",
            )
            if school:
                guardian = uid(prefix + "guardian")
                put(
                    "guardians",
                    "id,tenant_id,contact,verified,consent",
                    ":id,:t,'demo-guardian',true,true",
                    id=guardian,
                    t=t,
                )
                put(
                    "students",
                    "tenant_id,reference,display_name",
                    ":t,'SYN-001',:name",
                    t=t,
                    name="Asha" if i == 3 else "Ravi",
                )
                put(
                    "school_assignments",
                    "tenant_id,guardian_id,student_ref,service_id,route_id,occurrence_id",
                    ":t,:g,'SYN-001',:s,:r,:o",
                    t=t,
                    g=guardian,
                    s=service,
                    r=route,
                    o=uid(prefix + "1"),
                )


if __name__ == "__main__":
    seed()
