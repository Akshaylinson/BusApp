"""Deterministic en/ml menus scoped to the receiving business number."""

import json
import os
import secrets
from uuid import UUID

from sqlalchemy import text

from app.core.auth import digest
from app.core.db import one, rows, scope
from app.notifications.matching import enqueue_current

BASE = os.getenv("PUBLIC_BASE_URL", "http://localhost:8080").rstrip("/")


async def school_choices(db, sender, channel):
    choices = []
    for school in await rows(
        db,
        "SELECT id,name FROM tenants WHERE enabled AND sector='SCHOOL' AND id=:id AND notification_channel='whatsapp'",
        id=UUID(channel),
    ):
        await scope(db, school.id)
        entries = await rows(
            db,
            """SELECT a.id,a.tenant_id,st.display_name,v.label,tr.id AS trip_id,s.name AS stop
            FROM guardians g JOIN school_assignments a ON a.guardian_id=g.id JOIN students st ON st.tenant_id=a.tenant_id
            AND st.reference=a.student_ref JOIN trips tr ON tr.service_id=a.service_id AND tr.ended_at IS NULL
            JOIN vehicles v ON v.id=tr.vehicle_id JOIN route_stops rs ON rs.id=a.occurrence_id JOIN stops s ON s.id=rs.stop_id
            WHERE (a.valid_from IS NULL OR a.valid_from<=tr.service_date) AND (a.valid_until IS NULL OR a.valid_until>=tr.service_date) AND g.contact=:sender AND g.verified AND g.consent AND NOT g.paused
            AND NOT EXISTS(SELECT 1 FROM school_holidays h WHERE h.tenant_id=a.tenant_id AND h.day=tr.service_date)
            ORDER BY st.display_name,v.label""",
            sender=sender,
        )
        choices.extend(
            {
                "id": str(e.id),
                "trip": str(e.trip_id),
                "tenant": str(e.tenant_id),
                "label": f"{e.display_name} · {school.name} · {e.label}",
            }
            for e in entries
        )
    return choices


