from datetime import UTC, datetime, timedelta

import pytest

from app.notifications.providers.fake import accept
from app.transport.eta import distance_m, eta_seconds, freshness


@pytest.mark.parametrize(
    "age,expected",
    [(0, "LIVE"), (30, "LIVE"), (31, "DELAYED"), (120, "DELAYED"), (121, "OFFLINE")],
)
def test_freshness(age, expected):
    now = datetime.now(UTC)
    assert freshness(now - timedelta(seconds=age), now) == expected


def test_unknown_and_eta():
    assert freshness(None) == "UNKNOWN"
    assert eta_seconds(1000, 300, 7, 1) == 112
    assert eta_seconds(30, 40, 0) == 0
    assert 100 < distance_m(10, 76, 10.001, 76) < 120


def test_fake_receipt():
    assert accept("fcm", "job", 10) == accept("fcm", "job", 5)
    with pytest.raises(ValueError):
        accept("fcm", "job", 0)
