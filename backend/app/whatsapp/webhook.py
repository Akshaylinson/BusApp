"""Local contract for signed Meta webhook receipts; stores no sender or body."""

import hashlib
import hmac
import json
import os

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.db import one, rows, scope, transaction
from app.core.secrets import secret

from .inbox import command

router = APIRouter(prefix="/webhooks")
SECRET = (
    secret("META_APP_SECRET").encode()
    if settings.whatsapp == "live"
    else os.getenv("META_DEMO_APP_SECRET", "synthetic-app-secret").encode()
)
VERIFY = (
    secret("META_VERIFY_TOKEN")
    if settings.whatsapp == "live"
    else os.getenv("META_DEMO_VERIFY_TOKEN", "synthetic-challenge")
)
PUBLIC = os.getenv("META_PUBLIC_PHONE_NUMBER_ID", "demo-public")


@router.get("/whatsapp", response_class=PlainTextResponse)
async def verify(
    mode: str = Query(alias="hub.mode"),
    token: str = Query(alias="hub.verify_token"),
    challenge: str = Query(alias="hub.challenge", max_length=200),
):
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), VERIFY.encode()):
        raise HTTPException(403, "Verification refused")
    return challenge


def receipts(payload):
    result = []
    try:
        for entry in payload["entry"]:
            for change in entry["changes"]:
                value = change["value"]
                channel = value["metadata"]["phone_number_id"]
                if not channel:
                    raise HTTPException(403, "Unknown receiving number")
                for item in value.get("messages", []):
                    result.append(
                        (
                            channel,
                            item["id"],
                            "inbound",
                            item["from"],
                            item.get("text", {}).get("body", "HELP"),
                        )
                    )
                for item in value.get("statuses", []):
                    result.append(
                        (channel, item["id"], "status/" + item["status"], "", "")
                    )
        if any(
            not isinstance(i, str) or not 0 < len(i) <= 512
            for row in result
            for i in row[:3]
        ):
            raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(422, "Invalid webhook structure") from None
    return result


@router.post("/whatsapp")
async def receive(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 256 * 1024:
            raise HTTPException(413, "Webhook payload too large")
        raw.extend(chunk)
    expected = "sha256=" + hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(
        expected.encode(), request.headers.get("X-Hub-Signature-256", "").encode()
    ):
        raise HTTPException(403, "Invalid webhook signature")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(422, "Invalid webhook JSON") from None
    batch = receipts(payload)
    inserted = 0
    async with transaction() as db:
        for number, provider_id, kind, sender, message in batch:
            channel = "public"
            if number != PUBLIC:
                school = await one(
                    db,
                    """SELECT id FROM tenants WHERE enabled AND sector='SCHOOL'
                   AND notification_channel='whatsapp' AND whatsapp_phone_number_id=:number FOR SHARE""",
                    number=number,
                )
                if not school:
                    raise HTTPException(403, "Unknown receiving number")
                await scope(db, school.id)
                channel = str(school.id)
            row = await db.execute(
                text("""INSERT INTO whatsapp_receipts(channel,provider_id,kind)
                VALUES(:channel,:id,:kind) ON CONFLICT DO NOTHING RETURNING 1"""),
                {"channel": channel, "id": provider_id, "kind": kind},
            )
            if row.first() is None:
                continue
            inserted += 1
            if kind == "inbound":
                if (
                    not isinstance(sender, str)
                    or not 1 <= len(sender) <= 128
                    or not isinstance(message, str)
                ):
                    raise HTTPException(422, "Invalid message")
                await db.execute(
                    text(
                        """INSERT INTO chat_inbox(channel,sender,message_id,command) VALUES(:c,:s,:id,:command)"""
                    ),
                    {
                        "c": channel,
                        "s": sender,
                        "id": provider_id,
                        "command": command(message),
                    },
                )
            elif kind in {"status/delivered", "status/read", "status/failed"}:
                for t in (
                    [school]
                    if channel != "public"
                    else await rows(
                        db,
                        "SELECT id FROM tenants WHERE sector=:sector",
                        sector="PRIVATE_OPERATOR",
                    )
                ):
                    await scope(db, t.id)
                    await db.execute(
                        text("""UPDATE outbox SET delivery_status=:status WHERE provider_ref=:id
                        AND channel='whatsapp' AND delivery_status IS DISTINCT FROM 'read'"""),
                        {"status": kind[7:], "id": provider_id},
                    )
    return {"received": len(batch), "new": inserted}
