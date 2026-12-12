import secrets

from fastapi import APIRouter, Cookie, HTTPException, Response
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.db import transaction
from app.whatsapp.conversation import reply
from app.whatsapp.inbox import command

router = APIRouter(prefix="/demo")


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=130)


@router.post("/public-conversation")
async def conversation(
    body: Message, response: Response, transit_demo_chat: str | None = Cookie(None)
):
    if not settings.demo or settings.whatsapp != "fake":
        raise HTTPException(404, "Unavailable")
    sender = (
        transit_demo_chat
        if transit_demo_chat
        and len(transit_demo_chat) == 32
        and transit_demo_chat.isalnum()
        else secrets.token_hex(16)
    )
    response.set_cookie(
        "transit_demo_chat", sender, httponly=True, samesite="strict", max_age=86400
    )
    async with transaction() as db:
        answer = await reply(
            db, "public", "browser-demo-" + sender, command(body.message)
        )
    return {"reply": answer}
