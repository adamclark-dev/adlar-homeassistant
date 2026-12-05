"""Self-tuning app heating curve (new in 0.10.0, no TypeScript original).

In the positional modes the recommendation is ``app curve(outdoor) + Kp·e + I``. A persistent
integral term ``I`` means the curve is wrong for this house: positive = the rooms need more
supply temperature than the curve gives. This module learns from ``I`` and moves the curve so
the integral can return towards zero.

Recording (:meth:`CurveAutotune.record`, every adaptive cycle the caller deems representative:
heating with the compressor allowed, no coast / defrost / DHW, no price or room-target shift,
basis = app curve): ``I`` and the outdoor temperature go into hourly bins (UTC hour start,
sums + count) of the last :data:`BUFFER_DAYS` days. An hour is *valid* with at least
:data:`MIN_SAMPLES_PER_HOUR` samples (30 minutes of 5-minute cycles).

Once per local day (:meth:`CurveAutotune.new_day`: the first call on a new local date, time zone
injected, so DST days are handled by the calendar), :meth:`CurveAutotune.evaluate`:

* **offset**: with at least :data:`MIN_OFFSET_HOURS` valid hours in the last 3 days and
  ``|mean I| >= 0.5 °C``: both curve points move by 50 % of the mean, at most ±1 °C;
* **slope**: with valid hours on at least :data:`SLOPE_MIN_DAYS` local days and an outdoor
  spread (hourly means) of at least :data:`SLOPE_MIN_SPREAD_K`: least squares
  ``I = a + b·Tout`` over the buffer; when ``|b| >= 0.05 °C/K`` the curve rotates around the mean
  outdoor temperature by 50 % of ``b`` (scaled so neither point moves more than ±1 °C);
* the combined change per point is at most ±1 °C per day; with ``allow_lower=False`` (comfort
  guard: a heated room was cold for more than an hour that day) no point is lowered; the result
  is rounded to 0.1 °C and clamped to the app-curve limits (``atMinus15`` 20-65, ``atPlus15``
  15-50, ``atMinus15 >= atPlus15``).

Bumpless: the caller subtracts :attr:`TuneResult.integral_shift` (the curve change at the current
outdoor temperature) from the integral, and the recorded bins are shifted by the curve change at
their own outdoor temperature, so the recommendation does not jump and the next evaluation does
not count the same deviation twice.

The last :data:`LOG_SIZE` changes are kept. Time is injected (epoch ms, ``tzinfo``); the state
is JSON-serialisable (:meth:`CurveAutotune.to_dict` / :meth:`CurveAutotune.from_dict`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, tzinfo
import math
from typing import Any, Final

from ..util.jscompat import iso_from_ms, js_round_to
from .positional_pi import AppCurve

HOUR_MS: Final = 3_600_000
DAY_MS: Final = 24 * HOUR_MS
BUFFER_DAYS: Final = 14
MIN_SAMPLES_PER_HOUR: Final = 6
OFFSET_WINDOW_MS: Final = 3 * DAY_MS
MIN_OFFSET_HOURS: Final = 24
OFFSET_THRESHOLD_C: Final = 0.5
OFFSET_GAIN: Final = 0.5
MAX_STEP_C: Final = 1.0
SLOPE_MIN_DAYS: Final = 7
SLOPE_MIN_SPREAD_K: Final = 4.0
SLOPE_THRESHOLD: Final = 0.05
SLOPE_GAIN: Final = 0.5
LOG_SIZE: Final = 30
CURVE_LIMITS: Final[dict[str, tuple[float, float]]] = {
    "atMinus15": (20.0, 65.0),
    "atPlus15": (15.0, 50.0),
}


def _finite(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _curve_at(d_minus15: float, d_plus15: float, outdoor: float) -> float:
    """Linear interpolation of a per-point change at an outdoor temperature."""
    return d_minus15 + (d_plus15 - d_minus15) * (outdoor + 15) / 30


@dataclass(slots=True)
class HourBin:
    """Sums of one UTC clock hour."""

    hour_ms: int
    count: int = 0
    sum_i: float = 0.0
    sum_t: float = 0.0

    @property
    def mean_i(self) -> float:
        """Mean integral of the hour."""
        return self.sum_i / self.count if self.count else 0.0

    @property
    def mean_t(self) -> float:
        """Mean outdoor temperature of the hour."""
        return self.sum_t / self.count if self.count else 0.0

    @property
    def valid(self) -> bool:
        """Enough samples to use the hour."""
        return self.count >= MIN_SAMPLES_PER_HOUR


@dataclass(frozen=True, slots=True)
class TuneResult:
    """Outcome of a daily evaluation that changed the curve."""

    previous: AppCurve
    curve: AppCurve
    integral_shift: float  # subtract from the positional integral (bumpless)
    reason: str
    log_entry: dict[str, Any]


class CurveAutotune:
    """Learns the app heating curve from the positional integral (see the module docstring)."""

    def __init__(self) -> None:
        """Start with an empty buffer and log."""
        self.bins: dict[int, HourBin] = {}
        self.log: list[dict[str, Any]] = []
        self.last_day: str | None = None  # local date (ISO) of the last daily check

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "bins": [[b.hour_ms, b.count, b.sum_i, b.sum_t] for b in self.bins.values()],
            "log": [dict(entry) for entry in self.log],
            "last_day": self.last_day,
        }

    @classmethod
    def from_dict(cls, data: Any) -> CurveAutotune:
        """Lenient restore: invalid entries are dropped."""
        tune = cls()
        if not isinstance(data, Mapping):
            return tune
        for raw in data.get("bins") or []:
            if (
                isinstance(raw, list)
                and len(raw) == 4
                and all(_finite(v) for v in raw)
                and raw[1] > 0
            ):
                hour = int(raw[0])
                tune.bins[hour] = HourBin(hour, int(raw[1]), float(raw[2]), float(raw[3]))
        log = data.get("log")
        if isinstance(log, list):
            tune.log = [dict(e) for e in log if isinstance(e, Mapping)][-LOG_SIZE:]
        last_day = data.get("last_day")
        tune.last_day = last_day if isinstance(last_day, str) else None
        return tune

    def reset_samples(self) -> None:
        """Forget the recorded integral (the user changed the curve or the control mode)."""
        self.bins.clear()

    # ------------------------------------------------------------------ recording
    def record(self, now_ms: float, integral: float, outdoor: float) -> None:
        """Add one representative cycle (integral and outdoor temperature in °C)."""
        if not _finite(integral) or not _finite(outdoor):
            return
        hour = int(math.floor(now_ms / HOUR_MS) * HOUR_MS)
        entry = self.bins.get(hour)
        if entry is None:
            entry = self.bins[hour] = HourBin(hour)
        entry.count += 1
        entry.sum_i += integral
        entry.sum_t += outdoor
        self._prune(now_ms)

    def _prune(self, now_ms: float) -> None:
        cutoff = now_ms - BUFFER_DAYS * DAY_MS
        for hour in [h for h in self.bins if h < cutoff]:
            del self.bins[hour]

    def valid_bins(self, since_ms: float | None = None) -> list[HourBin]:
        """Return the valid hours (optionally from ``since_ms`` on), oldest first."""
        return sorted(
            (
                b
                for b in self.bins.values()
                if b.valid and (since_ms is None or b.hour_ms >= since_ms)
            ),
            key=lambda b: b.hour_ms,
        )

    # ------------------------------------------------------------------ daily evaluation
    def new_day(self, now_ms: float, tz: tzinfo) -> bool:
        """Return True once per new local date (the first call only remembers the date)."""
        today = datetime.fromtimestamp(now_ms / 1000, tz=tz).date().isoformat()
        if self.last_day == today:
            return False
        first = self.last_day is None
        self.last_day = today
        return not first

    def offset_estimate(self, now_ms: float) -> tuple[float, int]:
        """(mean integral, valid hours) of the offset window (last 3 days)."""
        recent = self.valid_bins(now_ms - OFFSET_WINDOW_MS)
        if not recent:
            return 0.0, 0
        return sum(b.mean_i for b in recent) / len(recent), len(recent)

    def slope_estimate(self, tz: tzinfo) -> tuple[float, float] | None:
        """(b °C/K, mean outdoor) of ``I = a + b·Tout``, or None without enough spread / days."""
        bins = self.valid_bins()
        days = {datetime.fromtimestamp(b.hour_ms / 1000, tz=tz).date() for b in bins}
        if len(days) < SLOPE_MIN_DAYS:
            return None
        temps = [b.mean_t for b in bins]
        if max(temps) - min(temps) < SLOPE_MIN_SPREAD_K:
            return None
        mean_t = sum(temps) / len(temps)
        mean_i = sum(b.mean_i for b in bins) / len(bins)
        sxx = sum((t - mean_t) ** 2 for t in temps)
        if sxx <= 0:
            return None
        sxy = sum((b.mean_t - mean_t) * (b.mean_i - mean_i) for b in bins)
        return sxy / sxx, mean_t

    def evaluate(
        self,
        now_ms: float,
        tz: tzinfo,
        curve: AppCurve,
        *,
        outdoor_now: float | None,
        allow_lower: bool = True,
    ) -> TuneResult | None:
        """Daily evaluation (see the module docstring); None when the curve stays."""
        mean_i, hours = self.offset_estimate(now_ms)
        if hours < MIN_OFFSET_HOURS:
            return None
        offset = 0.0
        reasons: list[str] = []
        if abs(mean_i) >= OFFSET_THRESHOLD_C:
            offset = max(-MAX_STEP_C, min(MAX_STEP_C, OFFSET_GAIN * mean_i))
            reasons.append(f"offset: mean integral {mean_i:+.2f} °C over {hours} h")
        slope_m = slope_p = 0.0
        slope = self.slope_estimate(tz)
        if slope is not None and abs(slope[0]) >= SLOPE_THRESHOLD:
            b, mean_t = slope
            slope_m = SLOPE_GAIN * b * (-15 - mean_t)
            slope_p = SLOPE_GAIN * b * (15 - mean_t)
            largest = max(abs(slope_m), abs(slope_p))
            if largest > MAX_STEP_C:
                slope_m *= MAX_STEP_C / largest
                slope_p *= MAX_STEP_C / largest
            reasons.append(f"slope: integral {b:+.3f} °C/K around {mean_t:.1f} °C outdoor")
        if not reasons:
            return None

        def step(value: float) -> float:
            value = max(-MAX_STEP_C, min(MAX_STEP_C, value))
            return value if allow_lower else max(0.0, value)

        lo_m, hi_m = CURVE_LIMITS["atMinus15"]
        lo_p, hi_p = CURVE_LIMITS["atPlus15"]
        new_m = js_round_to(max(lo_m, min(hi_m, curve["atMinus15"] + step(offset + slope_m))), 1)
        new_p = js_round_to(max(lo_p, min(hi_p, curve["atPlus15"] + step(offset + slope_p))), 1)
        # never rising with the outdoor temperature (new_m >= 20 also fits atPlus15)
        new_p = min(new_p, new_m)
        d_m = js_round_to(new_m - curve["atMinus15"], 1)
        d_p = js_round_to(new_p - curve["atPlus15"], 1)
        if d_m == 0 and d_p == 0:
            return None

        for entry in self.bins.values():  # bumpless: the recorded deviations are now absorbed
            entry.sum_i -= _curve_at(d_m, d_p, entry.mean_t) * entry.count
        shift = _curve_at(d_m, d_p, outdoor_now) if outdoor_now is not None else (d_m + d_p) / 2
        previous: AppCurve = {"atMinus15": curve["atMinus15"], "atPlus15": curve["atPlus15"]}
        new_curve: AppCurve = {"atMinus15": new_m, "atPlus15": new_p}
        reason = "; ".join(reasons)
        if not allow_lower and min(offset + slope_m, offset + slope_p) < 0:
            reason += " (comfort guard: not lowered)"
        log_entry = {
            "at": iso_from_ms(now_ms),
            "from": dict(previous),
            "to": dict(new_curve),
            "reason": reason,
            "mean_integral": js_round_to(mean_i, 2),
            "slope": js_round_to(slope[0], 3) if slope is not None else None,
            "hours": hours,
        }
        self.log.append(log_entry)
        self.log = self.log[-LOG_SIZE:]
        return TuneResult(previous, new_curve, shift, reason, log_entry)

    def status(self, now_ms: float, tz: tzinfo, *, enabled: bool) -> dict[str, Any]:
        """Attributes for the adaptive status (diagnostics)."""
        mean_i, hours = self.offset_estimate(now_ms)
        slope = self.slope_estimate(tz)
        return {
            "enabled": enabled,
            "valid_hours_3d": hours,
            "mean_integral_3d": js_round_to(mean_i, 2) if hours else None,
            "slope": js_round_to(slope[0], 3) if slope is not None else None,
            "last_change": dict(self.log[-1]) if self.log else None,
            "changes": len(self.log),
        }
