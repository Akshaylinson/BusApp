from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.billing import platform, usage
from app.core import auth, monitoring
from app.core.config import settings
from app.core.db import cache, one, transaction
from app.realtime import feed
from app.sectors.private_bus import demo, discovery, passengers, regular
from app.sectors.school import channels, enrollment, guardians, tracking
from app.transport import catalog, driver, fleet, operations
from app.whatsapp import webhook

app = FastAPI(
    title="Codeless Transit",
    version="0.2.0",
    docs_url=None if settings.production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.production else "/openapi.json",
)
for module in (
    auth,
    driver,
    fleet,
    guardians,
    channels,
    tracking,
    enrollment,
    discovery,
    passengers,
    regular,
    usage,
    operations,
    catalog,
    platform,
):
    app.include_router(module.router, prefix="/api/v1")
if settings.demo:
    app.include_router(demo.router, prefix="/api/v1")
app.include_router(monitoring.router)
app.include_router(feed.router)
app.include_router(tracking.ws_router)
app.include_router(webhook.router)


@app.middleware("http")
async def request_id(request: Request, call_next):
    request.state.request_id = str(uuid4())
    started = perf_counter()
    response = await call_next(request)
    monitoring.observe(request, response, started)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(HTTPException)
async def error(request, exc):
    return JSONResponse(
        {
            "code": f"http_{exc.status_code}",
            "message": str(exc.detail),
            "request_id": request.state.request_id,
            "details": [],
        },
        status_code=exc.status_code,
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {
            "code": "invalid_input",
            "message": "Check the submitted values",
            "request_id": request.state.request_id,
            "details": [list(e["loc"]) for e in exc.errors()],
        },
        status_code=422,
    )


@app.get("/health/live")
async def live():
    return {"status": "live"}


@app.get("/health/ready")
async def ready():
    try:
        async with transaction() as db:
            version = await one(db, "SELECT version_num FROM alembic_version")
        if (
            not version
            or version.version_num != "011_school_channels"
            or not await cache.ping()
        ):
            raise ValueError()
    except (ValueError, SQLAlchemyError, RedisError):
        raise HTTPException(503, "Storage unavailable or migration pending") from None
    return {"status": "ready"}


@app.get("/.well-known/assetlinks.json", include_in_schema=False)
async def assetlinks():
    import os

    fingerprints = [
        s.strip() for s in os.getenv("ANDROID_CERT_SHA256", "").split(",") if s.strip()
    ]
    if not fingerprints:
        return []
    return [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": os.getenv(
                    "ANDROID_PACKAGE_ID", "in.codeless.transit.passenger"
                ),
                "sha256_cert_fingerprints": fingerprints,
            },
        }
    ]


@app.get("/.well-known/apple-app-site-association", include_in_schema=False)
async def association():
    import os

    team = os.getenv("IOS_TEAM_ID")
    return {
        "applinks": {
            "apps": [],
            "details": [
                {
                    "appID": team
                    + "."
                    + os.getenv("IOS_BUNDLE_ID", "in.codeless.transit.passenger"),
                    "paths": ["/b/*"],
                }
            ]
            if team
            else [],
        }
    }
