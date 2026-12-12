import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://transit_app:local-runtime@postgres/transit",
    )
    redis: str = os.getenv("REDIS_URL", "redis://redis:6379/0")
    live_age: int = int(os.getenv("GPS_LIVE_MAX_AGE_SECONDS", "30"))
    offline_age: int = int(os.getenv("GPS_OFFLINE_SECONDS", "120"))
    threshold: int = int(os.getenv("ARRIVAL_THRESHOLD_SECONDS", "300"))
    websocket_limit: int = int(os.getenv("WEBSOCKET_CONNECTION_LIMIT", "256"))
    alert_ttl: int = int(os.getenv("ALERT_TTL_SECONDS", "120"))

    fcm: str = os.getenv("FCM_MODE", "fake")
    whatsapp: str = os.getenv("WHATSAPP_MODE", "fake")
    demo: bool = os.getenv("DEMO_MODE", "true").lower() == "true"
    production: bool = os.getenv("APP_ENV", "development") == "production"
    base_url: str = os.getenv("PUBLIC_BASE_URL", "http://localhost:8080").rstrip("/")

    def __post_init__(self):
        from .secrets import cipher, secret

        if os.getenv("APP_ENV", "development") not in {
            "development",
            "test",
            "staging",
            "production",
        }:
            raise RuntimeError("Unknown APP_ENV")
        if (
            {self.fcm, self.whatsapp} - {"fake", "live"}
            or self.demo
            and "live" in (self.fcm, self.whatsapp)
        ):
            raise RuntimeError("Demo mode requires fake providers")
        if self.production and (
            self.demo
            or "fake" in (self.fcm, self.whatsapp)
            or not self.base_url.startswith("https://")
            or "local-runtime" in self.database
            or "local-owner" in self.database
        ):
            raise RuntimeError(
                "Production needs dedicated storage, HTTPS and explicit live providers"
            )
        if self.fcm == "live" and (not os.getenv("FCM_PROJECT_ID") or not cipher()):
            raise RuntimeError(
                "Live FCM requires FCM_PROJECT_ID, ADC and a mounted device encryption key"
            )
        if self.whatsapp == "live":
            required = (
                "META_GRAPH_API_VERSION",
                "META_SCHOOL_PHONE_NUMBER_ID",
                "META_PUBLIC_PHONE_NUMBER_ID",
                "META_SCHOOL_TEMPLATE",
                "META_PUBLIC_TEMPLATE",
            )
            if not all(os.getenv(k) for k in required) or not all(
                secret(k)
                for k in ("META_APP_SECRET", "META_ACCESS_TOKEN", "META_VERIFY_TOKEN")
            ):
                raise RuntimeError("WhatsApp configuration is incomplete")
            if (
                os.environ["META_SCHOOL_PHONE_NUMBER_ID"]
                == os.environ["META_PUBLIC_PHONE_NUMBER_ID"]
            ):
                raise RuntimeError(
                    "WhatsApp channels require distinct receiving numbers"
                )
        if (
            not 0 < self.live_age < self.offline_age
            or min(self.threshold, self.alert_ttl, self.websocket_limit) <= 0
        ):
            raise ValueError("Invalid GPS or alert timing configuration")


settings = Settings()
