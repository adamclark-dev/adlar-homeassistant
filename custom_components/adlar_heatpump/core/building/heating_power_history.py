"""Port of lib/shared/adaptive/heating-power-history.ts (G14, ADR-062 B7).

Mean thermal power per clock hour for the past week; the highest hourly mean is the heating
power the pre-heat estimate uses. State dicts use the TS layout.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

MS_PER_HOUR = 3600 * 1000


def _finite(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


class HeatingPowerHistory:
    """Hourly mean thermal power over one week."""

    MAX_HOURS = 168
    MIN_SAMPLES_PER_HOUR = 6
    MIN_HOURS = 24
    MAX_PLAUSIBLE_COP = 8
    MAX_PLAUSIBLE_POWER_KW = 20

    def __init__(self) -> None:
        """Start empty."""
        self._hours: list[dict[str, float]] = []
        self._current: dict[str, float] | None = None

    @staticmethod
    def thermal_power_kw(electric_power_w: float | None, cop: float | None) -> float:
        """Thermal power of one sample, capped; a ``None`` COP means compressor off (0 kW)."""
        if (
            cop is None
            or not _finite(cop)
            or cop <= 0
            or electric_power_w is None
            or not _finite(electric_power_w)
            or electric_power_w <= 0
        ):
            return 0
        kw = (electric_power_w / 1000) * min(cop, HeatingPowerHistory.MAX_PLAUSIBLE_COP)
        return min(kw, HeatingPowerHistory.MAX_PLAUSIBLE_POWER_KW)

    def add_sample(self, timestamp_ms: float, thermal_power_kw: float) -> bool:
        """Add one sample; True when an hour was completed (persist)."""
        if not _finite(timestamp_ms) or not _finite(thermal_power_kw):
            return False
        hour = math.floor(timestamp_ms / MS_PER_HOUR)
        kw = max(0, thermal_power_kw)
        completed = False
        if self._current is not None and self._current["hour"] != hour:
            completed = self._close_current_hour()
        if self._current is None:
            self._current = {"hour": hour, "sumKw": 0, "count": 0}
        self._current["sumKw"] += kw
        self._current["count"] += 1
        self._prune(hour)
        return completed

    def get_max_hourly_mean_kw(self, now_ms: float) -> float | None:
        """Highest hourly mean of the past week, or ``None`` with fewer than 24 hours."""
        now_hour = math.floor(now_ms / MS_PER_HOUR)
        recent = [h for h in self._hours if now_hour - self.MAX_HOURS < h["hour"] <= now_hour]
        if len(recent) < self.MIN_HOURS:
            return None
        highest = max(h["meanKw"] for h in recent)
        return highest if highest > 0 else None

    def get_hour_count(self) -> int:
        """Return number of completed hours kept."""
        return len(self._hours)

    def get_state(self) -> dict[str, Any]:
        """Return persistable state (TS layout)."""
        return {
            "hours": [dict(h) for h in self._hours],
            "current": dict(self._current) if self._current is not None else None,
        }

    to_dict = get_state

    def restore_state(self, raw: object) -> bool:
        """Restore persisted state; invalid entries are dropped. False when nothing usable."""
        if not isinstance(raw, Mapping):
            return False
        hours = raw.get("hours")
        self._hours = (
            [
                {"hour": h["hour"], "meanKw": min(h["meanKw"], self.MAX_PLAUSIBLE_POWER_KW)}
                for h in hours
                if isinstance(h, Mapping)
                and _finite(h.get("hour"))
                and _finite(h.get("meanKw"))
                and h["meanKw"] >= 0
            ]
            if isinstance(hours, list)
            else []
        )
        self._hours.sort(key=lambda h: h["hour"])
        c = raw.get("current")
        if (
            isinstance(c, Mapping)
            and _finite(c.get("hour"))
            and _finite(c.get("sumKw"))
            and _finite(c.get("count"))
            and c["count"] > 0
        ):
            self._current = {"hour": c["hour"], "sumKw": c["sumKw"], "count": c["count"]}
        else:
            self._current = None
        return len(self._hours) > 0 or self._current is not None

    def _close_current_hour(self) -> bool:
        c = self._current
        self._current = None
        if c is None or c["count"] < self.MIN_SAMPLES_PER_HOUR:
            return False
        self._hours.append({"hour": c["hour"], "meanKw": c["sumKw"] / c["count"]})
        return True

    def _prune(self, now_hour: int) -> None:
        oldest = now_hour - self.MAX_HOURS
        if self._hours and self._hours[0]["hour"] <= oldest:
            self._hours = [h for h in self._hours if h["hour"] > oldest]
