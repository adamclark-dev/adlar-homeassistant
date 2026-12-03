"""Port of the pure parts of lib/tuya/services/energy-tracking-service.ts.

Integrates measured power (external meter or the heat pump's own reading, never an estimate)
into cumulative/daily kWh counters, accumulates cost through a price optimizer, raises the
``total_consumption_milestone`` / ``daily_consumption_threshold`` / ``power_threshold_exceeded``
events and performs the daily reset.

No timers here: the Home Assistant layer calls

- ``initialize(now_ms)`` once (after ``from_dict`` restored the stored state),
- ``tick(now_ms, internal)`` every ``ENERGY_TRACKING_INTERVAL_MS`` (10 s),
- ``receive_external_power(value, now_ms, internal)`` when the external meter reports,
- ``set_connection_state(connected, now_ms, internal)`` on Tuya (dis)connects,
- ``reset_daily(now_ms)`` at local midnight (``next_local_midnight`` in core/util/time_format).

Each call returns the events to fire as ``{"id", "tokens"[, "state"]}`` dicts. ``to_dict()``
returns the persistent state in the TS store-key format; ``capabilities`` mirrors the Homey
capability values (display values, rounded like the TS).

Deviations from the TypeScript: time is injected; the cost accumulator is any object with the
``CostAccumulator`` methods (e.g. core/adaptive/price_optimizer.EnergyPriceOptimizer; ``now_ms``
passed explicitly instead of ``Date.now()``); the
optimizer state is not persisted from here (the owner of the optimizer persists it); the
legacy capability→store migration of ``meter_power.electric_total`` is not ported.
``cost_from_power=False`` leaves the cost to the owner (e.g. per counted device energy interval,
reported with ``record_cost``); the daily reset still resets the cost accumulator.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, tzinfo
import logging
import math
from typing import Any, Final, Protocol, TypeGuard

from ..util.jscompat import js_round, js_truthy
from .measured_power import InternalPowerReading, MeasuredPower, select_measured_power
from .power_threshold import PowerThresholdMonitor

_LOGGER = logging.getLogger(__name__)

EXTERNAL_DATA_TTL_MS: Final = 60 * 60 * 1000
INTERNAL_POWER_TTL_MS: Final = 60_000
ENERGY_TRACKING_INTERVAL_MS: Final = 10_000
CONSECUTIVE_MS: Final = 60_000
MILESTONE_INCREMENT: Final = 100
DEFAULT_DAILY_THRESHOLD_KWH: Final = 50

STORE_KEYS: Final = (
    "cumulative_energy_kwh",
    "daily_consumption_kwh",
    "external_cumulative_energy_kwh",
    "external_daily_consumption_kwh",
    "last_energy_update",
    "last_external_energy_update",
    "energy_tracking_day",
    "daily_cost_cache",
    "hourly_cost_cache",
    "triggered_energy_milestones",
)

CAPABILITY_KEYS: Final = (
    "measure_power",
    "meter_power.electric_total",
    "meter_power.power_consumption",
    "adlar_external_power",
    "adlar_external_energy_total",
    "adlar_external_energy_daily",
    "adlar_energy_cost_daily",
    "adlar_energy_cost_hourly",
)

Event = dict[str, Any]


class CostAccumulator(Protocol):
    """The parts of the energy price optimizer used for cost accumulation."""

    def get_current_price(self, now_ms: float) -> Any:
        """Price entry for the hour of ``now_ms`` or None."""

    def accumulate_cost(self, delta_kwh: float, *, now_ms: float) -> float:
        """Add ``delta_kwh`` × effective price to the daily cost."""

    def get_accumulated_daily_cost(self) -> float:
        """Accumulated cost of today."""

    def accumulate_hourly_cost(self, current_energy_total: float, *, now_ms: float) -> float:
        """Cost of the current hour from the monotonic energy total."""

    def reset_daily_cost(self) -> None:
        """Reset the daily cost (midnight)."""


def _round_to(value: float, factor: float) -> float:
    return js_round(value * factor) / factor


def _is_number(value: Any) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class EnergyTracker:
    """Measured-power energy accounting for one heat pump."""

    def __init__(
        self,
        *,
        time_zone: tzinfo,
        cost_accumulator: CostAccumulator | None = None,
        daily_consumption_threshold_kwh: float | None = None,
        enable_power_measurements: bool = True,
        cost_from_power: bool = True,
    ) -> None:
        """Create a tracker; restore state with ``load_dict`` before ``initialize``."""
        self.time_zone = time_zone
        self.cost_accumulator = cost_accumulator
        self.cost_from_power = cost_from_power
        self.daily_consumption_threshold_kwh = daily_consumption_threshold_kwh
        self.enable_power_measurements = enable_power_measurements
        self.power_threshold_monitor = PowerThresholdMonitor()

        self._store: dict[str, Any] = {}
        self.capabilities: dict[str, Any] = dict.fromkeys(CAPABILITY_KEYS)

        self._enabled = False
        self._connected = False
        self._last_external_power_update = 0.0
        self._last_measurement: MeasuredPower | None = None
        self._cumulative = 0.0
        self._daily_threshold_triggered = False

    # ── persistence ───────────────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """Return persistent state (TS device-store keys)."""
        out = {k: v for k, v in self._store.items() if k in STORE_KEYS}
        if isinstance(out.get("triggered_energy_milestones"), list):
            out["triggered_energy_milestones"] = list(out["triggered_energy_milestones"])
        return out

    def load_dict(self, data: Mapping[str, Any] | None) -> None:
        """Restore persistent state (call before ``initialize``)."""
        self._store = {}
        for key in STORE_KEYS:
            if data is not None and key in data and data[key] is not None:
                value = data[key]
                self._store[key] = list(value) if isinstance(value, list) else value

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None, **kwargs: Any) -> EnergyTracker:
        """Create a tracker with restored state."""
        tracker = cls(**kwargs)
        tracker.load_dict(data)
        return tracker

    def store_value(self, key: str) -> Any:
        """Raw persistent value (None when never set)."""
        return self._store.get(key)

    # ── read-only accessors ───────────────────────────────────────────────────

    @property
    def current_measurement(self) -> MeasuredPower | None:
        """Last selected power measurement."""
        return self._last_measurement

    @property
    def cumulative_energy_kwh(self) -> float:
        """Monotonic total energy (kWh)."""
        return self._cumulative

    @property
    def daily_consumption_kwh(self) -> float:
        """Energy since local midnight (kWh)."""
        return float(self._store.get("daily_consumption_kwh") or 0)

    @property
    def external_cumulative_energy_kwh(self) -> float:
        """Total energy measured by the external meter (kWh)."""
        return float(self._store.get("external_cumulative_energy_kwh") or 0)

    @property
    def external_daily_consumption_kwh(self) -> float:
        """External-meter energy since local midnight (kWh)."""
        return float(self._store.get("external_daily_consumption_kwh") or 0)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _day(self, ms: float) -> str:
        return datetime.fromtimestamp(ms / 1000, tz=self.time_zone).strftime("%Y-%m-%d")

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def initialize(self, now_ms: float) -> list[Event]:
        """Start tracking (TS ``initialize``): new-day reset, restore display values."""
        if self._enabled:
            return []
        self._enabled = True
        self._last_measurement = None

        store = self._store
        old_timestamp = store.get("last_energy_update")
        previous_day = store.get("energy_tracking_day")
        if previous_day is None and _is_number(old_timestamp):
            previous_day = self._day(old_timestamp)
        if previous_day and previous_day != self._day(now_ms):
            self.reset_daily(now_ms)
        store["energy_tracking_day"] = self._day(now_ms)
        # a threshold already crossed today (before a restart) must not fire again
        threshold = self.daily_consumption_threshold_kwh
        if not js_truthy(threshold):
            threshold = DEFAULT_DAILY_THRESHOLD_KWH
        if threshold is not None and self.daily_consumption_kwh >= threshold:
            self._daily_threshold_triggered = True
        store["last_energy_update"] = now_ms
        store["last_external_energy_update"] = now_ms

        stored_energy = store.get("cumulative_energy_kwh")
        if _is_number(stored_energy):
            self._cumulative = float(stored_energy)
        elif _is_number(self.capabilities.get("meter_power.electric_total")):
            self._cumulative = float(self.capabilities["meter_power.electric_total"])

        caps = self.capabilities
        if not js_truthy(caps.get("meter_power.electric_total")) and self._cumulative > 0:
            caps["meter_power.electric_total"] = self._cumulative
        if not js_truthy(caps.get("adlar_external_energy_total")):
            stored = store.get("external_cumulative_energy_kwh") or 0
            if stored > 0:
                caps["adlar_external_energy_total"] = stored
        if not js_truthy(caps.get("adlar_external_energy_daily")):
            stored = store.get("external_daily_consumption_kwh") or 0
            if stored > 0:
                caps["adlar_external_energy_daily"] = stored
        stored_hourly = store.get("hourly_cost_cache") or 0
        if stored_hourly > 0:
            caps["adlar_energy_cost_hourly"] = stored_hourly
        stored_daily = store.get("daily_cost_cache") or 0
        if stored_daily > 0:
            caps["adlar_energy_cost_daily"] = stored_daily

        return self.tick(now_ms, None)

    def stop(self) -> None:
        """Stop tracking (TS ``destroy``)."""
        self._enabled = False
        self.power_threshold_monitor.reset()
        self._last_measurement = None

    # ── inputs ────────────────────────────────────────────────────────────────

    def set_connection_state(
        self, connected: bool, now_ms: float, internal: InternalPowerReading | None
    ) -> list[Event]:
        """Tuya connection changed; an internal reading is dropped on change."""
        if (
            self._connected != connected
            and self._last_measurement is not None
            and self._last_measurement.source == "internal"
        ):
            self._last_measurement = None
        self._connected = connected
        return self.tick(now_ms, internal)

    def receive_external_power(
        self,
        power_w: float,
        now_ms: float,
        internal: InternalPowerReading | None,
        *,
        is_defrosting: bool | None = None,
    ) -> list[Event]:
        """External meter reading (W). Raises ValueError for negative/non-finite values."""
        if not _is_number(power_w) or not math.isfinite(power_w) or power_w < 0:
            raise ValueError("External power must be a finite non-negative number of watts")
        self._last_external_power_update = now_ms
        self.capabilities["adlar_external_power"] = power_w
        if is_defrosting is not None:
            self.capabilities["defrost_active_power"] = power_w if is_defrosting else 0
        return self.tick(now_ms, internal)

    def tick(self, now_ms: float, internal: InternalPowerReading | None) -> list[Event]:
        """Select measured power and integrate energy (TS ``updateIntelligentPowerMeasurement``).

        ``internal`` is the heat pump's latest own power reading (value + receive time); it is
        ignored while the device is disconnected.
        """
        if not self._enabled:
            return []
        events: list[Event] = []
        caps = self.capabilities

        external = caps.get("adlar_external_power")
        expires = self._last_external_power_update + EXTERNAL_DATA_TTL_MS
        if external is not None and now_ms > expires:
            caps["adlar_external_power"] = None
            external = None

        internal_reading = internal if self._connected else None
        measurement = select_measured_power(
            external,
            self._last_external_power_update,
            EXTERNAL_DATA_TTL_MS,
            internal_reading,
            INTERNAL_POWER_TTL_MS,
            now_ms,
        )
        previous = self._last_measurement
        self._last_measurement = measurement

        if self.enable_power_measurements is not False:
            caps["measure_power"] = js_round(measurement.value) if measurement else None

        if measurement is not None:
            events.extend(self.power_threshold_monitor.check(measurement.value, now_ms))
            events.extend(self._update_cumulative_energy(previous, now_ms))
        else:
            # Break the integration interval: the next reading must not backfill this gap.
            self._store["last_energy_update"] = now_ms
            self._store["last_external_energy_update"] = now_ms
        return events

    # ── integration ───────────────────────────────────────────────────────────

    def _update_cumulative_energy(
        self, previous: MeasuredPower | None, now_ms: float
    ) -> list[Event]:
        events: list[Event] = []
        store = self._store
        caps = self.capabilities

        current_power = previous.value if previous is not None else 0.0
        last_update = previous.timestamp if previous is not None else now_ms
        interval_end = min(now_ms, previous.valid_until if previous is not None else now_ms)
        consecutive = now_ms - last_update <= CONSECUTIVE_MS
        hours = max(0.0, interval_end - last_update) / 3_600_000 if consecutive else 0.0

        if current_power > 0 and hours > 0:
            increment = (current_power / 1000) * hours
            self._cumulative += increment
            new_total = self._cumulative
            store["cumulative_energy_kwh"] = new_total

            caps["meter_power.electric_total"] = _round_to(new_total, 100)
            events.extend(self._check_energy_milestones(new_total))

            daily = (store.get("daily_consumption_kwh") or 0) + increment
            caps["meter_power.power_consumption"] = _round_to(daily, 100)
            store["daily_consumption_kwh"] = daily
            events.extend(self._check_daily_threshold(daily))

            acc = self.cost_accumulator
            if (
                acc is not None
                and self.cost_from_power
                and js_truthy(acc.get_current_price(now_ms))
            ):
                acc.accumulate_cost(increment, now_ms=now_ms)
                daily_cost = _round_to(acc.get_accumulated_daily_cost(), 10000)
                caps["adlar_energy_cost_daily"] = daily_cost
                store["daily_cost_cache"] = daily_cost
                hourly_cost = _round_to(
                    acc.accumulate_hourly_cost(self._cumulative, now_ms=now_ms), 10000
                )
                caps["adlar_energy_cost_hourly"] = hourly_cost
                store["hourly_cost_cache"] = hourly_cost

        if previous is not None and previous.source == "external" and hours > 0:
            self._update_external_energy((current_power / 1000) * hours)

        store["last_energy_update"] = now_ms
        store["last_external_energy_update"] = now_ms
        return events

    def record_cost(self, daily_cost: float, hourly_cost: float) -> None:
        """Publish costs computed by the owner (``cost_from_power=False``)."""
        daily = _round_to(daily_cost, 10000)
        hourly = _round_to(hourly_cost, 10000)
        self.capabilities["adlar_energy_cost_daily"] = daily
        self._store["daily_cost_cache"] = daily
        self.capabilities["adlar_energy_cost_hourly"] = hourly
        self._store["hourly_cost_cache"] = hourly

    def _update_external_energy(self, increment: float) -> None:
        if increment <= 0:
            return
        store = self._store
        stored = store.get("external_cumulative_energy_kwh")
        capability = self.capabilities.get("adlar_external_energy_total")
        base = stored if _is_number(stored) else (capability if capability is not None else 0)
        total = base + increment
        store["external_cumulative_energy_kwh"] = total
        self.capabilities["adlar_external_energy_total"] = _round_to(total, 1000)
        daily_base = store.get("external_daily_consumption_kwh")
        daily = (daily_base if daily_base is not None else 0) + increment
        store["external_daily_consumption_kwh"] = daily
        self.capabilities["adlar_external_energy_daily"] = _round_to(daily, 1_000_000)

    def _check_daily_threshold(self, daily: float) -> list[Event]:
        threshold = self.daily_consumption_threshold_kwh
        if not js_truthy(threshold):
            threshold = DEFAULT_DAILY_THRESHOLD_KWH
        assert threshold is not None
        if not self._daily_threshold_triggered and daily >= threshold:
            self._daily_threshold_triggered = True
            return [
                {
                    "id": "daily_consumption_threshold",
                    "tokens": {
                        "daily_consumption": _round_to(daily, 100),
                        "threshold_value": threshold,
                        "exceeded_by": _round_to(daily - threshold, 100),
                    },
                }
            ]
        return []

    def _check_energy_milestones(self, total: float) -> list[Event]:
        events: list[Event] = []
        triggered: list[float] = list(self._store.get("triggered_energy_milestones") or [])
        highest = math.floor(total / MILESTONE_INCREMENT) * MILESTONE_INCREMENT
        milestone = MILESTONE_INCREMENT
        while milestone <= highest:
            if milestone not in triggered:
                events.append(
                    {
                        "id": "total_consumption_milestone",
                        "tokens": {
                            "total_consumption": _round_to(total, 100),
                            "milestone_value": milestone,
                        },
                        "state": {},
                    }
                )
                triggered.append(milestone)
            milestone += MILESTONE_INCREMENT
        if triggered:
            self._store["triggered_energy_milestones"] = triggered
        return events

    # ── daily reset ───────────────────────────────────────────────────────────

    def reset_daily(self, now_ms: float) -> list[Event]:
        """Midnight reset of the daily counters and costs (TS ``performDailyReset``)."""
        store = self._store
        caps = self.capabilities
        store["energy_tracking_day"] = self._day(now_ms)
        caps["adlar_external_energy_daily"] = 0
        store["external_daily_consumption_kwh"] = 0
        caps["meter_power.power_consumption"] = 0
        store["daily_consumption_kwh"] = 0
        if self.cost_accumulator is not None:
            self.cost_accumulator.reset_daily_cost()
        caps["adlar_energy_cost_daily"] = 0
        store["daily_cost_cache"] = 0
        store["hourly_cost_cache"] = 0
        self._daily_threshold_triggered = False
        return []
