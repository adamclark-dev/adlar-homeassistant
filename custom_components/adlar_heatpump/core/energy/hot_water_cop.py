"""Hot water efficiency (COP) per heating cycle of a DHW heat pump (new logic, not a TS port).

Estimate for heat pump water heaters that report a single tank temperature and per-interval
compressor / electric heater energy (Fjord: DPS 105, 160 and 159), not a measurement:

* a cycle starts when the compressor starts (snapshot of tank temperature, time and the
  accumulated compressor and heater energy) and ends when it stops (end temperature and time);
* the energy of a 15-minute interval is only reported at / after the end of that interval, so
  a cycle is finalised later: once a compressor delta was counted in a wall-clock interval
  window after the one containing the end time (plus up to 2 minutes for the heater delta of
  the same interval, which may arrive in a separate message), or at the latest 35 minutes
  after the end;
* heat = V × 4.186 × (T_end − T_start) / 3600 kWh (mixed-tank model: the whole tank is assumed
  to be at the measured temperature); electricity = compressor delta + heater delta; COP =
  heat / electricity.

A cycle is rejected (not counted, the reason is recorded) when the electric heater used more
than 0.02 kWh, the temperature rose less than 2 K, less than 0.05 kWh was used, it lasted
less than 10 minutes, the COP is outside 0.8-8 (e.g. hot water was drawn during heating), data
was missing, the connection dropped during the cycle (``gap``) or the next cycle started before
the compressor energy of this one's last interval was counted (``overlap``: that interval holds
energy of both, so both cycles are rejected).

Limits: hot water drawn during a cycle lowers the figure (it is heat the tank no longer
holds), stratification makes a single sensor read low or high, standby losses during the cycle
are ignored and the tank temperature is reported in whole degrees. The pre-start part of the
first interval and the post-end part of the last interval are included in the energy; the
compressor is idle then, so they add (almost) nothing.

Defrost (``df``) counts as part of a running cycle. Cycles that were running when tracking
started (e.g. after a restart) are not tracked. Only accepted cycles of the last 30 days are
kept (bounded list); the running / pending cycle is not persisted.

Pure logic: time is passed in as epoch milliseconds.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any, Final, TypeGuard

from .hot_water import WATER_HEAT_CAPACITY_KJ_PER_L_K

MINUTE_MS: Final = 60_000
DAY_MS: Final = 24 * 60 * MINUTE_MS

MAX_HEATER_KWH: Final = 0.02
MIN_TEMP_RISE_K: Final = 2.0
MIN_ELECTRICITY_KWH: Final = 0.05
MIN_DURATION_MS: Final = 10 * MINUTE_MS
COP_MIN: Final = 0.8
COP_MAX: Final = 8.0
FINALISE_FALLBACK_MS: Final = 35 * MINUTE_MS
HEATER_GRACE_MS: Final = 2 * MINUTE_MS
HISTORY_MS: Final = 30 * DAY_MS
WEEK_MS: Final = 7 * DAY_MS
MAX_CYCLES: Final = 1000  # far above 30 days of realistic DHW cycles

REASON_HEATER: Final = "heater"
REASON_SMALL_RISE: Final = "small_rise"
REASON_LOW_ENERGY: Final = "low_energy"
REASON_SHORT: Final = "short"
REASON_COP_RANGE: Final = "cop_out_of_range"
REASON_MISSING: Final = "missing_data"
REASON_GAP: Final = "gap"
REASON_OVERLAP: Final = "overlap"
REASONS: Final = (
    REASON_HEATER,
    REASON_SMALL_RISE,
    REASON_LOW_ENERGY,
    REASON_SHORT,
    REASON_COP_RANGE,
    REASON_MISSING,
    REASON_GAP,
    REASON_OVERLAP,
)


def _finite(value: Any) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@dataclass(frozen=True, slots=True)
class HotWaterCycle:
    """An accepted heating cycle."""

    start_ms: float
    end_ms: float
    temp_start: float
    temp_end: float
    heat_kwh: float
    electricity_kwh: float
    cop: float

    @property
    def temperature_rise(self) -> float:
        """Tank temperature rise (K)."""
        return self.temp_end - self.temp_start

    @property
    def duration_min(self) -> float:
        """Compressor run time (minutes)."""
        return (self.end_ms - self.start_ms) / MINUTE_MS

    def to_dict(self) -> dict[str, Any]:
        """JSON-serialisable form."""
        return {
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "temp_start": self.temp_start,
            "temp_end": self.temp_end,
            "heat_kwh": self.heat_kwh,
            "electricity_kwh": self.electricity_kwh,
            "cop": self.cop,
        }

    @classmethod
    def from_dict(cls, data: Any) -> HotWaterCycle | None:
        """Restore a stored cycle (None when invalid)."""
        if not isinstance(data, Mapping):
            return None
        fields = (
            "start_ms",
            "end_ms",
            "temp_start",
            "temp_end",
            "heat_kwh",
            "electricity_kwh",
            "cop",
        )
        values: list[float] = []
        for name in fields:
            value = data.get(name)
            if not _finite(value):
                return None
            values.append(float(value))
        cycle = cls(*values)
        if cycle.electricity_kwh <= 0 or cycle.heat_kwh <= 0 or cycle.end_ms < cycle.start_ms:
            return None
        return cycle


@dataclass(frozen=True, slots=True)
class CycleOutcome:
    """Result of a finalised cycle: accepted (``cycle``) or rejected (``reason``)."""

    end_ms: float
    cycle: HotWaterCycle | None = None
    reason: str | None = None

    @property
    def accepted(self) -> bool:
        """Whether the cycle counts."""
        return self.cycle is not None


@dataclass(frozen=True, slots=True)
class CopSummary:
    """Totals of the accepted cycles in a time window."""

    cop: float
    heat_kwh: float
    electricity_kwh: float
    cycles: int


@dataclass(slots=True)
class _Cycle:
    """A running (``end_ms`` None) or ended cycle waiting for its energy."""

    start_ms: float
    temp_start: float | None
    compressor_kwh: float | None
    heater_kwh: float | None
    invalid: str | None = None
    end_ms: float | None = None
    temp_end: float | None = None
    compressor_counted_ms: float | None = None
    heater_counted: bool = False


class HotWaterCopTracker:
    """Detects compressor heating cycles and computes their hot water COP."""

    def __init__(self, tank_volume_l: float, interval_minutes: int = 15) -> None:
        """Create a tracker for a tank volume (L) and the device energy interval."""
        self.tank_volume_l = float(tank_volume_l)
        self.interval_ms = interval_minutes * MINUTE_MS
        self.cycles: list[HotWaterCycle] = []
        self.heat_delivered_kwh = 0.0
        self.rejected: dict[str, int] = {}
        self.last_outcome: CycleOutcome | None = None
        self._compressor_on: bool | None = None
        self._running: _Cycle | None = None
        self._pending: _Cycle | None = None

    # ------------------------------------------------------------------ input

    def update(
        self,
        now_ms: float,
        *,
        compressor_on: bool | None,
        tank_temp: float | None,
        compressor_kwh: float | None,
        heater_kwh: float | None,
        compressor_counted: bool = False,
        heater_counted: bool = False,
    ) -> list[CycleOutcome]:
        """Process one device message (or a timer tick with ``compressor_on`` None).

        ``compressor_kwh`` / ``heater_kwh`` are the accumulated energy totals after this
        message; ``*_counted`` tell whether this message counted a new interval delta.
        Returns the cycles finalised by this call.
        """
        outcomes: list[CycleOutcome] = []
        pending = self._pending
        if pending is not None and pending.end_ms is not None:
            end_window = self._window(pending.end_ms)
            after_end = self._window(now_ms) > end_window
            if compressor_counted and after_end and pending.compressor_counted_ms is None:
                pending.compressor_counted_ms = now_ms
            if heater_counted and after_end:
                pending.heater_counted = True
            if self._ready(pending, now_ms):
                outcomes.append(self._finalise(pending, now_ms, compressor_kwh, heater_kwh))
        if compressor_on is not None:
            outcomes.extend(
                self._on_compressor(now_ms, compressor_on, tank_temp, compressor_kwh, heater_kwh)
            )
        return outcomes

    def tick(
        self, now_ms: float, compressor_kwh: float | None, heater_kwh: float | None
    ) -> list[CycleOutcome]:
        """Timer tick: finalise a pending cycle whose energy is (assumed) complete."""
        return self.update(
            now_ms,
            compressor_on=None,
            tank_temp=None,
            compressor_kwh=compressor_kwh,
            heater_kwh=heater_kwh,
        )

    def interrupt(self, now_ms: float) -> list[CycleOutcome]:
        """Reject the running and pending cycle after a connection loss (``gap``)."""
        outcomes = [
            self._reject(cycle.end_ms or now_ms, REASON_GAP)
            for cycle in (self._pending, self._running)
            if cycle is not None
        ]
        self._pending = None
        self._running = None
        self._compressor_on = None
        return outcomes

    # ------------------------------------------------------------------ results

    @property
    def last_cycle(self) -> HotWaterCycle | None:
        """The most recent accepted cycle."""
        return self.cycles[-1] if self.cycles else None

    @property
    def state(self) -> str:
        """``idle``, ``heating`` (cycle running) or ``waiting_for_energy``."""
        if self._running is not None:
            return "heating"
        if self._pending is not None:
            return "waiting_for_energy"
        return "idle"

    def summary(self, now_ms: float, window_ms: float = WEEK_MS) -> CopSummary | None:
        """Σheat / Σelectricity of the accepted cycles that ended in the window."""
        cutoff = now_ms - window_ms
        selected = [c for c in self.cycles if c.end_ms >= cutoff]
        electricity = sum(c.electricity_kwh for c in selected)
        if not selected or electricity <= 0:
            return None
        heat = sum(c.heat_kwh for c in selected)
        return CopSummary(heat / electricity, heat, electricity, len(selected))

    # ------------------------------------------------------------------ persistence

    def to_dict(self) -> dict[str, Any]:
        """JSON-serialisable state (accepted cycles, totals, rejection counts)."""
        return {
            "cycles": [c.to_dict() for c in self.cycles],
            "heat_delivered_kwh": self.heat_delivered_kwh,
            "rejected": dict(self.rejected),
        }

    def load_dict(self, data: Any, now_ms: float) -> None:
        """Restore :meth:`to_dict` data (invalid entries are dropped)."""
        if not isinstance(data, Mapping):
            return
        raw_cycles = data.get("cycles")
        if isinstance(raw_cycles, list):
            cycles = [c for item in raw_cycles if (c := HotWaterCycle.from_dict(item)) is not None]
            self.cycles = sorted(cycles, key=lambda c: c.end_ms)
            self._trim(now_ms)
        heat = data.get("heat_delivered_kwh")
        self.heat_delivered_kwh = float(heat) if _finite(heat) and heat >= 0 else 0.0
        rejected = data.get("rejected")
        if isinstance(rejected, Mapping):
            self.rejected = {
                str(k): int(v)
                for k, v in rejected.items()
                if k in REASONS and isinstance(v, int) and not isinstance(v, bool) and v >= 0
            }

    @classmethod
    def from_dict(
        cls, data: Any, tank_volume_l: float, now_ms: float, interval_minutes: int = 15
    ) -> HotWaterCopTracker:
        """Create a tracker from stored data."""
        tracker = cls(tank_volume_l, interval_minutes)
        tracker.load_dict(data, now_ms)
        return tracker

    # ------------------------------------------------------------------ internals

    def _window(self, ms: float) -> int:
        return math.floor(ms / self.interval_ms)

    def _on_compressor(
        self,
        now_ms: float,
        on: bool,
        tank_temp: float | None,
        compressor_kwh: float | None,
        heater_kwh: float | None,
    ) -> list[CycleOutcome]:
        outcomes: list[CycleOutcome] = []
        previous, self._compressor_on = self._compressor_on, on
        if previous is False and on:
            invalid: str | None = None
            if (pending := self._pending) is not None:
                if pending.compressor_counted_ms is not None:
                    # its last interval is counted (only the heater grace was left)
                    outcomes.append(self._finalise(pending, now_ms, compressor_kwh, heater_kwh))
                else:
                    # this cycle's first interval also holds the tail of the pending one
                    self._pending = None
                    outcomes.append(self._reject(pending.end_ms or now_ms, REASON_OVERLAP))
                    invalid = REASON_OVERLAP
            values = (tank_temp, compressor_kwh, heater_kwh)
            if invalid is None and not all(_finite(v) for v in values):
                invalid = REASON_MISSING
            self._running = _Cycle(
                start_ms=now_ms,
                temp_start=tank_temp,
                compressor_kwh=compressor_kwh,
                heater_kwh=heater_kwh,
                invalid=invalid,
            )
        elif previous and not on and (running := self._running) is not None:
            self._running = None
            running.end_ms = now_ms
            running.temp_end = tank_temp
            if running.invalid is None and not _finite(tank_temp):
                running.invalid = REASON_MISSING
            if running.invalid is not None:
                # no need to wait for the energy of a cycle that is rejected anyway
                outcomes.append(self._reject(now_ms, running.invalid))
            else:
                self._pending = running
        return outcomes

    def _ready(self, pending: _Cycle, now_ms: float) -> bool:
        if pending.end_ms is None:
            return False
        if now_ms - pending.end_ms >= FINALISE_FALLBACK_MS:
            return True
        counted = pending.compressor_counted_ms
        if counted is None:
            return False
        return pending.heater_counted or now_ms - counted >= HEATER_GRACE_MS

    def _finalise(
        self,
        cycle: _Cycle,
        now_ms: float,
        compressor_kwh: float | None,
        heater_kwh: float | None,
    ) -> CycleOutcome:
        self._pending = None
        end_ms = cycle.end_ms if cycle.end_ms is not None else now_ms
        if not (
            _finite(compressor_kwh)
            and _finite(heater_kwh)
            and _finite(cycle.compressor_kwh)
            and _finite(cycle.heater_kwh)
            and _finite(cycle.temp_start)
            and _finite(cycle.temp_end)
        ):
            return self._reject(end_ms, REASON_MISSING)
        compressor = compressor_kwh - cycle.compressor_kwh
        heater = heater_kwh - cycle.heater_kwh
        if compressor < 0 or heater < 0:
            return self._reject(end_ms, REASON_MISSING)
        if heater > MAX_HEATER_KWH:
            return self._reject(end_ms, REASON_HEATER)
        if end_ms - cycle.start_ms < MIN_DURATION_MS:
            return self._reject(end_ms, REASON_SHORT)
        rise = cycle.temp_end - cycle.temp_start
        if rise < MIN_TEMP_RISE_K:
            return self._reject(end_ms, REASON_SMALL_RISE)
        electricity = compressor + heater
        if electricity < MIN_ELECTRICITY_KWH:
            return self._reject(end_ms, REASON_LOW_ENERGY)
        heat = self.tank_volume_l * WATER_HEAT_CAPACITY_KJ_PER_L_K * rise / 3600
        cop = heat / electricity
        if not COP_MIN <= cop <= COP_MAX:
            return self._reject(end_ms, REASON_COP_RANGE)
        accepted = HotWaterCycle(
            start_ms=cycle.start_ms,
            end_ms=end_ms,
            temp_start=cycle.temp_start,
            temp_end=cycle.temp_end,
            heat_kwh=round(heat, 6),
            electricity_kwh=round(electricity, 6),
            cop=cop,
        )
        self.cycles.append(accepted)
        self.heat_delivered_kwh = round(self.heat_delivered_kwh + accepted.heat_kwh, 6)
        self._trim(now_ms)
        self.last_outcome = CycleOutcome(end_ms, cycle=accepted)
        return self.last_outcome

    def _reject(self, end_ms: float, reason: str) -> CycleOutcome:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1
        self.last_outcome = CycleOutcome(end_ms, reason=reason)
        return self.last_outcome

    def _trim(self, now_ms: float) -> None:
        cutoff = now_ms - HISTORY_MS
        self.cycles = [c for c in self.cycles if c.end_ms >= cutoff][-MAX_CYCLES:]
