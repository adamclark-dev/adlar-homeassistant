"""Daily operating statistics for the weekly report (new in 0.10.0, no TypeScript original).

:class:`DailyStats` aggregates periodic samples (about once a minute) per **local calendar day**
(time zone injected; a DST day simply has 23 or 25 hours):

* electricity (kWh, deltas of an energy counter; a counter that goes backwards was reset, e.g.
  a device's daily counter at midnight, and its new value counts; a change of
  ``energy_source`` only re-bases), heat (electricity × COP while a COP is known; ``cop_kwh`` is the
  electricity those heat figures belong to, so COP = heat / cop_kwh), cost (electricity × the
  effective price) and electricity / cost per price level (``cheap`` / ``normal`` /
  ``expensive``, ``unknown`` without a price);
* time-weighted means of the outdoor temperature, the flow and return temperature while the
  compressor runs, and the positional integral of adaptive control;
* per room: mean temperature and minutes more than :data:`COLD_MARGIN_C` below / more than
  :data:`WARM_MARGIN_C` above its target (heated rooms with a temperature only); ``house`` is the
  same for the indoor temperature used by adaptive control;
* compressor starts and run durations: the heating hub's cycle tracker when present
  (:meth:`DailyStats.set_cycles`), else observed transitions (:meth:`DailyStats.compressor`);
* defrost minutes; hot water (Fjord): heater electricity (counter deltas) and the heat /
  electricity of accepted hot water cycles (COP).

An interval between two samples counts for its real length up to :data:`MAX_GAP_MS`; a longer
gap (Home Assistant stopped) counts no time but its energy still counts. Intervals that cross
local midnight are split proportionally. Days older than :data:`KEEP_DAYS` are dropped.
State is JSON-serialisable (``to_dict`` / ``from_dict``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
import math
from statistics import median
from typing import Any, Final

from ..util.jscompat import js_round_to

KEEP_DAYS: Final = 60
MAX_GAP_MS: Final = 5 * 60_000
MAX_ENERGY_STEP_KWH: Final = 50.0  # a larger jump is a replaced / reset counter
COLD_MARGIN_C: Final = 0.5
WARM_MARGIN_C: Final = 1.0
PRICE_LEVELS: Final = ("cheap", "normal", "expensive", "unknown")
HOUSE: Final = "house"


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


@dataclass(frozen=True, slots=True)
class RoomSample:
    """One room at a sample (``target`` None = not heated)."""

    room_id: str
    name: str
    temperature: float | None
    target: float | None


@dataclass(frozen=True, slots=True)
class StatsSample:
    """Everything one sample reads (counters are running totals)."""

    energy_kwh: float | None = None  # electricity counter (monotonic or daily-resetting)
    energy_source: str = ""  # a change of source re-bases instead of counting a delta
    cop: float | None = None  # current COP (None / 0 = unknown)
    price: float | None = None  # effective price per kWh (None = no price)
    price_level: str | None = None
    outdoor: float | None = None
    flow: float | None = None
    return_temp: float | None = None
    running: bool | None = None
    integral: float | None = None  # positional integral of adaptive control
    rooms: Sequence[RoomSample] = ()
    heater_kwh: float | None = None  # hot water heater electricity counter (Fjord)


@dataclass(slots=True)
class RoomDay:
    """Comfort of one room on one day."""

    name: str
    minutes: float = 0.0  # heated minutes with a temperature
    temp_sum: float = 0.0  # temperature × minutes
    cold_minutes: float = 0.0
    warm_minutes: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "name": self.name,
            "minutes": self.minutes,
            "temp_sum": self.temp_sum,
            "cold_minutes": self.cold_minutes,
            "warm_minutes": self.warm_minutes,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RoomDay:
        """Lenient restore."""
        return cls(
            name=str(data.get("name") or ""),
            minutes=_num(data.get("minutes")) or 0.0,
            temp_sum=_num(data.get("temp_sum")) or 0.0,
            cold_minutes=_num(data.get("cold_minutes")) or 0.0,
            warm_minutes=_num(data.get("warm_minutes")) or 0.0,
        )


_DAY_NUMBERS: Final = (
    "minutes",
    "electricity_kwh",
    "heat_kwh",
    "cop_kwh",
    "cost",
    "outdoor_sum",
    "outdoor_minutes",
    "running_minutes",
    "flow_sum",
    "return_sum",
    "integral_sum",
    "integral_minutes",
    "defrost_minutes",
    "heater_kwh",
    "hw_heat_kwh",
    "hw_electricity_kwh",
)


@dataclass(slots=True)
class Day:
    """Aggregates of one local day."""

    date: str
    minutes: float = 0.0
    electricity_kwh: float = 0.0
    heat_kwh: float = 0.0
    cop_kwh: float = 0.0
    cost: float = 0.0
    outdoor_sum: float = 0.0
    outdoor_minutes: float = 0.0
    running_minutes: float = 0.0
    flow_sum: float = 0.0
    return_sum: float = 0.0
    integral_sum: float = 0.0
    integral_minutes: float = 0.0
    defrost_minutes: float = 0.0
    heater_kwh: float = 0.0
    hw_heat_kwh: float = 0.0
    hw_electricity_kwh: float = 0.0
    hw_cycles: int = 0
    starts: int = 0
    runs: list[float] = field(default_factory=list)  # run durations (min)
    cycles_source: str = "observed"  # "observed" | "hub"
    price_kwh: dict[str, float] = field(default_factory=dict)
    price_cost: dict[str, float] = field(default_factory=dict)
    rooms: dict[str, RoomDay] = field(default_factory=dict)

    # ---------------------------------------------------------------- derived values
    @property
    def cop(self) -> float | None:
        """Energy-weighted COP of the day (None below 0.1 kWh)."""
        return self.heat_kwh / self.cop_kwh if self.cop_kwh >= 0.1 else None

    @property
    def mean_outdoor(self) -> float | None:
        """Time-weighted mean outdoor temperature."""
        return self.outdoor_sum / self.outdoor_minutes if self.outdoor_minutes else None

    @property
    def mean_flow(self) -> float | None:
        """Mean flow temperature while the compressor ran."""
        return self.flow_sum / self.running_minutes if self.running_minutes else None

    @property
    def mean_return(self) -> float | None:
        """Mean return temperature while the compressor ran."""
        return self.return_sum / self.running_minutes if self.running_minutes else None

    @property
    def mean_integral(self) -> float | None:
        """Time-weighted mean positional integral."""
        return self.integral_sum / self.integral_minutes if self.integral_minutes else None

    @property
    def median_run(self) -> float | None:
        """Median compressor run (min)."""
        return float(median(self.runs)) if self.runs else None

    def max_cold_minutes(self) -> float:
        """Longest time a heated room (house indoor without rooms) was too cold."""
        rooms = [r for key, r in self.rooms.items() if key != HOUSE]
        if not rooms and HOUSE in self.rooms:
            rooms = [self.rooms[HOUSE]]
        return max((r.cold_minutes for r in rooms), default=0.0)

    def summary(self) -> dict[str, Any]:
        """Display values of the day."""

        def r(value: float | None, digits: int = 2) -> float | None:
            return js_round_to(value, digits) if value is not None else None

        return {
            "date": self.date,
            "electricity_kwh": r(self.electricity_kwh, 3),
            "heat_kwh": r(self.heat_kwh, 3),
            "cop": r(self.cop),
            "cost": r(self.cost, 3),
            "outdoor": r(self.mean_outdoor, 1),
            "flow": r(self.mean_flow, 1),
            "return": r(self.mean_return, 1),
            "starts": self.starts,
            "median_run_min": r(self.median_run, 1),
            "defrost_min": r(self.defrost_minutes, 1),
            "cheap_kwh": r(self.price_kwh.get("cheap", 0.0), 3),
            "integral": r(self.mean_integral),
            "heater_kwh": r(self.heater_kwh, 3),
            "hw_heat_kwh": r(self.hw_heat_kwh, 3),
            "hw_cop": r(self.hw_heat_kwh / self.hw_electricity_kwh)
            if self.hw_electricity_kwh >= 0.05
            else None,
        }

    # ---------------------------------------------------------------- persistence
    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        data: dict[str, Any] = {name: getattr(self, name) for name in _DAY_NUMBERS}
        data.update(
            {
                "date": self.date,
                "hw_cycles": self.hw_cycles,
                "starts": self.starts,
                "runs": list(self.runs),
                "cycles_source": self.cycles_source,
                "price_kwh": dict(self.price_kwh),
                "price_cost": dict(self.price_cost),
                "rooms": {key: room.to_dict() for key, room in self.rooms.items()},
            }
        )
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Day | None:
        """Lenient restore (None without a valid date)."""
        raw_date = data.get("date")
        if not isinstance(raw_date, str):
            return None
        try:
            date.fromisoformat(raw_date)
        except ValueError:
            return None
        day = cls(raw_date)
        for name in _DAY_NUMBERS:
            setattr(day, name, _num(data.get(name)) or 0.0)
        day.hw_cycles = int(_num(data.get("hw_cycles")) or 0)
        day.starts = int(_num(data.get("starts")) or 0)
        day.runs = [v for v in (_num(x) for x in data.get("runs") or []) if v is not None]
        day.cycles_source = "hub" if data.get("cycles_source") == "hub" else "observed"
        for attr in ("price_kwh", "price_cost"):
            raw = data.get(attr)
            if isinstance(raw, Mapping):
                setattr(
                    day,
                    attr,
                    {
                        k: v
                        for k, value in raw.items()
                        if k in PRICE_LEVELS and (v := _num(value)) is not None
                    },
                )
        rooms = data.get("rooms")
        if isinstance(rooms, Mapping):
            day.rooms = {
                str(key): RoomDay.from_dict(value)
                for key, value in rooms.items()
                if isinstance(value, Mapping)
            }
        return day


def local_date(ms: float, tz: tzinfo) -> date:
    """Local calendar date of an epoch-ms instant."""
    return datetime.fromtimestamp(ms / 1000, tz=tz).date()


def day_start_ms(day: date, tz: tzinfo) -> float:
    """Epoch ms of local midnight starting ``day``."""
    return datetime(day.year, day.month, day.day, tzinfo=tz).timestamp() * 1000


def split_by_day(start_ms: float, end_ms: float, tz: tzinfo) -> list[tuple[date, float]]:
    """``[(local date, fraction of the interval)]`` of an interval crossing local midnights."""
    if end_ms <= start_ms:
        return [(local_date(end_ms, tz), 1.0)]
    total = end_ms - start_ms
    parts: list[tuple[date, float]] = []
    cursor = start_ms
    while cursor < end_ms:
        day = local_date(cursor, tz)
        boundary = min(end_ms, day_start_ms(day + timedelta(days=1), tz))
        parts.append((day, (boundary - cursor) / total))
        cursor = boundary
    return parts


class DailyStats:
    """Per-day aggregates (see the module docstring)."""

    def __init__(self) -> None:
        """Start empty."""
        self.days: dict[str, Day] = {}
        self.last_sample_ms: float | None = None
        self.last_energy_kwh: float | None = None
        self.last_heater_kwh: float | None = None
        self.last_energy_source: str = ""
        self.run_start_ms: float | None = None
        self.running: bool | None = None

    # ---------------------------------------------------------------- persistence
    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "days": [day.to_dict() for day in sorted(self.days.values(), key=lambda d: d.date)],
            "last_sample_ms": self.last_sample_ms,
            "last_energy_kwh": self.last_energy_kwh,
            "last_heater_kwh": self.last_heater_kwh,
            "last_energy_source": self.last_energy_source,
        }

    @classmethod
    def from_dict(cls, data: Any) -> DailyStats:
        """Lenient restore."""
        stats = cls()
        if not isinstance(data, Mapping):
            return stats
        for raw in data.get("days") or []:
            if isinstance(raw, Mapping) and (day := Day.from_dict(raw)) is not None:
                stats.days[day.date] = day
        stats.last_sample_ms = _num(data.get("last_sample_ms"))
        stats.last_energy_kwh = _num(data.get("last_energy_kwh"))
        stats.last_heater_kwh = _num(data.get("last_heater_kwh"))
        source = data.get("last_energy_source")
        stats.last_energy_source = source if isinstance(source, str) else ""
        return stats

    # ---------------------------------------------------------------- helpers
    def day(self, day: date | str) -> Day:
        """Return the aggregates of a local date (created on demand)."""
        key = day if isinstance(day, str) else day.isoformat()
        entry = self.days.get(key)
        if entry is None:
            entry = self.days[key] = Day(key)
        return entry

    def get(self, day: date | str) -> Day | None:
        """Return the aggregates of a local date, or None."""
        return self.days.get(day if isinstance(day, str) else day.isoformat())

    def _prune(self, now_ms: float, tz: tzinfo) -> None:
        cutoff = (local_date(now_ms, tz) - timedelta(days=KEEP_DAYS)).isoformat()
        for key in [key for key in self.days if key < cutoff]:
            del self.days[key]

    def _counter_delta(self, previous: float | None, current: float | None) -> float:
        if current is None or previous is None:
            return 0.0
        if current < previous:  # reset: what it counted since then is new energy
            return current if 0 < current <= MAX_ENERGY_STEP_KWH else 0.0
        delta = current - previous
        return delta if delta <= MAX_ENERGY_STEP_KWH else 0.0

    # ---------------------------------------------------------------- sampling
    def sample(self, now_ms: float, tz: tzinfo, s: StatsSample) -> None:
        """Add the interval since the previous sample (see the module docstring)."""
        previous_ms = self.last_sample_ms
        self.last_sample_ms = now_ms
        if s.energy_source != self.last_energy_source:
            self.last_energy_kwh = None  # another counter: re-base
            self.last_energy_source = s.energy_source
        energy = self._counter_delta(self.last_energy_kwh, s.energy_kwh)
        heater = self._counter_delta(self.last_heater_kwh, s.heater_kwh)
        if s.energy_kwh is not None:
            self.last_energy_kwh = s.energy_kwh
        if s.heater_kwh is not None:
            self.last_heater_kwh = s.heater_kwh
        if previous_ms is None or now_ms <= previous_ms:
            return
        gap = now_ms - previous_ms
        minutes = gap / 60_000 if gap <= MAX_GAP_MS else 0.0
        start = previous_ms if gap <= MAX_GAP_MS else now_ms
        cop = s.cop if s.cop is not None and s.cop > 0 else None
        level = s.price_level if s.price_level in PRICE_LEVELS else "unknown"
        if s.price is None:
            level = "unknown"
        for day_date, fraction in split_by_day(start, now_ms, tz):
            day = self.day(day_date)
            m = minutes * fraction
            kwh = energy * fraction
            day.minutes += m
            day.electricity_kwh += kwh
            day.heater_kwh += heater * fraction
            if cop is not None:
                day.heat_kwh += kwh * cop
                day.cop_kwh += kwh
            cost = kwh * s.price if s.price is not None else 0.0
            day.cost += cost
            day.price_kwh[level] = day.price_kwh.get(level, 0.0) + kwh
            day.price_cost[level] = day.price_cost.get(level, 0.0) + cost
            if s.outdoor is not None:
                day.outdoor_sum += s.outdoor * m
                day.outdoor_minutes += m
            if s.running and s.flow is not None and s.return_temp is not None:
                day.running_minutes += m
                day.flow_sum += s.flow * m
                day.return_sum += s.return_temp * m
            if s.integral is not None:
                day.integral_sum += s.integral * m
                day.integral_minutes += m
            for room in s.rooms:
                if room.target is None or room.temperature is None or m <= 0:
                    continue
                entry = day.rooms.get(room.room_id)
                if entry is None:
                    entry = day.rooms[room.room_id] = RoomDay(room.name)
                entry.name = room.name
                entry.minutes += m
                entry.temp_sum += room.temperature * m
                if room.temperature < room.target - COLD_MARGIN_C:
                    entry.cold_minutes += m
                elif room.temperature > room.target + WARM_MARGIN_C:
                    entry.warm_minutes += m
        self._prune(now_ms, tz)

    def compressor(self, now_ms: float, tz: tzinfo, running: bool | None) -> None:
        """Observed compressor state (fallback when no hub cycle tracker feeds the days)."""
        if running is None:
            return
        if self.running is None:
            self.running = running
            return
        if running == self.running:
            return
        self.running = running
        day = self.day(local_date(now_ms, tz))
        if running:
            self.run_start_ms = now_ms
            if day.cycles_source == "observed":
                day.starts += 1
            return
        if self.run_start_ms is not None and now_ms > self.run_start_ms:
            start_day = self.day(local_date(self.run_start_ms, tz))
            if start_day.cycles_source == "observed":
                start_day.runs.append(js_round_to((now_ms - self.run_start_ms) / 60_000, 2))
        self.run_start_ms = None

    def set_cycles(self, day: date, starts: int, runs: Sequence[tuple[float, float]]) -> None:
        """Compressor starts / runs of a day from the hub's cycle tracker (replaces observed)."""
        entry = self.day(day)
        entry.cycles_source = "hub"
        entry.starts = int(starts)
        entry.runs = [js_round_to((end - start) / 60_000, 2) for start, end in runs if end > start]

    def add_defrost(self, now_ms: float, tz: tzinfo, minutes: float) -> None:
        """Add a completed defrost of ``minutes``."""
        if minutes > 0:
            self.day(local_date(now_ms, tz)).defrost_minutes += minutes

    def add_hot_water_cycle(
        self, end_ms: float, tz: tzinfo, heat_kwh: float, electricity_kwh: float
    ) -> None:
        """Add an accepted hot water cycle (Fjord)."""
        if heat_kwh <= 0 or electricity_kwh <= 0:
            return
        day = self.day(local_date(end_ms, tz))
        day.hw_heat_kwh += heat_kwh
        day.hw_electricity_kwh += electricity_kwh
        day.hw_cycles += 1

    def days_between(self, first: date, last: date) -> list[Day]:
        """Return the recorded days from ``first`` to ``last`` (inclusive), oldest first."""
        lo, hi = first.isoformat(), last.isoformat()
        return sorted((d for k, d in self.days.items() if lo <= k <= hi), key=lambda d: d.date)
