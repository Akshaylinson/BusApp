from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.notifications.providers import delivery
from app.workers.tasks import retry_state


@pytest.mark.parametrize(
    "code,invalid,retry",
    [(429, False, True), (503, False, True), (404, True, False), (400, False, False)],
)
def test_provider_failure_classification(monkeypatch, code, invalid, retry):
    payload = {"error": {"details": [{"errorCode": "UNREGISTERED"}] if invalid else []}}
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **kw: httpx.Response(
            code, json=payload, headers={"Retry-After": "45"}
        ),
    )
    with pytest.raises(delivery.DeliveryError) as caught:
        delivery.post("https://example.invalid", "synthetic", {})
    error = caught.value
    assert (error.invalid_token, error.retry, error.delay) == (invalid, retry, 45)
    now = datetime.now(UTC)
    assert retry_state(error, 1, now + timedelta(seconds=20), now)[0] == (
        "expired" if retry else "permanent_failure"
    )
    if retry:
        state, after = retry_state(error, 1, now + timedelta(minutes=2), now)
        assert state == "pending" and after >= now + timedelta(seconds=45)


@pytest.mark.parametrize("channel", ["fcm", "whatsapp"])
def test_fake_provider_does_not_contact_network(channel, monkeypatch):
    monkeypatch.setattr(
        delivery, "post", lambda *a, **kw: pytest.fail("unexpected provider request")
    )
    row = SimpleNamespace(
        id="synthetic",
        distance_m=250,
        progress_m=20,
        speed_mps=5,
        label="Demo",
        name="Stop",
        name_ml="സ്റ്റോപ്പ്",
        event_id="event",
        trip_id="trip",
        occurrence_id="stop",
        expires_at=datetime.now(UTC) + timedelta(seconds=30),
        purpose="drop",
        public_ref="demo",
        channel=channel,
    )
    receipt, body = delivery.send(
        row, SimpleNamespace(language="ml", address="demo"), 30
    )
    assert receipt and body
    if channel == "fcm":
        assert body["android"]["ttl"] == "30s" and body["android"]["priority"] == "HIGH"
        assert body["apns"]["headers"]["apns-priority"] == "10"
        assert "സ്റ്റോപ്പ്" in body["notification"]["body"]


@pytest.mark.parametrize(
    "direction,kind", [("inbound", "pickup"), ("outbound", "dropoff")]
)
@pytest.mark.parametrize(
    "lang,stop,duration", [("ml", "പാലം", "5 മിനിറ്റിൽ"), ("en", "Bridge", "5 minutes")]
)
def test_school_templates(monkeypatch, direction, kind, lang, stop, duration):
    monkeypatch.setenv(
        f"META_SCHOOL_{kind.upper()}_TEMPLATE", f"school_{kind}_reminder"
    )
    monkeypatch.setattr(
        delivery, "send_meta", lambda *args: pytest.fail("unexpected network call")
    )
    row = SimpleNamespace(
        id="synthetic",
        distance_m=1500,
        progress_m=0,
        speed_mps=5,
        label="Bus 7",
        name="Bridge",
        name_ml="പാലം",
        event_id="test",
        trip_id="trip",
        occurrence_id="occ",
        expires_at=datetime.now(UTC) + timedelta(seconds=60),
        purpose="school",
        public_ref=None,
        channel="whatsapp",
        direction=direction,
    )
    _, body = delivery.send(row, SimpleNamespace(language=lang, address="demo"), 60)
    data = body["template"]
    assert data["name"] == f"school_{kind}_reminder"
    assert data["language"]["code"] == lang
    assert [p["text"] for p in data["components"][0]["parameters"]] == [
        "Bus 7",
        stop,
        duration,
    ]
