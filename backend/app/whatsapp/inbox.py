import re

from sqlalchemy import text

from app.core.db import one, transaction

from .conversation import reply


def command(raw):
    value = raw.strip()
    if re.fullmatch(r"BOARD [a-zA-Z0-9_-]{1,100}", value, re.IGNORECASE):
        return "BOARD " + value[6:]
    upper = value.upper()
    if upper in {
        "EN",
        "ML",
        "മലയാളം",
        "ENGLISH",
        "TRACK",
        "STOP",
        "CANCEL",
        "HELP",
        "NEXT",
        "BACK",
        "YES",
        "PAUSE",
        "RESUME",
    } or re.fullmatch(r"[0-9]{1,2}", value):
        return upper
    return "HELP"


async def drain():
    for _ in range(25):
        async with transaction() as db:
            msg = await one(
                db,
                """SELECT * FROM chat_inbox i WHERE NOT EXISTS(SELECT 1 FROM chat_inbox p WHERE
                p.channel=i.channel AND p.sender=i.sender AND p.id<i.id) ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""",
            )
            if not msg:
                return
            body = await reply(db, msg.channel, msg.sender, msg.command)
            await db.execute(
                text("""INSERT INTO chat_replies(channel,sender,message_id,content) VALUES(:c,:s,:id,:body)
                ON CONFLICT DO NOTHING"""),
                {"c": msg.channel, "s": msg.sender, "id": msg.message_id, "body": body},
            )
            await db.execute(
                text("DELETE FROM chat_inbox WHERE id=:id"), {"id": msg.id}
            )
