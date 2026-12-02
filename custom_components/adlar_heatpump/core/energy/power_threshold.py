"""Port of lib/shared/power-threshold-monitor.ts (per-threshold power alerts).

The Homey Flow trigger with per-Flow ``threshold`` arguments becomes a list of configured
thresholds (``set_thresholds``) and ``check()`` returns the events to fire
(``power_threshold_exceeded`` with ``tokens`` and ``state``). Same 5 % hysteresis re-arm and
5-minute cooldown per threshold.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import math
from typing import Any, Final

from ..util.jscompat import js_round

HYSTERESIS: Final = 0.05
COOLDOWN_MS: Final = 5 * 60 * 1000
EVENT_ID: Final = "power_threshold_exceeded"


def read_threshold(value: Any) -> float | None:
    """Parse a threshold argument (number or numeric string); must be finite and > 0."""
    threshold: Any = value
    if isinstance(value, str):
        if "_" in value:  # JS Number() rejects digit separators
            return None
        try:
            threshold = float(value.strip()) if value.strip() else 0.0
        except ValueError:
            return None
    if (
        isinstance(threshold, (int, float))
        and not isinstance(threshold, bool)
        and math.isfinite(threshold)
        and threshold > 0
    ):
        return float(threshold)
    return None


def threshold_matches(argument: Any, event_threshold: float | None) -> bool:
    """Run-listener equivalent: does a configured argument match the fired threshold."""
    threshold = read_threshold(argument)
    return threshold is not None and threshold == event_threshold


@dataclass(slots=True)
class _ThresholdState:
    above: bool = False
    last_triggered_at: float | None = None


class PowerThresholdMonitor:
    """Fires once when power rises above a threshold; re-arms below threshold × 0.95."""

    def __init__(self) -> None:
        """Create a monitor without thresholds."""
        self._configured: list[Any] = []
        self._states: dict[float, _ThresholdState] = {}
        self._dirty = True

    def set_thresholds(self, thresholds: Iterable[Any]) -> None:
        """Replace the configured thresholds (invalid values are ignored at the next check)."""
        self._configured = list(thresholds)
        self._dirty = True

    def check(self, power: float, now: float) -> list[dict[str, Any]]:
        """Evaluate ``power`` (W) at ``now`` (epoch ms); return events to fire."""
        if self._dirty:
            active: dict[float, _ThresholdState] = {}
            for arg in self._configured:
                threshold = read_threshold(arg)
                if threshold is not None:
                    active[threshold] = self._states.get(threshold) or _ThresholdState()
            self._states = active
            self._dirty = False

        events: list[dict[str, Any]] = []
        for threshold, state in self._states.items():
            if power < threshold * (1 - HYSTERESIS):
                state.above = False
            elif power > threshold and not state.above:
                last = state.last_triggered_at
                if last is not None and now - last < COOLDOWN_MS:
                    state.above = True
                    continue
                events.append(
                    {
                        "id": EVENT_ID,
                        "tokens": {
                            "current_power": js_round(power),
                            "threshold_power": threshold,
                        },
                        "state": {"threshold": threshold},
                    }
                )
                state.above = True
                state.last_triggered_at = now
        return events

    def reset(self) -> None:
        """Forget all threshold states (they are rebuilt from the configuration)."""
        self._states = {}
        self._dirty = True
