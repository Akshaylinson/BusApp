"""Deterministic local provider receipts. No provider clients or network calls."""

from uuid import NAMESPACE_URL, uuid5


def accept(channel, job_id, ttl):
    if channel not in {"whatsapp", "fcm"} or ttl <= 0:
        raise ValueError("Invalid demo delivery")
    return f"fake-{channel}-{uuid5(NAMESPACE_URL, str(job_id))}"
