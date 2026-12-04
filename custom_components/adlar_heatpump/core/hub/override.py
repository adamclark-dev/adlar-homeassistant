"""Heating hub room overrides (new in 0.7.0, no TypeScript original).

An override replaces a room's target (``target``) or mode (``mode``: comfort / eco / off)
until ``until_ms`` (epoch ms; None = permanent, until cleared). With both, ``mode = off``
switches the room off, otherwise ``target`` wins over the mode's temperature.
Durations: ``next_change`` (the room's next schedule change; without one 2 h), ``2h``, ``4h``,
``permanent``. Time is injected (epoch ms).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any, Final

from .errors import HubValidationError
from .model import OVERRIDE_DURATIONS, OVERRIDE_MODES, ROOM_TEMP_MAX, ROOM_TEMP_MIN

HOUR_MS: Final = 3_600_000
FALLBACK_MS: Final = 2 * HOUR_MS
DURATION_MS: Final = {"2h": 2 * HOUR_MS, "4h": 4 * HOUR_MS}


@dataclass(slots=True, frozen=True)
class Override:
    """A temporary (or permanent) room target / mode."""

    target: float | None = None
    mode: str | None = None
    until_ms: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form (epoch ms)."""
        return {"target": self.target, "mode": self.mode, "until_ms": self.until_ms}

    @classmethod
    def from_dict(cls, data: Any) -> Override | None:
        """Lenient restore (None when unusable)."""
        if not isinstance(data, Mapping):
            return None
        try:
            return make_override(data.get("target"), data.get("mode"), _until(data))
        except HubValidationError:
            return None

    def expired(self, now_ms: float) -> bool:
        """Return whether the end time has passed."""
        return self.until_ms is not None and now_ms >= self.until_ms


def _until(data: Mapping[str, Any]) -> float | None:
    value = data.get("until_ms")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def make_override(target: Any, mode: Any, until_ms: float | None) -> Override:
    """Validate an override (target and / or mode required)."""
    if target is not None:
        if isinstance(target, bool) or not isinstance(target, (int, float)):
            raise HubValidationError("target", "must be a number")
        if not math.isfinite(target) or not ROOM_TEMP_MIN <= target <= ROOM_TEMP_MAX:
            raise HubValidationError(
                "target", f"must be between {ROOM_TEMP_MIN:g} and {ROOM_TEMP_MAX:g}"
            )
        target = float(target)
    if mode is not None and mode not in OVERRIDE_MODES:
        raise HubValidationError("mode", f"must be one of {', '.join(OVERRIDE_MODES)}")
    if target is None and mode is None:
        raise HubValidationError("target", "a target or a mode is required")
    return Override(target, mode, until_ms)


def override_until(duration: str, now_ms: float, next_change_ms: float | None) -> float | None:
    """End of an override started now (None = permanent)."""
    if duration not in OVERRIDE_DURATIONS:
        raise HubValidationError("duration", f"must be one of {', '.join(OVERRIDE_DURATIONS)}")
    if duration == "permanent":
        return None
    if duration == "next_change":
        if next_change_ms is not None and next_change_ms > now_ms:
            return next_change_ms
        return now_ms + FALLBACK_MS
    return now_ms + DURATION_MS[duration]
