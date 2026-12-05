"""Energy-weighted hourly COP for the SCOP calculator (new logic, not a TS port).

Deliberate deviation from the TypeScript (``device.ts`` fed every instantaneous COP result
into ``scop-calculator.ts``; the first Python port sampled one instantaneous COP per hour):
COP results only arrive while the compressor runs, so with a cycling compressor an hourly
sample was almost always taken in the first minute after a start, when the COP is still low
(measured: 7 of 9 samples within 1 minute of a start, sampled mean 2.35 against an energy COP
of 3.94). Instead every accepted COP result of a clock hour (UTC) is accumulated:

* each result counts for ``dt`` = the time since the previous accepted result, capped at
  :data:`MAX_STEP_MS`; after a longer gap (the compressor was off, no results) it counts for
  :data:`DEFAULT_STEP_MS` (one COP interval) so the off period is not credited;
* when the electrical power the COP was computed from is known: heat += cop × P × dt and
  electricity += P × dt; the hour's COP is heat / electricity (energy-weighted);
* when no power is known for any result of the hour (e.g. Carnot estimate only), the hour's COP
  is the time-weighted mean of the results;
* ambient temperature and load ratio are time-weighted means, the method is the one with the
  most counted time.

An hour is only turned into a SCOP measurement when enough was measured: at least
:data:`MIN_ELECTRICITY_WH` (0.05 kWh) of electricity for an energy-weighted hour, or at least
:data:`MIN_RUNNING_MS` (10 minutes) of counted running time for a time-weighted hour. Shorter
hours (a single short start) are dropped rather than recorded as a full hour of operation.

The measurement's timestamp is the start of the hour (epoch ms). Pure logic: time is passed in
as epoch milliseconds; state is JSON-serialisable (``to_dict`` / ``from_dict``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import math
from typing import Any, Final

HOUR_MS: Final = 60 * 60 * 1000
DEFAULT_STEP_MS: Final = 30 * 1000  # the COP calculation interval
MAX_STEP_MS: Final = 2 * 60 * 1000
MIN_ELECTRICITY_WH: Final = 50.0  # 0.05 kWh
MIN_RUNNING_MS: Final = 10 * 60 * 1000


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


@dataclass(slots=True)
class HourlyCopAccumulator:
    """Accumulates the COP results of the current clock hour."""

    hour_start: float | None = None
    last_ms: float | None = None
    heat_wh: float = 0.0
    electricity_wh: float = 0.0
    cop_ms: float = 0.0  # Σ cop × dt (time-weighted fallback)
    running_ms: float = 0.0
    ambient_ms: float = 0.0  # Σ ambient × dt
    load_ms: float = 0.0  # Σ load ratio × dt
    method_ms: dict[str, float] = field(default_factory=dict)
    confidence: str | None = None

    def add(
        self,
        now_ms: float,
        cop: float,
        power_w: float | None,
        method: str,
        ambient: float,
        load_ratio: float,
        confidence: str | None = None,
    ) -> dict[str, Any] | None:
        """Add one accepted COP result; returns the measurement of a completed hour, if any."""
        done = self.flush(now_ms)
        if not math.isfinite(cop) or cop <= 0:
            return done
        if self.hour_start is None:
            self.hour_start = math.floor(now_ms / HOUR_MS) * HOUR_MS
        step = now_ms - self.last_ms if self.last_ms is not None else math.inf
        dt = step if 0 < step <= MAX_STEP_MS else DEFAULT_STEP_MS
        self.last_ms = now_ms
        hours = dt / HOUR_MS
        if power_w is not None and math.isfinite(power_w) and power_w > 0:
            self.heat_wh += cop * power_w * hours
            self.electricity_wh += power_w * hours
        self.cop_ms += cop * dt
        self.running_ms += dt
        self.ambient_ms += ambient * dt
        self.load_ms += load_ratio * dt
        self.method_ms[method] = self.method_ms.get(method, 0.0) + dt
        self.confidence = confidence
        return done

    def flush(self, now_ms: float) -> dict[str, Any] | None:
        """Close the accumulated hour once ``now_ms`` is in a later hour.

        Returns the SCOP measurement (``cop, method, timestamp, ambientTemperature, loadRatio,
        confidence, electricityKwh, runningMinutes``) or None (hour still open, nothing
        accumulated or below the thresholds). The accumulator is reset either way.
        """
        if self.hour_start is None or now_ms < self.hour_start + HOUR_MS:
            return None
        measurement = self.measurement()
        self.reset()
        return measurement

    def measurement(self) -> dict[str, Any] | None:
        """Return the measurement of the accumulated hour (None below the thresholds)."""
        if self.hour_start is None or self.running_ms <= 0:
            return None
        if self.electricity_wh > 0:
            if self.electricity_wh < MIN_ELECTRICITY_WH:
                return None
            cop = self.heat_wh / self.electricity_wh
        else:
            if self.running_ms < MIN_RUNNING_MS:
                return None
            cop = self.cop_ms / self.running_ms
        method = max(self.method_ms.items(), key=lambda item: item[1])[0]
        return {
            "cop": cop,
            "method": method,
            "timestamp": self.hour_start,
            "ambientTemperature": self.ambient_ms / self.running_ms,
            "loadRatio": self.load_ms / self.running_ms,
            "confidence": self.confidence,
            "electricityKwh": self.electricity_wh / 1000,
            "runningMinutes": self.running_ms / 60000,
        }

    def reset(self) -> None:
        """Drop the accumulated hour."""
        self.hour_start = None
        self.last_ms = None
        self.heat_wh = self.electricity_wh = self.cop_ms = 0.0
        self.running_ms = self.ambient_ms = self.load_ms = 0.0
        self.method_ms = {}
        self.confidence = None

    def to_dict(self) -> dict[str, Any]:
        """JSON-serialisable state (the in-progress hour)."""
        return {
            "hour_start": self.hour_start,
            "last_ms": self.last_ms,
            "heat_wh": self.heat_wh,
            "electricity_wh": self.electricity_wh,
            "cop_ms": self.cop_ms,
            "running_ms": self.running_ms,
            "ambient_ms": self.ambient_ms,
            "load_ms": self.load_ms,
            "method_ms": dict(self.method_ms),
            "confidence": self.confidence,
        }

    @classmethod
    def from_dict(cls, data: Any) -> HourlyCopAccumulator:
        """Restore a ``to_dict`` snapshot (an empty accumulator when invalid)."""
        acc = cls()
        if not isinstance(data, Mapping) or _finite(data.get("hour_start")) is None:
            return acc
        acc.hour_start = _finite(data.get("hour_start"))
        acc.last_ms = _finite(data.get("last_ms"))
        acc.heat_wh = _finite(data.get("heat_wh")) or 0.0
        acc.electricity_wh = _finite(data.get("electricity_wh")) or 0.0
        acc.cop_ms = _finite(data.get("cop_ms")) or 0.0
        acc.running_ms = _finite(data.get("running_ms")) or 0.0
        acc.ambient_ms = _finite(data.get("ambient_ms")) or 0.0
        acc.load_ms = _finite(data.get("load_ms")) or 0.0
        methods = data.get("method_ms")
        if isinstance(methods, Mapping):
            acc.method_ms = {
                str(k): v for k, raw in methods.items() if (v := _finite(raw)) is not None
            }
        confidence = data.get("confidence")
        acc.confidence = confidence if isinstance(confidence, str) else None
        if acc.running_ms > 0 and not acc.method_ms:
            acc.reset()
        return acc


def migrate_history(old_version: int, data: Any) -> dict[str, Any]:
    """Migrate the COP history Store data to the current version (3).

    v1 -> v2 (0.9.1): the SCOP history (built from biased instantaneous hourly samples) and the
    old sampling timestamp are dropped once; the rolling COP is kept.
    v2 -> v3 (0.11.0): an empty energy ledger (:mod:`..energy.ledger`) is added; it starts
    counting at the upgrade (nothing can be reconstructed from the sampled history).
    """
    result: dict[str, Any] = dict(data) if isinstance(data, Mapping) else {}
    if old_version < 2:
        result.pop("scop", None)
        result.pop("last_scop_sample", None)
        result.pop("scop_hour", None)
    if old_version < 3:
        result.setdefault("ledger", {"buckets": [], "heat_produced_kwh": 0.0})
    return result
