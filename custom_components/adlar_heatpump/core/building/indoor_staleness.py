"""Port of lib/shared/adaptive/indoor-staleness.ts (ADR-067 D2: indoor value that stops changing)."""

from __future__ import annotations

import math
from typing import Literal

INDOOR_UNCHANGED_WARN_HOURS = 12
INDOOR_UNCHANGED_STALE_HOURS = 24
STORE_KEY_INDOOR_CHANGED_AT = "external_indoor_temp_changed_at"
SKIP_REASON_INDOOR_UNCHANGED = "indoor_temperature_unchanged"

IndoorStaleness = Literal["fresh", "warn", "stale"]

HOUR_MS = 60 * 60 * 1000


def classify_indoor_staleness(unchanged_ms: float | None) -> IndoorStaleness:
    """Classify the time (ms) since the indoor temperature last changed; ``None`` = unknown."""
    if unchanged_ms is None or not math.isfinite(unchanged_ms):
        return "fresh"
    if unchanged_ms >= INDOOR_UNCHANGED_STALE_HOURS * HOUR_MS:
        return "stale"
    if unchanged_ms >= INDOOR_UNCHANGED_WARN_HOURS * HOUR_MS:
        return "warn"
    return "fresh"


def same_indoor_reading(previous: float | None, nxt: float) -> bool:
    """Return True when two received indoor temperatures count as the same reading."""
    return (
        isinstance(previous, int | float)
        and not isinstance(previous, bool)
        and abs(previous - nxt) < 0.005
    )
