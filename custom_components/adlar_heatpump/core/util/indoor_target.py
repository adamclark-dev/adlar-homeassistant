"""Port of lib/shared/utils/indoor-target.ts."""

from __future__ import annotations

from dataclasses import dataclass
import math

INDOOR_TARGET_MIN_C = 15
INDOOR_TARGET_MAX_C = 25


@dataclass(frozen=True, slots=True)
class ClampedIndoorTarget:
    """Requested indoor target limited to the supported range."""

    value: float
    clamped: bool


def clamp_indoor_target(requested: float) -> ClampedIndoorTarget:
    """Limit a requested indoor target to 15-25 °C; raise ``ValueError`` when not finite."""
    if not isinstance(requested, int | float) or not math.isfinite(requested):
        raise ValueError(f"Invalid desired indoor temperature: {requested}")
    value = min(INDOOR_TARGET_MAX_C, max(INDOOR_TARGET_MIN_C, requested))
    return ClampedIndoorTarget(value=value, clamped=value != requested)
