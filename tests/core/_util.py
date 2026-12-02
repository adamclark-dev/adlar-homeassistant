"""Small helpers for the core unit tests."""

from __future__ import annotations

from datetime import UTC, datetime


def iso_dt(text: str) -> datetime:
    """Parse an ISO-8601 UTC string with a ``Z`` suffix."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def js_iso(value: datetime) -> str:
    """``Date.toISOString()`` of an aware datetime."""
    utc = value.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