def options(items, state, page, heading, t):
    pagesize = 8
    page = max(0, min(page, (len(items) - 1) // pagesize))
    subset = items[page * pagesize : (page + 1) * pagesize]
    state.update(page=page, choices=[o["id"] for o in subset])
    lines = [heading] + [f"{n}. {o['label']}" for n, o in enumerate(subset, 1)]
    if (page + 1) * pagesize < len(items):
        lines.append(t("NEXT for more", "കൂടുതൽ കാണാൻ NEXT"))
    if page:
        lines.append(t("BACK for previous", "മുമ്പത്തെ പട്ടികയ്ക്ക് BACK"))
    return "\n".join(lines)


async def reply(db, channel, sender, message):
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "chat/" + channel + "/" + sender},
    )
    stored = await one(
        db,
        "SELECT state,language FROM chat_sessions WHERE channel=:c AND sender=:s AND expires_at>now()",
        c=channel,
        s=sender,
    )
    state = dict(stored.state) if stored else {}
    lang = stored.language if stored else "en"
    cmd = message.strip().upper()
    page = state.get("page", 0) + (1 if cmd == "NEXT" else -1 if cmd == "BACK" else 0)
    selected = None
    if cmd.isascii() and cmd.isdigit() and len(cmd) <= 2:
        index = int(cmd) - 1
        choices = state.get("choices", [])
        if 0 <= index < len(choices):
            selected = choices[index]
    if cmd in {"ML", "മലയാളം", "EN", "ENGLISH"}:
        lang = "ml" if cmd in {"ML", "മലയാളം"} else "en"
        state = {}

    def t(en, ml):
        return ml if lang == "ml" else en

    if channel != "public":
        if cmd in {"PAUSE", "STOP", "RESUME"}:
            for school in await rows(
                db,
                "SELECT id FROM tenants WHERE sector='SCHOOL' AND enabled AND id=:id",
                id=UUID(channel),
            ):
                await scope(db, school.id)
                await db.execute(
                    text(
                        "UPDATE guardians SET paused=:p WHERE contact=:s AND verified AND consent"
                    ),
                    {"p": cmd != "RESUME", "s": sender},
                )
            state = {}
            answer = t("Preference recorded.", "മുൻഗണന രേഖപ്പെടുത്തി.")
        else:
            items = await school_choices(db, sender, channel)
            choice = next(
                (
                    c
                    for c in items
                    if c["id"] == selected
                    and state.get("trips", {}).get(selected) == c["trip"]
                ),
                None,
            )
            if choice:
                await scope(db, choice["tenant"])
                token = secrets.token_urlsafe(32)
                await db.execute(
                    text("""INSERT INTO tracking_grants(tenant_id,trip_id,assignment_id,token_hash,expires_at)
                    VALUES(:t,:trip,:a,:key,now()+interval '90 minutes')"""),
                    {
                        "t": UUID(choice["tenant"]),
                        "trip": UUID(choice["trip"]),
                        "a": UUID(choice["id"]),
                        "key": digest(token),
                    },
                )
                answer = (
                    t("Your private bus link (90 minutes)", "സ്വകാര്യ ബസ് ലിങ്ക് (90 മിനിറ്റ്)")
                    + "\n"
                    + BASE
                    + "/school#"
                    + token
                )
                state = {}
            elif items:
                answer = options(
                    items,
                    state,
                    page,
                    t(
                        "Choose a student and bus. Reply with its number.",
                        "വിദ്യാർത്ഥിയെയും ബസിനെയും തിരഞ്ഞെടുക്കാൻ നമ്പർ അയയ്ക്കുക.",
                    ),
                    t,
                )
                state["trips"] = {
                    c["id"]: c["trip"] for c in items if c["id"] in state["choices"]
                }
            else:
                answer = t(
                    "Contact your school to verify access or check service times. Send RESUME to resume reminders.",
                    "അനുമതിയും സർവീസ് സമയവും സ്കൂളുമായി പരിശോധിക്കുക. ഓർമ്മപ്പെടുത്തൽ പുനരാരംഭിക്കാൻ RESUME അയയ്ക്കുക.",
                )
                state = {}
    else:
        if cmd in {"STOP", "CANCEL"}:
            for tenant in await rows(
                db, "SELECT id FROM tenants WHERE sector='PRIVATE_OPERATOR'"
            ):
                await scope(db, tenant.id)
                await db.execute(
                    text(
                        "UPDATE wa_journeys SET ended_at=now() WHERE sender=:s AND ended_at IS NULL"
                    ),
                    {"s": sender},
                )
            state = {}
            answer = t("Destination reminders cancelled.", "ഓർമ്മപ്പെടുത്തലുകൾ റദ്ദാക്കി.")
        else:
            if cmd.startswith("BOARD "):
                state = {"ref": message.strip()[6:].strip()}
                page = 0
                selected = None
            bus = await one(
                db,
                "SELECT tenant_id,id FROM public_vehicles WHERE public_ref=:ref",
                ref=state.get("ref", ""),
            )
            trip = None
            if bus:
                await scope(db, bus.tenant_id)
                trip = await one(
                    db,
                    "SELECT * FROM trips WHERE vehicle_id=:id AND ended_at IS NULL FOR UPDATE",
                    id=bus.id,
                )
            if not trip or (state.get("trip") and state["trip"] != str(trip.id)):
                answer = t(
                    "Scan the QR on a bus with an active trip.",
                    "സജീവ യാത്രയുള്ള ബസിലെ QR സ്കാൻ ചെയ്യുക.",
                )
                state = {}
            else:
                state["trip"] = str(trip.id)
                stops = await rows(
                    db,
                    """SELECT a.id,s.name,s.name_ml FROM route_stops a JOIN stops s ON s.id=a.stop_id
                    WHERE a.route_id=:r AND a.distance_m>coalesce(CAST(:progress AS float8),-1) ORDER BY a.sequence""",
                    r=trip.route_id,
                    progress=trip.progress_m,
                )
                items = [
                    {"id": str(s.id), "label": s.name_ml if lang == "ml" else s.name}
                    for s in stops
                ]
                stop = next(
                    (
                        i
                        for i in items
                        if i["id"]
                        == (state.get("destination") if cmd == "YES" else selected)
                    ),
                    None,
                )
                if cmd == "YES" and stop and state.get("confirming"):
                    journey = await one(
                        db,
                        """INSERT INTO wa_journeys(tenant_id,sender,trip_id,route_id,occurrence_id,language)
                        VALUES(:t,:s,:trip,:r,:o,:lang) ON CONFLICT(trip_id,sender) DO UPDATE SET occurrence_id=EXCLUDED.occurrence_id,
                        ended_at=NULL,language=EXCLUDED.language RETURNING id""",
                        t=trip.tenant_id,
                        s=sender,
                        trip=trip.id,
                        r=trip.route_id,
                        o=UUID(stop["id"]),
                        lang=lang,
                    )
                    await enqueue_current(db, trip.service_id, wa_recipient=journey.id)
                    state = {}
                    answer = (
                        t(
                            "One destination reminder is active for ",
                            "ഒരു ഓർമ്മപ്പെടുത്തൽ സജീവമാണ് · ",
                        )
                        + stop["label"]
                    )
                elif stop and selected:
                    state.update(destination=stop["id"], confirming=True)
                    answer = (
                        stop["label"]
                        + " · "
                        + t(
                            "Reply YES to receive one destination reminder or CANCEL.",
                            "ഒരു ഓർമ്മപ്പെടുത്തലിന് YES അയയ്ക്കുക. റദ്ദാക്കാൻ CANCEL.",
                        )
                    )
                else:
                    state.pop("confirming", None)
                    answer = (
                        options(
                            items,
                            state,
                            page,
                            t(
                                "Choose an upcoming destination.",
                                "വരാനിരിക്കുന്ന സ്റ്റോപ്പ് തിരഞ്ഞെടുക്കുക.",
                            ),
                            t,
                        )
                        if items
                        else t("No upcoming stops.", "ഇനി സ്റ്റോപ്പുകളില്ല.")
                    )
    await db.execute(
        text("""INSERT INTO chat_sessions(channel,sender,state,language,expires_at)
        VALUES(:c,:s,CAST(:state AS jsonb),:lang,now()+interval '24 hours') ON CONFLICT(channel,sender) DO UPDATE
        SET state=EXCLUDED.state,language=EXCLUDED.language,expires_at=EXCLUDED.expires_at"""),
        {"c": channel, "s": sender, "state": json.dumps(state), "lang": lang},
    )
    return answer
