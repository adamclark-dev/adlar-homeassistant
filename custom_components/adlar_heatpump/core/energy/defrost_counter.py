"""Port of lib/shared/defrost-24h-counter.ts (rolling 24 h defrost count and minutes)."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Final, TypeGuard

from ..util.jscompat import js_round

WINDOW_MS: Final = 24 * 60 * 60 * 1000


@dataclass(slots=True, frozen=True)
class DefrostEvent:
    """Completed defrost cycle: end time (epoch ms) and duration (s)."""

    timestamp: float
    duration_sec: float

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict (persistence format)."""
        return {"timestamp": self.timestamp, "durationSec": self.duration_sec}


def _finite(value: Any) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class Defrost24hCounter:
    """Completed defrost cycles of the past 24 hours."""

    def __init__(self) -> None:
        """Create an empty counter."""
        self._events: list[DefrostEvent] = []

    @classmethod
    def restore(cls, raw: Any, now: float) -> Defrost24hCounter:
        """Restore stored events (``[{timestamp, durationSec}]``); invalid ones are dropped."""
        counter = cls()
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                ts = item.get("timestamp")
                dur = item.get("durationSec")
                if _finite(ts) and _finite(dur) and dur >= 0:
                    counter._events.append(DefrostEvent(float(ts), float(dur)))
        counter.trim(now)
        return counter

    def record(self, duration_sec: float, now: float) -> None:
        """Record a completed defrost cycle ending at ``now``."""
        if not _finite(duration_sec) or duration_sec < 0:
            return
        self._events.append(DefrostEvent(now, float(duration_sec)))
        self.trim(now)

    def trim(self, now: float) -> None:
        """Drop events older than 24 hours."""
        cutoff = now - WINDOW_MS
        self._events = [e for e in self._events if e.timestamp >= cutoff]

    def get_stats(self, now: float) -> dict[str, float]:
        """``{count, minutes}`` (minutes rounded to 0.1)."""
        self.trim(now)
        total_minutes = 0.0
        for e in self._events:
            total_minutes += e.duration_sec / 60
        return {"count": len(self._events), "minutes": js_round(total_minutes * 10) / 10}

    def get_events(self) -> list[dict[str, Any]]:
        """Events for persistence."""
        return [e.to_dict() for e in self._events]
