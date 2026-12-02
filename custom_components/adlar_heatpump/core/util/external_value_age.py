"""Port of lib/shared/utils/external-value-age.ts."""

from __future__ import annotations

import math


def is_external_value_fresh(timestamp: object, now: float, ttl_ms: float) -> bool:
    """Whether a value received at ``timestamp`` (epoch ms) is still fresh at ``now``.

    A missing or invalid timestamp counts as stale.
    """
    if isinstance(timestamp, bool) or not isinstance(timestamp, int | float):
        return False
    if not math.isfinite(timestamp):
        return False
    return now - timestamp <= ttl_ms
