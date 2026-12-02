"""Port of lib/shared/adaptive/model-history.ts (G19: hourly mean of C, UA, P_int over one day).

The pre-heat estimate uses the mean over the day so its outcome does not depend on the hour at
which it is asked. State dicts use the TS layout (``hours``/``current`` with ``C``/``UA``/``pInt``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any

MS_PER_HOUR = 3600 * 1000


@dataclass(frozen=True, slots=True)
class ModelParameters:
    """C (kWh/°C), UA (kW/°C) and P_int (kW)."""

    C: float
    UA: float
    p_int: float

    def to_dict(self) -> dict[str, float]:
        """TS-shaped dict ``{C, UA, pInt}``."""
        return {"C": self.C, "UA": self.UA, "pInt": self.p_int}


def _finite(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _extract(model: object) -> tuple[Any, Any, Any] | None:
    """(C, UA, pInt) from a mapping with TS keys or an object with C/UA/p_int attributes."""
    if isinstance(model, Mapping):
        return model.get("C"), model.get("UA"), model.get("pInt")
    if model is None:
        return None
    if all(hasattr(model, a) for a in ("C", "UA", "p_int")):
        return model.C, model.UA, model.p_int  # type: ignore[attr-defined]
    return None


def _is_valid_model(model: object) -> bool:
    values = _extract(model)
    if values is None:
        return False
    c, ua, p_int = values
    return _finite(c) and c > 0 and _finite(ua) and ua > 0 and _finite(p_int)


class ModelHistory:
    """Mean of the learned model per clock hour for the past day."""

    MAX_HOURS = 24
    MIN_SAMPLES_PER_HOUR = 6
    MIN_HOURS = 18

    def __init__(self) -> None:
        """Start empty."""
        self._hours: list[dict[str, float]] = []
        self._current: dict[str, float] | None = None

    def add_sample(self, timestamp_ms: float, model: object) -> bool:
        """Add the model after one accepted sample; True when an hour was completed (persist)."""
        if not _finite(timestamp_ms) or not _is_valid_model(model):
            return False
        values = _extract(model)
        assert values is not None
        c, ua, p_int = values
        hour = math.floor(timestamp_ms / MS_PER_HOUR)
        completed = False
        if self._current is not None and self._current["hour"] != hour:
            completed = self._close_current_hour()
        if self._current is None:
            self._current = {"hour": hour, "C": 0, "UA": 0, "pInt": 0, "count": 0}
        self._current["C"] += c
        self._current["UA"] += ua
        self._current["pInt"] += p_int
        self._current["count"] += 1
        self._prune(hour)
        return completed

    def get_mean(self, now_ms: float) -> ModelParameters | None:
        """Mean over the completed hours of the past day, or ``None`` with fewer than 18 hours."""
        now_hour = math.floor(now_ms / MS_PER_HOUR)
        recent = [h for h in self._hours if now_hour - self.MAX_HOURS <= h["hour"] <= now_hour]
        if len(recent) < self.MIN_HOURS:
            return None

        def mean(key: str) -> float:
            total = 0.0
            for h in recent:
                total = total + h[key]
            return total / len(recent)

        return ModelParameters(C=mean("C"), UA=mean("UA"), p_int=mean("pInt"))

    def get_hour_count(self) -> int:
        """Return number of completed hours kept."""
        return len(self._hours)

    def clear(self) -> None:
        """Forget everything (after a model reset)."""
        self._hours = []
        self._current = None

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
                {"hour": h["hour"], "C": h["C"], "UA": h["UA"], "pInt": h["pInt"]}
                for h in hours
                if _is_valid_model(h) and _finite(h.get("hour"))
            ]
            if isinstance(hours, list)
            else []
        )
        self._hours.sort(key=lambda h: h["hour"])
        c = raw.get("current")
        if (
            isinstance(c, Mapping)
            and _finite(c.get("hour"))
            and _finite(c.get("count"))
            and c["count"] > 0
            and all(_finite(c.get(k)) for k in ("C", "UA", "pInt"))
            and _is_valid_model(
                {
                    "C": c["C"] / c["count"],
                    "UA": c["UA"] / c["count"],
                    "pInt": c["pInt"] / c["count"],
                }
            )
        ):
            self._current = {
                "hour": c["hour"],
                "C": c["C"],
                "UA": c["UA"],
                "pInt": c["pInt"],
                "count": c["count"],
            }
        else:
            self._current = None
        return len(self._hours) > 0 or self._current is not None

    def _close_current_hour(self) -> bool:
        c = self._current
        self._current = None
        if c is None or c["count"] < self.MIN_SAMPLES_PER_HOUR:
            return False
        self._hours.append(
            {
                "hour": c["hour"],
                "C": c["C"] / c["count"],
                "UA": c["UA"] / c["count"],
                "pInt": c["pInt"] / c["count"],
            }
        )
        return True

    def _prune(self, now_hour: int) -> None:
        oldest = now_hour - self.MAX_HOURS
        if self._hours and self._hours[0]["hour"] < oldest:
            self._hours = [h for h in self._hours if h["hour"] >= oldest]
