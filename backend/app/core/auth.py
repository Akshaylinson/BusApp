import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .db import cache, one, scope, transaction

router = APIRouter(prefix="/auth")
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_hex(16))


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def bearer(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in to continue")
    return digest(authorization[7:])


async def staff_scope(db, selector, credential):
    row = await one(
        db,
        "SELECT public.staff_tenant(:selector,:credential) AS tenant",
        selector=selector,
        credential=credential,
    )
    if row.tenant:
        await scope(db, row.tenant)


async def identity(key=Depends(bearer)):
    async with transaction() as db:
        await staff_scope(db, "access", key)
        user = await one(
            db,
            """SELECT s.id,s.tenant_id,s.role,s.login,t.name,t.sector,a.id AS session_id
            FROM sessions a JOIN staff s ON a.user_id=s.id JOIN tenants t ON t.id=s.tenant_id
            WHERE a.secret_hash=:key AND a.expires_at>now() AND s.active AND (t.enabled OR s.role='platform')""",
            key=key,
        )
    if not user:
        raise HTTPException(401, "Session expired")
    return user


def require(role):
    async def checked(user=Depends(identity)):
        if user.role != role:
            raise HTTPException(403, "Insufficient access")
        return user

    return checked


class Login(BaseModel):
    login: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)


async def limit(key, maximum):
    # Start the window atomically with its first request.
    count = await cache.eval(
        """local n=redis.call('INCR',KEYS[1])
       if n==1 then redis.call('EXPIRE',KEYS[1],60) end return n""",
        1,
        key,
    )
    if count > maximum:
        raise HTTPException(429, "Try again in a minute")


@router.post("/login")
async def login(body: Login, request: Request):
    await limit("login:" + request.client.host, 60)
    async with transaction() as db:
        await staff_scope(db, "login", body.login.strip().lower())
        user = await one(
            db,
            """SELECT s.id,s.role,s.password_hash,t.name,t.sector FROM staff s JOIN tenants t ON t.id=s.tenant_id
            WHERE s.login=:login AND s.active AND (t.enabled OR s.role='platform')""",
            login=body.login.strip().lower(),
        )
        try:
            await run_in_threadpool(
                hasher.verify, user.password_hash if user else dummy, body.password
            )
        except VerifyMismatchError:
            raise HTTPException(401, "Invalid sign-in details") from None
        token = secrets.token_urlsafe(32)
        refresh = secrets.token_urlsafe(48)
        expiry = datetime.now(UTC) + timedelta(minutes=30)
        await db.execute(
            text(
                "INSERT INTO sessions(user_id,secret_hash,expires_at,refresh_hash,refresh_expires_at) VALUES(:id,:key,:expiry,:refresh,now()+interval '14 days')"
            ),
            {
                "id": user.id,
                "key": digest(token),
                "expiry": expiry,
                "refresh": digest(refresh),
            },
        )
    return {
        "access_token": token,
        "refresh_token": refresh,
        "expires_at": expiry,
        "role": user.role,
        "institution": {"name": user.name, "sector": user.sector},
    }


@router.get("/me")
async def me(user=Depends(identity)):
    return {k: user[k] for k in ("login", "name", "role", "sector")}


@router.post("/logout")
async def logout(key=Depends(bearer)):
    async with transaction() as db:
        await staff_scope(db, "access", key)
        # Keep the row for the historical trip FK and invalidate its credential.
        await db.execute(
            text(
                "UPDATE sessions SET expires_at=now(),refresh_hash=NULL WHERE secret_hash=:key"
            ),
            {"key": key},
        )
    return {"signed_out": True}


class Refresh(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=256)


@router.post("/refresh")
async def rotate(body: Refresh, request: Request):
    await limit("refresh:" + request.client.host, 120)
    access = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(48)
    async with transaction() as db:
        await staff_scope(db, "refresh", digest(body.refresh_token))
        row = await one(
            db,
            """UPDATE sessions a SET secret_hash=:key,refresh_hash=:new,expires_at=now()+interval '30 minutes'
            FROM staff s JOIN tenants t ON s.tenant_id=t.id WHERE a.user_id=s.id AND s.active AND (t.enabled OR s.role='platform')
            AND a.refresh_hash=:old AND a.refresh_expires_at>now() RETURNING a.expires_at,s.role""",
            key=digest(access),
            new=digest(refresh),
            old=digest(body.refresh_token),
        )
        if not row:
            raise HTTPException(401, "Session expired")
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expires_at": row.expires_at,
        "role": row.role,
    }
