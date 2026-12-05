"""Energy ledger: heat and electricity per local hour (new in 0.11.0, no TypeScript original).

The instantaneous COP and the rolling daily / weekly / monthly COP only look at the compressor
while it runs. The ledger counts *everything* the heat pump uses and delivers, so that
COP = Σheat ÷ Σelectricity over a window includes standby, defrost and short cycles:

* :meth:`EnergyLedger.sample` integrates a held :class:`LedgerSample` (sample and hold: the
  previous sample counts for the time until the next one). An interval counts for its real
  length up to :data:`MAX_STEP_MS` (2 min); after a longer gap (Home Assistant stopped, device
  disconnected, ``sample(None)``) nothing is credited for the gap.
* electricity = power × time, always: running, idle (standby), defrost. Without a known power
  nothing is credited (no electricity, no heat) for the interval.
* heat only while the compressor runs (or defrosts): the caller passes the thermal power
  (``flow L/min ÷ 60 × 4.186 × (outlet − inlet)`` kW, :func:`heat_power_w`) — it is negative
  during a defrost (heat taken from the water) and is kept signed. A running interval without a
  known heat power, or with a power ≤ 0 W, is not credited at all (it would distort the ratio);
  its length is counted in ``unmeasured_ms``. Heat is deliberately not integrated while the
  compressor is off: with whole-degree inlet / outlet sensors a circulating pump would book
  ±1 K × flow of phantom heat.
* ``use`` classifies the interval: ``space_heating``, ``hot_water`` or ``cooling``. Cooling
  intervals (running or idle) are booked as ``elec_cool`` and excluded from every heating COP.
  Idle (standby) electricity outside cooling is ``elec_idle``.
* Discrete bookings for devices that report energy per interval or per heating cycle (Fjord):
  :meth:`EnergyLedger.add_electricity` / :meth:`EnergyLedger.add_heat`.

Hourly buckets are keyed by the epoch ms of the **local** hour start (time zone injected) and
kept :data:`KEEP_DAYS` days. Per bucket: ``heat_sh``, ``heat_dhw``, ``elec_sh``, ``elec_dhw``,
``elec_idle``, ``elec_cool``, ``defrost_heat`` (the defrost part of the heat, already included in
``heat_sh`` / ``heat_dhw``, normally negative) and ``heat_est`` (the part of the heat estimated
from COP × power instead of measured from the water side).

Windows (:meth:`EnergyLedger.totals`) are whole hours: the current hour and the ``hours − 1``
before it. COP figures are None below :data:`MIN_COP_ELECTRICITY_KWH` of electricity. The space
heating / hot water split assigns the idle electricity pro rata to the electricity of each use
(all of it to space heating when neither ran).

``heat_produced_kwh`` is a lifetime, never decreasing counter of the net heat (for a
``total_increasing`` sensor): negative defrost heat becomes a debt that is paid off by the next
positive heat before the counter moves again.

State is JSON-serialisable (``to_dict`` / ``from_dict``); the held sample is not persisted (a
restart is a gap anyway).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from datetime import date, datetime, timedelta, tzinfo
import math
from typing import Any, Final, Literal

from ..util.jscompat import js_round_to

type Use = Literal["space_heating", "hot_water", "cooling"]

USES: Final[tuple[str, ...]] = ("space_heating", "hot_water", "cooling")
HOUR_MS: Final = 3_600_000
DAY_MS: Final = 24 * HOUR_MS
MAX_STEP_MS: Final = 2 * 60_000
KEEP_DAYS: Final = 35
MIN_COP_ELECTRICITY_KWH: Final = 0.1
WATER_HEAT_CAPACITY: Final = 4.186  # kJ / (kg K); 1 L of water is taken as 1 kg
WINDOW_HOURS: Final[dict[str, int]] = {"24h": 24, "7d": 7 * 24, "30d": 30 * 24}


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def heat_power_w(flow_lpm: float, inlet_c: float, outlet_c: float) -> float:
    """Thermal power (W) of a water flow: L/min ÷ 60 × 4.186 kJ/(kg K) × (outlet − inlet)."""
    return flow_lpm / 60 * WATER_HEAT_CAPACITY * (outlet_c - inlet_c) * 1000


def local_hour_start(ms: float, tz: tzinfo) -> int:
    """Epoch ms of the start of the local hour containing ``ms``."""
    local = datetime.fromtimestamp(ms / 1000, tz=tz)
    return int(local.replace(minute=0, second=0, microsecond=0).timestamp() * 1000)


def _cop(heat: float, electricity: float) -> float | None:
    return heat / electricity if electricity >= MIN_COP_ELECTRICITY_KWH else None


def _r(value: float | None, digits: int) -> float | None:
    return js_round_to(value, digits) if value is not None else None


@dataclass(frozen=True, slots=True)
class LedgerSample:
    """What the heat pump does now (held until the next sample)."""

    power_w: float | None  # electrical power; None = unknown (nothing is credited)
    use: Use = "space_heating"
    running: bool = False  # compressor running or defrosting
    defrost: bool = False
    heat_w: float | None = None  # thermal power while running (signed); None = unknown
    heat_estimated: bool = False  # heat_w is COP × power, not measured on the water side
    discrete_heat: bool = False  # heat is booked separately (add_heat): credit electricity only


@dataclass(slots=True)
class HourBucket:
    """Energy (kWh) of one local hour."""

    heat_sh: float = 0.0
    heat_dhw: float = 0.0
    elec_sh: float = 0.0
    elec_dhw: float = 0.0
    elec_idle: float = 0.0
    elec_cool: float = 0.0
    defrost_heat: float = 0.0
    heat_est: float = 0.0

    def to_dict(self, hour_ms: int) -> dict[str, Any]:
        """JSON form (zero fields left out)."""
        data: dict[str, Any] = {"t": hour_ms}
        for f in _BUCKET_FIELDS:
            if value := getattr(self, f):
                data[f] = value
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HourBucket:
        """Lenient restore."""
        bucket = cls()
        for f in _BUCKET_FIELDS:
            setattr(bucket, f, _num(data.get(f)) or 0.0)
        return bucket

    @property
    def empty(self) -> bool:
        """Nothing booked."""
        return not any(getattr(self, f) for f in _BUCKET_FIELDS)


_BUCKET_FIELDS: Final = tuple(f.name for f in fields(HourBucket))


@dataclass(slots=True)
class LedgerTotals:
    """Sums of buckets (kWh) and derived COP figures."""

    heat_sh: float = 0.0
    heat_dhw: float = 0.0
    elec_sh: float = 0.0
    elec_dhw: float = 0.0
    elec_idle: float = 0.0
    elec_cool: float = 0.0
    defrost_heat: float = 0.0
    heat_est: float = 0.0
    hours: int = 0  # hours with anything booked

    @classmethod
    def of(cls, buckets: Iterable[HourBucket]) -> LedgerTotals:
        """Sum buckets."""
        totals = cls()
        for bucket in buckets:
            if bucket.empty:
                continue
            totals.hours += 1
            for f in _BUCKET_FIELDS:
                setattr(totals, f, getattr(totals, f) + getattr(bucket, f))
        return totals

    def __add__(self, other: LedgerTotals) -> LedgerTotals:
        """Combine the totals of two devices (system COP)."""
        result = LedgerTotals(hours=max(self.hours, other.hours))
        for f in _BUCKET_FIELDS:
            setattr(result, f, getattr(self, f) + getattr(other, f))
        return result

    @property
    def heat(self) -> float:
        """Heat delivered for heating (space heating + hot water, defrost included)."""
        return self.heat_sh + self.heat_dhw

    @property
    def electricity(self) -> float:
        """Electricity of heating: space heating + hot water + standby (cooling excluded)."""
        return self.elec_sh + self.elec_dhw + self.elec_idle

    @property
    def cop(self) -> float | None:
        """Σheat ÷ Σelectricity (None below 0.1 kWh)."""
        return _cop(self.heat, self.electricity)

    @property
    def space_heating_electricity(self) -> float:
        """Space heating electricity plus its pro-rata share of standby."""
        running = self.elec_sh + self.elec_dhw
        share = self.elec_idle if running <= 0 else self.elec_idle * self.elec_sh / running
        return self.elec_sh + share

    @property
    def hot_water_electricity(self) -> float:
        """Hot water electricity plus its pro-rata share of standby."""
        running = self.elec_sh + self.elec_dhw
        share = 0.0 if running <= 0 else self.elec_idle * self.elec_dhw / running
        return self.elec_dhw + share

    @property
    def space_heating_cop(self) -> float | None:
        """COP of space heating (standby shared pro rata)."""
        return _cop(self.heat_sh, self.space_heating_electricity)

    @property
    def hot_water_cop(self) -> float | None:
        """COP of hot water (standby shared pro rata)."""
        return _cop(self.heat_dhw, self.hot_water_electricity)

    def attributes(self) -> dict[str, Any]:
        """Sensor attributes (kWh rounded to 3 decimals)."""
        return {
            "heat_kwh": _r(self.heat, 3),
            "electricity_kwh": _r(self.electricity, 3),
            "defrost_heat_kwh": _r(self.defrost_heat, 3),
            "standby_kwh": _r(self.elec_idle, 3),
            "estimated_heat_kwh": _r(self.heat_est, 3),
            "hours": self.hours,
        }

    def summary(self) -> dict[str, Any]:
        """Display values (websocket / report)."""
        return {
            **self.attributes(),
            "cop": _r(self.cop, 2),
            "space_heating_cop": _r(self.space_heating_cop, 2),
            "hot_water_cop": _r(self.hot_water_cop, 2),
            "space_heating_heat_kwh": _r(self.heat_sh, 3),
            "hot_water_heat_kwh": _r(self.heat_dhw, 3),
            "cooling_kwh": _r(self.elec_cool, 3),
        }


class EnergyLedger:
    """Hourly heat / electricity buckets of one device (see the module docstring)."""

    def __init__(self) -> None:
        """Start empty."""
        self.buckets: dict[int, HourBucket] = {}
        self.heat_produced_kwh = 0.0
        self.heat_debt_kwh = 0.0
        self.unmeasured_ms = 0.0
        self.last_ms: float | None = None
        self._held: LedgerSample | None = None

    # ---------------------------------------------------------------- persistence
    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "buckets": [self.buckets[t].to_dict(t) for t in sorted(self.buckets)],
            "heat_produced_kwh": self.heat_produced_kwh,
            "heat_debt_kwh": self.heat_debt_kwh,
            "unmeasured_ms": self.unmeasured_ms,
        }

    @classmethod
    def from_dict(cls, data: Any) -> EnergyLedger:
        """Lenient restore (an empty ledger when invalid)."""
        ledger = cls()
        if not isinstance(data, Mapping):
            return ledger
        for raw in data.get("buckets") or []:
            if not isinstance(raw, Mapping) or (t := _num(raw.get("t"))) is None:
                continue
            bucket = HourBucket.from_dict(raw)
            if not bucket.empty:
                ledger.buckets[int(t)] = bucket
        ledger.heat_produced_kwh = max(0.0, _num(data.get("heat_produced_kwh")) or 0.0)
        ledger.heat_debt_kwh = max(0.0, _num(data.get("heat_debt_kwh")) or 0.0)
        ledger.unmeasured_ms = max(0.0, _num(data.get("unmeasured_ms")) or 0.0)
        return ledger

    # ---------------------------------------------------------------- booking
    def _bucket(self, at_ms: float, tz: tzinfo) -> HourBucket:
        key = local_hour_start(at_ms, tz)
        bucket = self.buckets.get(key)
        if bucket is None:
            bucket = self.buckets[key] = HourBucket()
            self.prune(at_ms)
        return bucket

    def _count_heat(self, kwh: float) -> None:
        if kwh < 0:
            self.heat_debt_kwh -= kwh
            return
        paid = min(self.heat_debt_kwh, kwh)
        self.heat_debt_kwh -= paid
        self.heat_produced_kwh += kwh - paid

    def add_electricity(
        self, at_ms: float, tz: tzinfo, kwh: float, use: Use, *, running: bool = True
    ) -> None:
        """Book electricity of a use at ``at_ms`` (``running`` False: standby)."""
        if not math.isfinite(kwh) or kwh <= 0:
            return
        bucket = self._bucket(at_ms, tz)
        if use == "cooling":
            bucket.elec_cool += kwh
        elif not running:
            bucket.elec_idle += kwh
        elif use == "hot_water":
            bucket.elec_dhw += kwh
        else:
            bucket.elec_sh += kwh

    def add_heat(
        self,
        at_ms: float,
        tz: tzinfo,
        kwh: float,
        use: Use,
        *,
        defrost: bool = False,
        estimated: bool = False,
    ) -> None:
        """Book heat (signed) of a use at ``at_ms``; cooling heat is not booked."""
        if not math.isfinite(kwh) or kwh == 0 or use == "cooling":
            return
        bucket = self._bucket(at_ms, tz)
        if use == "hot_water":
            bucket.heat_dhw += kwh
        else:
            bucket.heat_sh += kwh
        if defrost:
            bucket.defrost_heat += kwh
        if estimated:
            bucket.heat_est += kwh
        self._count_heat(kwh)

    def _credit(self, start_ms: float, end_ms: float, tz: tzinfo, s: LedgerSample) -> None:
        """Book a held sample over [start, end] (split at a local hour boundary)."""
        duration = end_ms - start_ms
        power = s.power_w
        if power is None or not math.isfinite(power) or power < 0:
            if s.running:
                self.unmeasured_ms += duration
            return
        credit_heat = s.running and s.use != "cooling" and not s.discrete_heat
        if s.running and s.use != "cooling" and (power <= 0 or (credit_heat and s.heat_w is None)):
            self.unmeasured_ms += duration  # unknown power or heat while running: skip both
            return
        cursor = start_ms
        while cursor < end_ms:
            boundary = min(end_ms, local_hour_start(cursor, tz) + HOUR_MS)
            if boundary <= cursor:  # defensive: never loop forever
                boundary = end_ms
            hours = (boundary - cursor) / HOUR_MS
            self.add_electricity(cursor, tz, power * hours / 1000, s.use, running=s.running)
            if credit_heat and s.heat_w is not None:
                self.add_heat(
                    cursor,
                    tz,
                    s.heat_w * hours / 1000,
                    s.use,
                    defrost=s.defrost,
                    estimated=s.heat_estimated,
                )
            cursor = boundary

    def sample(self, now_ms: float, tz: tzinfo, sample: LedgerSample | None) -> None:
        """Credit the held sample since the previous call, then hold ``sample``.

        ``None`` means nothing is known now (e.g. disconnected): the next interval is not
        credited. Intervals longer than :data:`MAX_STEP_MS` are not credited either.
        """
        previous_ms, held = self.last_ms, self._held
        if previous_ms is not None and now_ms <= previous_ms:
            if now_ms == previous_ms:
                self._held = sample  # same instant: the newer state wins
            return  # clock went backwards: keep the held sample
        self.last_ms = now_ms
        self._held = sample
        if previous_ms is None or held is None or now_ms - previous_ms > MAX_STEP_MS:
            return
        self._credit(previous_ms, now_ms, tz, held)

    def prune(self, now_ms: float) -> None:
        """Drop buckets older than :data:`KEEP_DAYS`."""
        cutoff = now_ms - KEEP_DAYS * DAY_MS
        for key in [key for key in self.buckets if key < cutoff]:
            del self.buckets[key]

    # ---------------------------------------------------------------- queries
    def totals_between(self, start_ms: float, end_ms: float) -> LedgerTotals:
        """Totals of the buckets starting in [start, end)."""
        return LedgerTotals.of(b for t, b in self.buckets.items() if start_ms <= t < end_ms)

    def totals(self, now_ms: float, tz: tzinfo, hours: int) -> LedgerTotals:
        """Totals of the current local hour and the ``hours − 1`` hours before it."""
        current = local_hour_start(now_ms, tz)
        return self.totals_between(current - (hours - 1) * HOUR_MS, current + HOUR_MS)

    def daily(self, now_ms: float, tz: tzinfo, days: int) -> list[dict[str, Any]]:
        """Per local day (oldest first, today included): heat, electricity and COP figures."""
        today = datetime.fromtimestamp(now_ms / 1000, tz=tz).date()
        by_day: dict[date, list[HourBucket]] = {}
        for t, bucket in self.buckets.items():
            by_day.setdefault(datetime.fromtimestamp(t / 1000, tz=tz).date(), []).append(bucket)
        result = []
        for offset in range(days - 1, -1, -1):
            day = today - timedelta(days=offset)
            totals = LedgerTotals.of(by_day.get(day, ()))
            result.append({"date": day.isoformat(), **totals.summary()})
        return result

    def summary(self, now_ms: float, tz: tzinfo) -> dict[str, Any]:
        """Diagnostics: windows, lifetime counters and stored hours."""
        return {
            "hours_stored": len(self.buckets),
            "heat_produced_kwh": _r(self.heat_produced_kwh, 3),
            "heat_debt_kwh": _r(self.heat_debt_kwh, 3),
            "unmeasured_hours": _r(self.unmeasured_ms / HOUR_MS, 2),
            "windows": {
                name: self.totals(now_ms, tz, hours).summary()
                for name, hours in WINDOW_HOURS.items()
            },
        }


def combined_totals(
    ledgers: Iterable[EnergyLedger], now_ms: float, tz: tzinfo, hours: int
) -> LedgerTotals:
    """Totals of several ledgers over the same window (system COP)."""
    result = LedgerTotals()
    for ledger in ledgers:
        result = result + ledger.totals(now_ms, tz, hours)
    return result
