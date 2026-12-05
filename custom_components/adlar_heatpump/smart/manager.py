"""Smart-features manager: runs the pure ``core/`` logic for one heat pump.

Port of the orchestration in drivers/intelligent-heat-pump/device.ts and
lib/tuya/services/{service-coordinator,adaptive-control-service,building-model-service,
building-insights-service,energy-tracking-service,external-temperature-service,
flow-card-manager-service (performance report schedule)}.ts.

The manager owns the core objects, two ``Store``s (``adlar_heatpump.<entry_id>.smart`` for the
state, ``adlar_heatpump.<entry_id>.history`` for the large rolling COP + SCOP history, saved
less often; SCOP gets one energy-weighted COP per clock hour, :mod:`..core.cop.hourly_cop`), the
timers (same periods as the TS services) and the source-entity binding. It publishes the values
of the smart entities in :attr:`SmartManager.values` (keyed by HA entity key) and fires every
core event on the bus as ``adlar_heatpump_event`` with ``type`` = the Homey trigger id.

Feature gating (``groups``):

* Fjord profiles (features ``{"dhw", "energy"}``): energy tracking and energy cost only (the
  interval-energy totals stay in the coordinator). The measured power is an external power
  source or, without one, the device's 15-minute average power (DPS 159 + 160); the cost is
  accumulated per counted device interval (delta kWh × the price of that interval) instead
  of from the integrated power, so it is never counted twice.
* Aurora (``"adaptive"`` in features): everything; each sub-feature is gated by its option.
* All profiles with a price entity: the cheap-hours binary sensor
  (:mod:`..core.adaptive.cheap_hours`).
* DHW profiles with a tank temperature, compressor state and compressor / heater interval
  energy (Fjord): the hot water COP estimate per heating cycle
  (:mod:`..core.energy.hot_water_cop`), stored in the state Store.

Heating hub input (Aurora, :mod:`..hub`): while the hub controls the flow temperature it
calls :meth:`SmartManager.set_hub_input`. The hub's weighted room temperature and target then
replace the indoor temperature source and the desired indoor temperature for adaptive control
(and for the building model / insights that read them), and its valve-led flow adjustment is
an additive input of the adaptive cycle (``CycleInputs.hub_offset``). The hub never writes the
setpoint itself: the adaptive cycle stays the only setpoint writer (``apply_setpoint`` on).
``set_hub_input(None)`` restores the configured indoor source and the desired-indoor number.
``HubInput.price_shift_c`` (0.12.0) is the part of the hub target that is the rooms' price
adjustment (load shifting into cheap hours); the positional modes treat it as a room-target shift
with feed-forward and a held integral (``CycleInputs.price_shift_c``).

Price slots (0.12.0): besides :attr:`hour_prices` (hourly averages, cheap-hours sensor, stats)
the manager keeps :attr:`price_slots` at the price source's native resolution (30-minute
Octopus rates, 15-minute Nord Pool, hourly sources; one hour for a plain current-price entity),
trimmed like the hour prices to today's local midnight. Not persisted: they are rebuilt from the
price entity on start and every hour.

Self-tuning heating curve (0.10.0, :mod:`..core.adaptive.curve_autotune`): every adaptive cycle
gets ``autotune_eligible`` (space heating on, not switched off by the hub, no defrost, no hub
price adjustment of a room) and the longest time a heated room was too cold on the previous
local day (comfort guard). A tuned curve comes back as ``CycleResult.settings_updates`` and is
written to the entry options like the fixed-curve prefill (no reload). The state Store is
version 1.2 (``curve_autotune`` in the adaptive state).

Daily statistics (0.10.0, :mod:`..core.report.daily_stats`, every profile): sampled once a
minute into the Store ``adlar_heatpump.<entry_id>.stats`` (60 days, saved every 10 minutes and
on stop): energy, heat, cost per price level (the hub's price levels of :attr:`hour_prices`),
temperatures, defrost minutes, compressor starts (the heating hub's cycle tracker when present,
else the compressor DP), room comfort (the hub's rooms) and hot water cycles (Fjord). The
weekly report (:mod:`..hub.report`) reads them; ``report_last_sent_ms`` is kept there too.

Energy ledger (0.11.0, :mod:`..core.energy.ledger`, every profile): every 30 s the held state
is integrated into hourly heat / electricity buckets (35 days, in the history Store, which is
version 3 since). Aurora: electricity = the external power meter when it reported within the
hour, else the power module (DPS 104, while connected and a power module is set), always
(standby and defrost included); heat = flow (external flow meter, else DPS 39) × 4.186 ×
(outlet − inlet) while the compressor runs or defrosts, else COP × power as an estimate when no
flow is known. The use comes from the operating mode (DPS 2): hot-water-only = hot water,
cooling modes = cooling (excluded from the COP), everything else = space heating (a combined
heating + hot water mode has no signal for which side is active, so it counts as space heating).
Fjord: electricity = the counted interval energy (DPS 159 + 160, booked in the middle of its
15-minute interval) or, with an external power meter, the integrated meter (standby included);
heat = the accepted hot water cycles (the same heat as ``hot_water_heat_delivered``). Published
as the ``cop_24h`` / ``cop_7d`` / ``cop_30d`` sensors (and a space heating / hot water split, heat
produced, system COP on the first Aurora entry: every adlar ledger with a heat measurement plus
the ``system_extra_power_entities``). The tick republishes these sensors at most every 5 minutes
(their attributes change on every running tick; 30 s would mean a state write per sensor per
tick); other publications (hot water cycles, start) are immediate.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import json
import logging
import math
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..const import CONF_MODEL, DOMAIN, ISSUE_HEATING_CURVE
from ..core.adaptive.adaptive_cycle import (
    AdaptiveController,
    BuildingInputs,
    CycleInputs,
    CycleResult,
    resolve_outdoor_temperature,
)
from ..core.adaptive.cheap_hours import select_cheap_hours
from ..core.adaptive.price_optimizer import EnergyPriceOptimizer
from ..core.building.indoor_staleness import classify_indoor_staleness, same_indoor_reading
from ..core.building.insights import BuildingInsights, InsightContext
from ..core.building.preheat import estimate_pre_heat_duration
from ..core.building.sampler import (
    BuildingModelSampler,
    SampleInputs,
    SolarInputs,
    calculate_thermal_adjustment,
    get_solar_radiation_with_priority,
    outdoor_temperature_with_fallback,
)
from ..core.cop.cop_calculator import COPCalculationConfig, COPDataSources, COPResult, calculate_cop
from ..core.cop.diagnostics import COPDiagnostic, describe_cop
from ..core.cop.hourly_cop import HourlyCopAccumulator, migrate_history
from ..core.cop.rolling_cop import COPDataPoint, RollingCOPCalculator
from ..core.cop.scop import SCOPCalculator
from ..core.energy.defrost_counter import Defrost24hCounter
from ..core.energy.energy_tracker import EnergyTracker
from ..core.energy.hot_water_cop import CycleOutcome, HotWaterCopTracker
from ..core.energy.ledger import (
    WINDOW_HOURS,
    EnergyLedger,
    LedgerSample,
    LedgerTotals,
    Use,
    heat_power_w,
)
from ..core.energy.measured_power import InternalPowerReading
from ..core.forecast.weather_advice import WeatherAdvisor, WeatherForecast, is_location_user_set
from ..core.hub.price import classify_hours, level_at
from ..core.report.daily_stats import (
    HOUSE,
    DailyStats,
    RoomSample,
    StatsSample,
    day_start_ms,
    local_date,
)
from ..core.report.performance_report import generate_report
from ..core.util.jscompat import js_round, js_round_to
from ..core.util.time_format import format_hour_minute, next_local_time
from ..entity import mode_state
from ..profiles import PROFILES, Profile
from ..profiles.base import parse_bool
from .const import (
    ADAPTIVE_FIRST_DELAY,
    ADAPTIVE_INTERVAL,
    ADAPTIVE_RECONNECT_DELAY,
    BUILDING_INTERVAL,
    COP_CHANGE_THRESHOLD,
    COP_INTERVAL,
    COP_METHOD_STATES,
    DAILY_REPORT_HOUR,
    DEFROST_REFRESH_INTERVAL,
    ENERGY_TICK,
    EXTERNAL_TTL_MS,
    FORECAST_INTERVAL,
    GROUP_ADAPTIVE,
    GROUP_BUILDING,
    GROUP_COP,
    GROUP_COST,
    GROUP_DEFROST,
    GROUP_ENERGY,
    GROUP_FORECAST,
    GROUP_HEAT_PRODUCED,
    GROUP_HOT_WATER_COP,
    GROUP_INDOOR,
    GROUP_INSIGHTS,
    GROUP_LEDGER,
    GROUP_LEDGER_SPLIT,
    GROUP_PRICE,
    GROUP_REPORT,
    GROUP_SYSTEM_COP,
    HISTORY_SAVE_DELAY,
    HISTORY_STORE_VERSION,
    IDLE_COP_AFTER_MS,
    IDLE_COP_INTERVAL,
    INDOOR_MAX,
    INDOOR_MIN,
    INSIGHTS_INTERVAL,
    LEDGER_INTERVAL,
    LEDGER_PUBLISH_INTERVAL_MS,
    OPTIONS_BY_KEY,
    PERFORMANCE_FIRST_DELAY,
    PERFORMANCE_INTERVAL,
    ROLLING_COP_SAMPLE_MS,
    ROLLING_COP_UPDATE_MS,
    SAVE_DELAY,
    SCOP_INTERVAL,
    SOURCE_FLOW,
    SOURCE_INDOOR,
    SOURCE_OUTDOOR,
    SOURCE_POWER,
    SOURCE_PRICE,
    SOURCE_SOLAR_POWER,
    SOURCE_SOLAR_RADIATION,
    SOURCE_WIND,
    STATS_INTERVAL,
    STATS_SAVE_DELAY,
    STATS_STORE_VERSION,
    STORE_MINOR_VERSION,
    STORE_VERSION,
    SYSTEM_EXTRA_POWER,
    VALUE_KINDS,
    core_text,
    flatten_options,
    history_store_key,
    parse_power_thresholds,
    smart_store_key,
    source_option,
    stats_store_key,
)
from .price_source import (
    PriceSlot,
    hourly_prices_from_state,
    merge_price_slots,
    octopus_base,
    price_slots_from_state,
    prices_from_state,
    rejected_price_entity,
)
from .sources import SourceBinder, SourceValue, octopus_rate_states, read_state
from .weather import async_fetch_forecast

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from ..coordinator import AdlarCoordinator, DpsUpdate

_LOGGER = logging.getLogger(__name__)

DESIRED_INDOOR_DEFAULT = 21.0


@dataclass(slots=True, frozen=True)
class HubInput:
    """What the heating hub feeds into adaptive control (see the module docstring)."""

    indoor_temperature: float
    desired_indoor: float
    flow_offset: float
    price_shift_c: float = 0.0  # rooms' price adjustment included in desired_indoor (0.12.0)


# Homey capability id -> HA entity key for capability writes returned by the adaptive cycle
CAPABILITY_TO_KEY: dict[str, str] = {
    "adlar_simulated_target": "adaptive_simulated_target",
    "adlar_forecast_advice": "forecast_advice",
    "adlar_optimal_delay": "optimal_delay",
    "adlar_forecast_cop_correction": "forecast_cop_correction",
    "adlar_energy_price_current": "energy_price_current",
    "adlar_energy_price_next": "energy_price_next",
    "adlar_energy_price_category": "energy_price_category",
    "adlar_price_forecast_4h": "price_forecast_4h",
    "adlar_price_forecast_24h": "price_forecast_24h",
    "adlar_price_savings_potential": "price_savings_potential",
}

# hot water COP estimate: DPS keys of the compressor state and the interval-energy accumulators
HW_COMPRESSOR_STATE_KEY = "compressor_state"
HW_COMPRESSOR_ENERGY = "compressor_energy"
HW_HEATER_ENERGY = "heater_energy"
# compressor states that belong to a heating cycle (a defrost interrupts, it does not end it)
HW_COMPRESSOR_HEATING = frozenset({"active", "df"})

# space components of the mode that count as heating (self-tuning curve eligibility)
HEATING_SPACES = frozenset({"heat", "floor_heat"})
# the hub's cycle tracker keeps 48 h: yesterday's runs are complete for the first hours of today
CYCLES_YESTERDAY_MS = 36 * 3_600_000

# COP method -> SCOP method (device.ts addCOPMeasurementToSCOP)
_SCOP_METHOD = {"power_estimation": "power_module", "insufficient_data": "temperature_difference"}


def _now_ms() -> float:
    return dt_util.utcnow().timestamp() * 1000


def system_entry_id(hass: HomeAssistant) -> str | None:
    """Entry that shows the system COP: the enabled Aurora entry with the lowest entry id.

    Stable regardless of the load order (configured entries, not only loaded ones).
    """
    ids = [
        entry.entry_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.disabled_by is None
        and (profile := PROFILES.get(entry.data.get(CONF_MODEL, ""))) is not None
        and "adaptive" in profile.features
    ]
    return min(ids) if ids else None


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


class HistoryStore(Store[dict[str, Any]]):
    """COP history Store with the v1 -> v2 (0.9.1) migration (SCOP history dropped)."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
    ) -> dict[str, Any]:
        return migrate_history(old_major_version, old_data)


def migrate_smart_state(
    old_major_version: int, old_minor_version: int, data: dict[str, Any]
) -> dict[str, Any]:
    """Migrate the smart state Store to version 1.2.

    1.1 -> 1.2 (0.10.0): the adaptive state gets an empty self-tuning curve state.
    """
    result = dict(data) if isinstance(data, Mapping) else {}
    if old_major_version == 1 and old_minor_version < 2:
        adaptive = result.get("adaptive")
        if isinstance(adaptive, Mapping):
            result["adaptive"] = {"curve_autotune": {}, **adaptive}
    return result


class SmartStore(Store[dict[str, Any]]):
    """Smart state Store with the 1.1 -> 1.2 (0.10.0) migration."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
    ) -> dict[str, Any]:
        return migrate_smart_state(old_major_version, old_minor_version, old_data)


class CompressorRuntime:
    """Compressor running minutes in the last 30 minutes (device.ts getCompressorRuntime)."""

    def __init__(self) -> None:
        """Create an empty history."""
        self.history: list[tuple[float, bool]] = []

    def minutes(self, running: bool, now_ms: float) -> float:
        """Record the current state and return the clamped runtime of the last 30 min."""
        if not self.history or self.history[-1][1] != running:
            self.history.append((now_ms, running))
            cutoff = now_ms - 48 * 3_600_000
            self.history = [entry for entry in self.history if entry[0] >= cutoff]
        period_start = now_ms - 30 * 60 * 1000
        runtime = 0.0
        for index in range(len(self.history) - 1, -1, -1):
            timestamp, state = self.history[index]
            if timestamp < period_start:
                break
            end = self.history[index + 1][0] if index + 1 < len(self.history) else now_ms
            duration = (end - max(timestamp, period_start)) / 60000
            if state and duration > 0:
                runtime += duration
        return js_round(max(0.0, min(30.0, runtime)))


class SmartManager:
    """Owns and schedules the smart features of one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: AdlarConfigEntry,
        coordinator: AdlarCoordinator,
        profile: Profile,
    ) -> None:
        """Create the core objects (state is restored in :meth:`async_start`)."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.profile = profile
        self.settings: dict[str, Any] = flatten_options(
            entry.options, hass.config.latitude, hass.config.longitude
        )
        self.tz = ZoneInfo(hass.config.time_zone)
        self.full = "adaptive" in profile.features
        self.groups: set[str] = self._resolve_groups()
        self.values: dict[str, Any] = {}
        self.attrs: dict[str, dict[str, Any]] = {}
        self.external: dict[str, SourceValue] = {}
        self.indoor_changed_at: float = 0
        self.desired_indoor: float = DESIRED_INDOOR_DEFAULT
        self.apply_setpoint = False
        self.hub_input: HubInput | None = None
        self.adaptive_started = False
        self.cop_diagnostic: COPDiagnostic | None = None
        self.last_report: dict[str, Any] | None = None
        self._store: Store[dict[str, Any]] = SmartStore(
            hass, STORE_VERSION, smart_store_key(entry.entry_id), minor_version=STORE_MINOR_VERSION
        )
        self._stats_store: Store[dict[str, Any]] = Store(
            hass, STATS_STORE_VERSION, stats_store_key(entry.entry_id)
        )
        self.stats = DailyStats()
        self.report_last_sent_ms: float | None = None
        # last_reset of the daily cost sensor: moves with the daily reset (never before it)
        self.daily_reset_at: datetime = dt_util.start_of_local_day()
        self._history_store: Store[dict[str, Any]] = HistoryStore(
            hass, HISTORY_STORE_VERSION, history_store_key(entry.entry_id)
        )
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._device_registry_id: str | None = None
        self._started = False
        self._last_connected: bool | None = None
        self._last_defrost: bool | None = None  # DPS 33 as last seen
        self._defrost_start: float | None = None
        self._last_fault = 0
        self._last_cop_value = 0.0
        self._last_outlier = False
        self._last_cop_point_time = 0.0
        self._last_rolling_update = 0.0
        self._last_rolling_sample = 0.0  # last non-idle rolling COP point (5-min sampling)
        self._scop_hour = HourlyCopAccumulator()  # energy-weighted COP of the current hour
        # energy ledger (0.11.0): heat / electricity per hour incl. standby and defrost
        self.ledger = EnergyLedger()
        self._ledger_published_ms = 0.0  # last ledger publication by the 30 s tick
        # system COP (first Aurora entry): extra electricity of the heating system
        self.extra_ledger: EnergyLedger | None = (
            EnergyLedger() if GROUP_SYSTEM_COP in self.groups else None
        )
        self._heating_curve_issue: str | None = None  # curve of the raised repair issue
        self._runtime = CompressorRuntime()
        self._pending_cycle: CALLBACK_TYPE | None = None
        self._stop_unsub: CALLBACK_TYPE | None = None
        # raw hourly prices by UTC hour start, today's ended hours included (cheap hours)
        self.hour_prices: dict[datetime, float] = {}
        # prices at the source's native resolution (0.12.0, see the module docstring)
        self._price_slots: list[PriceSlot] = []
        # cost per counted device energy interval (Fjord DPS 159/160) instead of from power
        self.interval_cost = not self.full and any(
            coordinator.has_dp(energy.dp) for energy in profile.interval_energy
        )

        now_ms = _now_ms()
        self.controller: AdaptiveController | None = None
        if self.full:
            self.controller = AdaptiveController(self.settings, now_ms=now_ms, tz=self.tz)
            self.price_optimizer = self.controller.price_optimizer
        else:
            self.price_optimizer = EnergyPriceOptimizer(now_ms=now_ms, tz=self.tz)
        self.tracker = EnergyTracker(
            time_zone=self.tz,
            cost_accumulator=self.price_optimizer,
            daily_consumption_threshold_kwh=self.settings.get("daily_consumption_threshold_kwh"),
            enable_power_measurements=True,
            cost_from_power=not self.interval_cost,
        )
        self.tracker.power_threshold_monitor.set_thresholds(
            parse_power_thresholds(self.settings.get("power_thresholds"))
        )
        self.hot_water_cop: HotWaterCopTracker | None = None
        if GROUP_HOT_WATER_COP in self.groups:
            self.hot_water_cop = HotWaterCopTracker(
                float(self.settings.get("tank_volume_l") or 200),
                profile.interval_energy[0].interval_minutes,
            )
        self.rolling = RollingCOPCalculator(
            {
                "timeWindow": 24 * 60,
                "minDataPoints": 12,
                "weightingMethod": "runtime_weighted",
                "trendSensitivity": 0.15,
            },
            on_event=self._fire_event,
            daily_cop_getter=lambda: self.values.get("cop_daily"),
        )
        self.scop = SCOPCalculator(now_ms)
        self.sampler: BuildingModelSampler | None = None
        if self.full:
            self.sampler = BuildingModelSampler(
                self.settings, hass.config.time_zone, self.coordinator.get_raw(2)
            )
        self.insights = BuildingInsights(
            enabled=bool(self.settings.get("building_insights_enabled")),
            min_confidence=self.settings.get("insights_min_confidence") or 70,
            translate=core_text,
        )
        self.advisor = WeatherAdvisor(
            defrost_learner=self.controller.defrost_learner if self.controller else None
        )
        self.defrost = Defrost24hCounter()
        kinds = (*VALUE_KINDS, SOURCE_PRICE) if self.full else (SOURCE_POWER, SOURCE_PRICE)
        self.sources = SourceBinder(
            hass, self.settings, kinds, self._on_source_value, self._on_price_state
        )

    # ------------------------------------------------------------------ gating

    def _resolve_groups(self) -> set[str]:
        s = self.settings
        groups = {GROUP_ENERGY, GROUP_COST}
        if self._hot_water_cop_supported():
            groups |= {GROUP_HOT_WATER_COP, GROUP_LEDGER}
        if not self.full:
            return groups
        groups |= {GROUP_ADAPTIVE, GROUP_REPORT, GROUP_INDOOR, GROUP_LEDGER, GROUP_HEAT_PRODUCED}
        if self.coordinator.dhw_enabled:
            groups.add(GROUP_LEDGER_SPLIT)
        if system_entry_id(self.hass) == self.entry.entry_id:
            groups.add(GROUP_SYSTEM_COP)
        if self.profile.climate is not None and self.profile.climate.defrost_dp is not None:
            groups.add(GROUP_DEFROST)
        if s.get("cop_calculation_enabled") is not False:
            groups.add(GROUP_COP)
        if s.get("building_model_enabled"):
            groups.add(GROUP_BUILDING)
        if s.get("building_insights_enabled"):
            groups.add(GROUP_INSIGHTS)
        if s.get("price_optimizer_enabled"):
            groups.add(GROUP_PRICE)
        if s.get("enable_weather_forecast") is True:
            groups.add(GROUP_FORECAST)
        return groups

    def _hot_water_cop_supported(self) -> bool:
        """Tank temperature, compressor state and compressor + heater interval energy."""
        profile = self.profile
        has = self.coordinator.has_dp
        energy = {e.key: e.dp for e in profile.interval_energy}
        tank = profile.find(profile.tank_temperature_key or "")
        state = profile.find(HW_COMPRESSOR_STATE_KEY)
        return (
            self.coordinator.dhw_enabled
            and tank is not None
            and has(tank.dp)
            and state is not None
            and has(state.dp)
            and all(
                key in energy and has(energy[key])
                for key in (HW_COMPRESSOR_ENERGY, HW_HEATER_ENERGY)
            )
        )

    @property
    def adaptive_enabled(self) -> bool:
        """Adaptive control switched on (option, mirrored by the switch entity)."""
        return bool(self.full and self.settings.get("adaptive_control_enabled"))

    # ------------------------------------------------------------------ listeners / events

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Register an entity update callback; returns the remover."""
        self._listeners.append(update_callback)

        @callback
        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    @callback
    def _notify(self) -> None:
        self._check_heating_curve()
        for update_callback in list(self._listeners):
            update_callback()

    @property
    def heating_curve_conflict(self) -> str | None:
        """The active Aurora heating curve (e.g. ``H3``) while adaptive control writes the setpoint.

        With a curve active (DPS 13 not ``off``) the heat pump overwrites a written setpoint
        within seconds, so adaptive control and the curve fight. None = no conflict / unknown.
        """
        if not self.applies_setpoint:
            return None
        curve = self.coordinator.get_value("heating_curve")
        if not isinstance(curve, str) or curve == "off":
            return None
        return curve.upper()

    @callback
    def _check_heating_curve(self) -> None:
        """Raise / remove the ``heating_curve_overrides_setpoint`` repair issue."""
        curve = self.heating_curve_conflict if self._started else None
        if curve == self._heating_curve_issue:
            return
        self._heating_curve_issue = curve
        issue_id = f"{ISSUE_HEATING_CURVE}_{self.entry.entry_id}"
        if curve is None:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        _LOGGER.warning(
            "Heating curve %s of %s is active: the heat pump overrides the setpoint written by "
            "adaptive control. Set the heating curve to Off",
            curve,
            self.entry.title,
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            is_persistent=False,
            config_entry_id=self.entry.entry_id,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_HEATING_CURVE,
            translation_placeholders={"name": self.entry.title, "curve": curve},
        )

    @property
    def device_registry_id(self) -> str | None:
        """Device registry id of this heat pump (resolved lazily)."""
        if self._device_registry_id is None:
            device = dr.async_get(self.hass).async_get_device_by_identifier(
                (DOMAIN, self.coordinator.device_id), self.entry.entry_id
            )
            self._device_registry_id = device.id if device else None
        return self._device_registry_id

    @callback
    def _fire_event(self, event_type: str, tokens: Mapping[str, Any]) -> None:
        """Fire ``adlar_heatpump_event`` (type = Homey trigger id, tokens flattened)."""
        self.coordinator.async_fire_event(event_type, tokens)

    @callback
    def _fire_core_events(self, events: list[dict[str, Any]]) -> None:
        """Fire events returned as ``{"id"|"type", "tokens"?, ...}`` dicts."""
        for event in events:
            event_type = event.get("id") or event.get("type")
            if not event_type:
                continue
            tokens = event.get("tokens")
            if not isinstance(tokens, Mapping):
                tokens = {k: v for k, v in event.items() if k not in ("id", "type", "state")}
            self._fire_event(str(event_type), tokens)

    # ------------------------------------------------------------------ persistence

    def _data_to_save(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "settings": self.settings,
            "energy": self.tracker.to_dict(),
            "insights": self.insights.to_dict(),
            "defrost_24h": self.defrost.get_events(),
            "external": {
                kind: {"value": v.value, "timestamp": v.timestamp}
                for kind, v in self.external.items()
            },
            "indoor_changed_at": self.indoor_changed_at,
            "desired_indoor": self.desired_indoor,
            "apply_setpoint": self.apply_setpoint,
            "cop": {
                "last_point_time": self._last_cop_point_time,
                "last_value": self._last_cop_value,
            },
        }
        if self.controller is not None:
            data["adaptive"] = self.controller.to_dict()
        else:
            data["price_optimizer"] = self.price_optimizer.to_dict()
        if self.sampler is not None:
            data["building"] = self.sampler.get_store_values()
        if self.advisor.forecast is not None:
            data["forecast"] = self.advisor.forecast.to_dict()
        if self.hot_water_cop is not None:
            data["hot_water_cop"] = self.hot_water_cop.to_dict()
        return data

    def _history_to_save(self) -> dict[str, Any]:
        data = {
            "rolling_cop": self.rolling.export_data(),
            "scop": self.scop.export_data(),
            "last_rolling_sample": self._last_rolling_sample,
            "scop_hour": self._scop_hour.to_dict(),
            "ledger": self.ledger.to_dict(),
        }
        if self.extra_ledger is not None:
            data["system_extra_ledger"] = self.extra_ledger.to_dict()
        return data

    @callback
    def _schedule_save(self) -> None:
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    @callback
    def _schedule_history_save(self) -> None:
        self._history_store.async_delay_save(self._history_to_save, HISTORY_SAVE_DELAY)

    def _stats_to_save(self) -> dict[str, Any]:
        return {
            "stats": self.stats.to_dict(),
            "report": {"last_sent_ms": self.report_last_sent_ms},
        }

    @callback
    def _schedule_stats_save(self) -> None:
        self._stats_store.async_delay_save(self._stats_to_save, STATS_SAVE_DELAY)

    async def async_mark_report_sent(self, sent_ms: float) -> None:
        """Remember the delivery of the weekly report (saved now: a restart never resends it)."""
        self.report_last_sent_ms = sent_ms
        await self._stats_store.async_save(self._stats_to_save())

    def _restore_history(self, data: Mapping[str, Any], now_ms: float) -> None:
        if isinstance(rolling := data.get("rolling_cop"), Mapping):
            self.rolling.import_data(rolling, now_ms)
        if isinstance(scop := data.get("scop"), Mapping):
            self.scop.import_data(scop)
        self._last_rolling_sample = _num(data.get("last_rolling_sample")) or 0
        self._scop_hour = HourlyCopAccumulator.from_dict(data.get("scop_hour"))
        self.ledger = EnergyLedger.from_dict(data.get("ledger"))
        if self.extra_ledger is not None:
            self.extra_ledger = EnergyLedger.from_dict(data.get("system_extra_ledger"))

    def _restore(self, data: Mapping[str, Any], now_ms: float) -> None:
        self.tracker.load_dict(data.get("energy"))
        self.insights.restore(data.get("insights"))
        self.defrost = Defrost24hCounter.restore(data.get("defrost_24h"), now_ms)
        for kind, raw in (data.get("external") or {}).items():
            if kind in VALUE_KINDS and isinstance(raw, Mapping):
                value, timestamp = _num(raw.get("value")), _num(raw.get("timestamp"))
                if value is not None and timestamp is not None:
                    self.external[kind] = SourceValue(value, timestamp)
        self.indoor_changed_at = _num(data.get("indoor_changed_at")) or 0
        desired = _num(data.get("desired_indoor"))
        if desired is not None and 15 <= desired <= 25:
            self.desired_indoor = desired
        self.apply_setpoint = data.get("apply_setpoint") is True
        cop = data.get("cop") or {}
        self._last_cop_point_time = _num(cop.get("last_point_time")) or 0
        self._last_cop_value = _num(cop.get("last_value")) or 0
        if self.controller is not None:
            self.controller.restore(data.get("adaptive"), now_ms=now_ms)
        elif isinstance(price := data.get("price_optimizer"), Mapping):
            self.price_optimizer.restore_state(price, now_ms=now_ms)
        if self.sampler is not None and isinstance(building := data.get("building"), Mapping):
            self.sampler.restore(building, self.settings, self.coordinator.get_raw(2))
        if isinstance(forecast := data.get("forecast"), Mapping):
            try:
                self.advisor.set_forecast(WeatherForecast.from_dict(forecast))
            except KeyError, TypeError, ValueError:
                _LOGGER.debug("Stored forecast discarded")
        if self.hot_water_cop is not None:
            self.hot_water_cop.load_dict(data.get("hot_water_cop"), now_ms)

    def _apply_setting_changes(self, previous: Mapping[str, Any] | None) -> None:
        """Port of the ``onSettings`` side effects for options changed since the last run."""
        if not previous:
            return
        changed = {k for k, v in self.settings.items() if previous.get(k) != v}
        if not changed:
            return
        _LOGGER.debug("Options changed since last start: %s", sorted(changed))
        if self.controller is not None:
            updates = self.controller.apply_settings(self.settings, changed)
            if updates:
                self.settings.update(updates)
                self._write_options(updates)
        if self.sampler is not None:
            mode = self.coordinator.get_raw(2)
            if "building_profile" in changed:
                self.sampler.soft_reset(self.settings.get("building_profile") or "average")
            self.sampler.apply_learning_settings(self.settings, sorted(changed), mode)

    @callback
    def _write_options(self, updates: Mapping[str, Any]) -> None:
        """Write changed settings back into the entry options (no reload is triggered)."""
        options = {
            k: dict(v) if isinstance(v, Mapping) else v for k, v in self.entry.options.items()
        }
        for key, value in updates.items():
            opt = OPTIONS_BY_KEY.get(key)
            if opt is None:
                continue
            options.setdefault(opt.section, {})[key] = value
        self.hass.config_entries.async_update_entry(self.entry, options=options)

    # ------------------------------------------------------------------ lifecycle

    async def async_start(self) -> None:
        """Restore state, bind sources and start the timers."""
        now_ms = _now_ms()
        data = await self._store.async_load() or {}
        self._restore(data, now_ms)
        self._restore_history(await self._history_store.async_load() or {}, now_ms)
        stats_data = await self._stats_store.async_load() or {}
        self.stats = DailyStats.from_dict(stats_data.get("stats"))
        report = stats_data.get("report")
        self.report_last_sent_ms = (
            _num(report.get("last_sent_ms")) if isinstance(report, Mapping) else None
        )
        self._apply_setting_changes(data.get("settings"))

        if self.controller is not None:
            self.controller.load_price_settings()
            self.controller.load_priority_settings()
            stored_dps4 = self.controller.state.last_dps4
            initial = AdaptiveController.initial_simulated_target(
                stored_dps4, _num(self.coordinator.get_value("target_temperature"))
            )
            if initial is not None:
                self.values["adaptive_simulated_target"] = initial
        else:
            self._load_standalone_price_settings()
        self._load_octopus_price_settings()
        for point in self.price_optimizer.get_price_data():
            hour = datetime.fromtimestamp(point["timestamp"] / 1000, tz=UTC)
            self.hour_prices.setdefault(hour, point["price"])
        # stored optimizer prices as hourly slots until the price entity delivers its own
        self._price_slots = merge_price_slots(
            [],
            [(hour, hour + timedelta(hours=1), price) for hour, price in self.hour_prices.items()],
        )

        self._fire_core_events(self.tracker.initialize(now_ms))
        self._last_connected = self.coordinator.connected
        if self.full:
            self._last_defrost = parse_bool(self.coordinator.get_raw(33))
        self.tracker.set_connection_state(
            self.coordinator.connected, now_ms, self._internal_power(now_ms)
        )

        self.sources.async_start()
        if (indoor := self.external.get(SOURCE_INDOOR)) is not None:
            self.values["indoor_temperature"] = indoor.value

        self._unsubs.append(self.coordinator.async_add_dps_listener(self._on_dps))
        self._unsubs.append(self.coordinator.async_add_listener(self._on_coordinator_update))
        self._start_timers()
        self._stop_unsub = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._async_on_hass_stop
        )
        self._started = True

        if self.adaptive_enabled:
            self._try_start_adaptive(raise_errors=False)

        self._publish_all(now_ms)
        self._schedule_save()

    async def _async_on_hass_stop(self, _event: Event) -> None:
        self._stop_unsub = None
        await self.async_stop()

    async def async_stop(self) -> None:
        """Cancel timers, unbind sources and persist the state."""
        if not self._started:
            return
        self._started = False
        if self._stop_unsub is not None:
            self._stop_unsub()
            self._stop_unsub = None
        self.sources.async_stop()
        if self._pending_cycle is not None:
            self._pending_cycle()
            self._pending_cycle = None
        while self._unsubs:
            self._unsubs.pop()()
        self.tracker.stop()
        self._check_heating_curve()  # not started any more: removes the repair issue
        await self._store.async_save(self._data_to_save())
        await self._history_store.async_save(self._history_to_save())
        await self._stats_store.async_save(self._stats_to_save())

    async def async_remove_store(self) -> None:
        """Delete the persisted state, history and statistics (entry removed)."""
        await self._store.async_remove()
        await self._history_store.async_remove()
        await self._stats_store.async_remove()

    def _load_standalone_price_settings(self) -> None:
        """Price mode and financial components for the cost of non-adaptive profiles."""
        s = self.settings
        self.price_optimizer.set_price_mode(s.get("price_calculation_mode") or "all_in")
        self.price_optimizer.set_financial_components(
            {
                "storageFee": s.get("supplier_fee_inc_vat", 0.0182),
                "energyTax": s.get("electricity_tax_inc_vat", 0.11085),
                "vatPercentage": s.get("vat_percentage", 21),
            }
        )

    def _load_octopus_price_settings(self) -> None:
        """Octopus rates are final prices (GBP/kWh incl. VAT): use them unchanged.

        The price calculation mode and VAT options add Dutch-style VAT and taxes to a market
        price; for an Octopus Energy price entity they are ignored (market mode, 0 % VAT).
        """
        if (entity_id := self.sources.price_entity) is None or octopus_base(entity_id) is None:
            return
        self.price_optimizer.set_price_mode("market")
        self.price_optimizer.set_financial_components({"vatPercentage": 0})

    def _track_interval(
        self,
        action: Callable[[datetime], Coroutine[Any, Any, None] | None],
        interval: timedelta,
    ) -> None:
        self._unsubs.append(async_track_time_interval(self.hass, action, interval))

    def _start_timers(self) -> None:
        g = self.groups
        self._track_interval(self._energy_tick, ENERGY_TICK)
        self._track_interval(self._ledger_tick, LEDGER_INTERVAL)
        self._track_interval(self._stats_tick, STATS_INTERVAL)
        self._unsubs.append(
            async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=0)
        )
        self._unsubs.append(
            async_track_time_change(self.hass, self._top_of_hour, minute=0, second=10)
        )
        if self.sources.price_entity:
            self._unsubs.append(
                async_track_time_change(self.hass, self._cheap_hours_tick, minute=0, second=0)
            )
        if not self.full:
            return
        if GROUP_COP in g:
            self._track_interval(self._cop_tick, COP_INTERVAL)
            self._track_interval(self._idle_tick, IDLE_COP_INTERVAL)
            self._track_interval(self._scop_tick, SCOP_INTERVAL)
        if GROUP_DEFROST in g:
            self._track_interval(self._defrost_tick, DEFROST_REFRESH_INTERVAL)
        self._track_interval(self._async_adaptive_cycle, ADAPTIVE_INTERVAL)
        if GROUP_BUILDING in g:
            self._track_interval(self._building_tick, BUILDING_INTERVAL)
        if GROUP_INSIGHTS in g:
            self._track_interval(self._insights_tick, INSIGHTS_INTERVAL)
        if GROUP_FORECAST in g:
            self._track_interval(self._async_forecast_tick, FORECAST_INTERVAL)
            self._unsubs.append(async_call_later(self.hass, 5, self._async_forecast_tick))
        self._track_interval(self._performance_tick, PERFORMANCE_INTERVAL)
        self._unsubs.append(
            async_call_later(self.hass, PERFORMANCE_FIRST_DELAY, self._performance_tick)
        )
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._daily_report, hour=DAILY_REPORT_HOUR, minute=0, second=0
            )
        )

    # ------------------------------------------------------------------ inputs

    def _internal_power(self, now_ms: float) -> InternalPowerReading | None:
        """Return the heat pump's own power reading and its receive time.

        Aurora: the power module (DPS 104). Fjord: the average power of the latest counted
        15-minute energy interval (DPS 159 + 160), valid while connected and stamped with
        the caller's ``now_ms`` (a later stamp would be rejected as from the future).
        """
        if not self.full:
            if not self.interval_cost or not self.coordinator.connected:
                return None
            power = self.coordinator.interval_power(
                self.profile.energy_total_key or "",
                datetime.fromtimestamp(now_ms / 1000, tz=UTC),
            )
            return None if power is None else InternalPowerReading(power, now_ms)
        value = _num(self.coordinator.get_value("electric_power"))
        received = self.coordinator.last_data_received
        if value is None or received is None:
            return None
        return InternalPowerReading(value=value, timestamp=received.timestamp() * 1000)

    def fresh_external(self, kind: str, now_ms: float) -> float | None:
        """Return a received external value younger than the 1 h TTL."""
        entry = self.external.get(kind)
        if entry is None or now_ms - entry.timestamp >= EXTERNAL_TTL_MS:
            return None
        return entry.value

    def indoor_temperature(self) -> float | None:
        """Indoor temperature: the heating hub's when it feeds one, else the external source.

        The external value has no TTL, like the Homey capability.
        """
        if self.hub_input is not None:
            return self.hub_input.indoor_temperature
        entry = self.external.get(SOURCE_INDOOR)
        if entry is None or not INDOOR_MIN <= entry.value <= INDOOR_MAX:
            return None
        return entry.value

    def indoor_staleness(self, now_ms: float) -> str:
        """``fresh`` / ``warn`` / ``stale`` (ADR-067 D2, external-temperature-service)."""
        if self.indoor_temperature() is None:
            return "fresh"
        if self.indoor_changed_at == 0:
            self.indoor_changed_at = now_ms
            return "fresh"
        return classify_indoor_staleness(now_ms - self.indoor_changed_at)

    @property
    def effective_desired_indoor(self) -> float:
        """Desired indoor temperature: the heating hub's weighted target, else the number."""
        if self.hub_input is not None:
            return self.hub_input.desired_indoor
        return self.desired_indoor

    @property
    def applies_setpoint(self) -> bool:
        """Adaptive control runs and writes its recommendation to the setpoint."""
        return self.adaptive_enabled and self.apply_setpoint

    @property
    def price_slots(self) -> list[tuple[datetime, datetime, float]]:
        """Prices as sorted UTC ``(start, end, price)`` slots at the source's resolution."""
        return list(self._price_slots)

    @callback
    def set_hub_input(self, hub_input: HubInput | None) -> None:
        """Heating hub input for adaptive control (None = use the configured sources)."""
        if hub_input == self.hub_input:
            return
        previous_indoor = self.indoor_temperature()
        self.hub_input = hub_input
        indoor = self.indoor_temperature()
        if indoor is not None and not same_indoor_reading(previous_indoor, indoor):
            self.indoor_changed_at = _now_ms()
        self.values["indoor_temperature"] = indoor
        if self._started:
            self._notify()

    def outdoor_with_fallback(self, now_ms: float) -> float | None:
        """Fresh external outdoor temperature, else the heat pump's ambient sensor (DPS 26)."""
        return outdoor_temperature_with_fallback(
            self.fresh_external(SOURCE_OUTDOOR, now_ms),
            _num(self.coordinator.get_value("ambient_temperature")),
        )

    def _defrosting(self) -> bool:
        return bool(parse_bool(self.coordinator.get_raw(33))) if self.full else False

    # ------------------------------------------------------------------ source values

    @callback
    def _on_source_value(self, kind: str, value: float, timestamp: float) -> None:
        self.receive_external_value(kind, value, timestamp)

    @callback
    def receive_external_value(
        self, kind: str, value: float, timestamp: float | None = None
    ) -> None:
        """Feed a converted external value (source entity or ``set_external_value`` action).

        Raises ValueError when the core rejects the value.
        """
        now_ms = _now_ms()
        received = now_ms if timestamp is None else timestamp
        fresh = now_ms - received < EXTERNAL_TTL_MS
        if kind == SOURCE_INDOOR:
            previous = self.external.get(SOURCE_INDOOR)
            changed = self.indoor_changed_at == 0 or not same_indoor_reading(
                previous.value if previous else None, value
            )
            self.external[kind] = SourceValue(value, received)
            if self.hub_input is None:
                if changed:
                    self.indoor_changed_at = received
                self.values["indoor_temperature"] = value
        elif kind == SOURCE_POWER:
            self.external[kind] = SourceValue(value, received)
            if fresh:
                events = self.tracker.receive_external_power(
                    value, now_ms, self._internal_power(now_ms), is_defrosting=self._defrosting()
                )
                self._fire_core_events(events)
                self._publish_energy()
        elif kind == SOURCE_WIND:
            self.external[kind] = SourceValue(value, received)
            if self.controller is not None:
                self.controller.wind.receive_external_wind_speed(value, now_ms=received)
        else:
            self.external[kind] = SourceValue(value, received)
        if self._started:
            self._notify()
            self._schedule_save()

    @callback
    def _on_price_state(self, state: State | None) -> None:
        if state is None:
            return
        if reason := rejected_price_entity(state.entity_id, state.attributes):
            _LOGGER.warning(
                "%s is an Octopus Energy %s entity and cannot be used as electricity price",
                state.entity_id,
                reason,
            )
            return
        now = dt_util.utcnow()
        rates = [rate.attributes for rate in octopus_rate_states(self.hass, state.entity_id)]
        # an event's state is its timestamp, never a price
        value = None if state.domain == "event" else state.state
        self._price_slots = merge_price_slots(
            self._price_slots,
            price_slots_from_state(value, state.attributes, now, self.tz, rates),
        )
        self._merge_hour_prices(
            hourly_prices_from_state(value, state.attributes, now, self.tz, rates), now
        )
        prices = prices_from_state(value, state.attributes, now, self.tz, rates)
        if not prices:
            return
        try:
            self.set_external_prices(prices, hourly_slots=False)
        except ValueError as err:
            _LOGGER.warning("Prices from %s rejected: %s", state.entity_id, err)

    @callback
    def set_external_prices(self, prices: Mapping[str, float], *, hourly_slots: bool = True) -> int:
        """Load hour-offset prices into the price optimizer; returns the hour count.

        ``hourly_slots``: also store them as one-hour :attr:`price_slots` (the action); off when
        the price entity already provided its native-resolution slots.
        """
        now_ms = _now_ms()
        self.price_optimizer.set_external_prices(dict(prices), now_ms=now_ms)
        now = datetime.fromtimestamp(now_ms / 1000, tz=UTC)
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        hourly: dict[datetime, float] = {}
        for offset, price in prices.items():
            try:
                hourly[current_hour + timedelta(hours=int(offset))] = float(price)
            except TypeError, ValueError:
                continue
        if hourly_slots:
            self._price_slots = merge_price_slots(
                self._price_slots,
                [(hour, hour + timedelta(hours=1), price) for hour, price in hourly.items()],
            )
        self._merge_hour_prices(hourly, now)
        self._publish_prices(now_ms)
        if self._started:
            self._notify()
            self._schedule_save()
        return len(prices)

    @callback
    def _merge_hour_prices(self, prices: Mapping[datetime, float], now: datetime) -> None:
        """Merge hourly prices; drop the hours (and slots) before local midnight of today."""
        self.hour_prices.update(prices)
        local_now = now.astimezone(self.tz)
        midnight = datetime(local_now.year, local_now.month, local_now.day, tzinfo=self.tz)
        self.hour_prices = {
            hour: price for hour, price in self.hour_prices.items() if hour >= midnight
        }
        self._price_slots = [slot for slot in self._price_slots if slot[0] >= midnight]
        self._publish_cheap_hours(now)

    def _publish_cheap_hours(self, now: datetime) -> None:
        """State and attributes of the cheap-hours binary sensor."""
        if not self.sources.price_entity:
            return
        count = int(self.settings.get("cheap_hours_per_day") or 3)
        selected = select_cheap_hours(
            self.hour_prices,
            self.tz,
            count,
            contiguous=bool(self.settings.get("cheap_hours_contiguous")),
        )
        local_now = now.astimezone(self.tz)
        today = local_now.date()
        current_hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        today_hours = sorted(selected.get(today, ()))
        tomorrow_hours = sorted(selected.get(today + timedelta(days=1), ()))
        upcoming = [hour for hour in (*today_hours, *tomorrow_hours) if hour > now]

        def _iso(hour: datetime) -> str:
            return hour.astimezone(self.tz).isoformat()

        self.values["cheap_hours"] = current_hour in today_hours
        self.attrs["cheap_hours"] = {
            "cheap_hours_today": [_iso(hour) for hour in today_hours],
            "cheap_hours_tomorrow": [_iso(hour) for hour in tomorrow_hours],
            "next_cheap_start": _iso(upcoming[0]) if upcoming else None,
            "hours_per_day": count,
            "contiguous": bool(self.settings.get("cheap_hours_contiguous")),
        }

    @callback
    def _cheap_hours_tick(self, now: datetime) -> None:
        self._merge_hour_prices({}, now)
        self._notify()

    @callback
    def _top_of_hour(self, _now: datetime) -> None:
        if entity_id := self.sources.price_entity:
            self._on_price_state(self.hass.states.get(entity_id))
        self._publish_prices(_now_ms())
        self._notify()

    # ------------------------------------------------------------------ device data

    @callback
    def _on_coordinator_update(self) -> None:
        connected = self.coordinator.connected
        if connected == self._last_connected:
            return
        previous = self._last_connected
        self._last_connected = connected
        now_ms = _now_ms()
        self._fire_core_events(
            self.tracker.set_connection_state(connected, now_ms, self._internal_power(now_ms))
        )
        if not connected and self.hot_water_cop is not None:
            # a cycle spanning a connection gap has unreliable temperatures and energy
            self._hot_water_outcomes(self.hot_water_cop.interrupt(now_ms), now_ms)
            self._notify()
        if (
            connected
            and previous is False
            and AdaptiveController.on_connection_restored(
                self.adaptive_enabled, self.adaptive_started
            )
        ):
            self._schedule_cycle(ADAPTIVE_RECONNECT_DELAY)

    @callback
    def _on_dps(self, update: DpsUpdate) -> None:
        if update.optimistic:
            return
        now_ms = update.timestamp.timestamp() * 1000
        received = update.received
        if update.counted_energy and self.interval_cost:
            self._account_interval_cost(sum(update.counted_energy.values()), now_ms)
            if not self.external_power_configured:
                # booked in the middle of the 15-minute interval it was used in
                half = self.profile.interval_energy[0].interval_minutes * 30_000
                self.ledger.add_electricity(
                    now_ms - half, self.tz, sum(update.counted_energy.values()), "hot_water"
                )
        if self.hot_water_cop is not None:
            self._update_hot_water_cop(now_ms, update.counted_energy)
        if self.full:
            if 33 in received:
                self._handle_defrost(bool(parse_bool(received[33])), now_ms)
            if 15 in received:
                self._handle_fault(received[15])
            if not self.coordinator.compressor_dps.isdisjoint(received):
                self.stats.compressor(now_ms, self.tz, self.coordinator.compressor_running())
            if 4 in update.changed and self.controller is not None:
                setpoint = _num(self.coordinator.get_value("target_temperature"))
                if setpoint is not None:
                    self.controller.store_dps4(setpoint)
        # TS handleTuyaData: every message re-evaluates the measured power
        self._fire_core_events(self.tracker.tick(now_ms, self._internal_power(now_ms)))
        self._publish_energy()
        if self._started:
            self._notify()

    @callback
    def _update_hot_water_cop(
        self, now_ms: float, counted: Mapping[str, float] | None = None
    ) -> None:
        """Feed the hot water COP tracker (``counted`` None: timer tick)."""
        tracker = self.hot_water_cop
        if tracker is None:
            return
        total = self.coordinator.interval_energy_total
        compressor_kwh = total(HW_COMPRESSOR_ENERGY)
        heater_kwh = total(HW_HEATER_ENERGY)
        if counted is None:
            outcomes = tracker.tick(now_ms, compressor_kwh, heater_kwh)
        else:
            state = self.coordinator.get_value(HW_COMPRESSOR_STATE_KEY)
            compressor_on = None if state in (None, "unknown") else state in HW_COMPRESSOR_HEATING
            outcomes = tracker.update(
                now_ms,
                compressor_on=compressor_on,
                tank_temp=_num(self.coordinator.get_value(self.profile.tank_temperature_key or "")),
                compressor_kwh=compressor_kwh,
                heater_kwh=heater_kwh,
                compressor_counted=HW_COMPRESSOR_ENERGY in counted,
                heater_counted=HW_HEATER_ENERGY in counted,
            )
        self._hot_water_outcomes(outcomes, now_ms)

    @callback
    def _hot_water_outcomes(self, outcomes: list[CycleOutcome], now_ms: float) -> None:
        for outcome in outcomes:
            if outcome.cycle is not None:
                cycle = outcome.cycle
                self.stats.add_hot_water_cycle(
                    cycle.end_ms, self.tz, cycle.heat_kwh, cycle.electricity_kwh
                )
                self.ledger.add_heat(cycle.end_ms, self.tz, cycle.heat_kwh, "hot_water")
                _LOGGER.debug(
                    "Hot water cycle: COP %.2f (%.2f kWh heat, %.3f kWh electricity, +%.0f K)",
                    cycle.cop,
                    cycle.heat_kwh,
                    cycle.electricity_kwh,
                    cycle.temperature_rise,
                )
            else:
                _LOGGER.debug("Hot water cycle not counted: %s", outcome.reason)
        if outcomes:
            self._publish_hot_water_cop(now_ms)
            self._publish_ledger(now_ms)
            self._schedule_save()
            self._schedule_history_save()

    @callback
    def _account_interval_cost(self, delta_kwh: float, now_ms: float) -> None:
        """Add the cost of one counted device interval (delta × price of that interval).

        The delta is reported at the end of its 15-minute interval, so the price of the
        interval's middle is used (the current price when that hour has no price any more).
        """
        po = self.price_optimizer
        interval_ms = (self.profile.interval_energy[0].interval_minutes * 60_000) / 2
        price_time = now_ms - interval_ms
        if not po.get_current_price(price_time):
            price_time = now_ms
        if not po.get_current_price(price_time):
            return
        po.accumulate_cost(delta_kwh, now_ms=price_time)
        total = self.coordinator.interval_energy_total(self.profile.energy_total_key or "") or 0.0
        hourly = po.accumulate_hourly_cost(total, now_ms=now_ms)
        self.tracker.record_cost(po.get_accumulated_daily_cost(), hourly)
        self._schedule_save()

    @callback
    def _handle_defrost(self, current: bool, now_ms: float) -> None:
        if self._last_defrost is not None and current != self._last_defrost:
            if current:
                self._defrost_start = now_ms
            elif self._defrost_start is not None:
                duration = (now_ms - self._defrost_start) / 1000
                outdoor = self.outdoor_with_fallback(now_ms) or 0
                humidity = None
                if self.advisor.forecast is not None and self.advisor.forecast.hourly:
                    humidity = self.advisor.forecast.hourly[0].humidity
                if self.controller is not None:
                    self.controller.on_defrost_complete(outdoor, duration, humidity, now_ms=now_ms)
                self._defrost_start = None
                self.defrost.record(duration, now_ms)
                self.stats.add_defrost(now_ms, self.tz, duration / 60)
                self._publish_defrost(now_ms)
                self._schedule_save()
        self._last_defrost = current

    @callback
    def _handle_fault(self, raw: Any) -> None:
        code = int(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else 0
        if code > 0 and code != self._last_fault:
            self._fire_event(
                "fault_detected",
                {
                    "fault_code": code,
                    "fault_description": self.coordinator.get_value("fault") or "unknown",
                },
            )
            self._last_fault = code
        elif code == 0:
            self._last_fault = 0

    # ------------------------------------------------------------------ timers

    @callback
    def _energy_tick(self, _now: datetime | None = None) -> None:
        self.sources.async_refresh_timestamps()
        now_ms = _now_ms()
        self._fire_core_events(self.tracker.tick(now_ms, self._internal_power(now_ms)))
        self._publish_energy()
        if self.hot_water_cop is not None:
            self._update_hot_water_cop(now_ms)
            self._publish_hot_water_cop(now_ms)  # the 7-day window moves on
        self._notify()
        self._schedule_save()

    @callback
    def _midnight(self, _now: datetime) -> None:
        now_ms = _now_ms()
        self._fire_core_events(self.tracker.reset_daily(now_ms))
        self.daily_reset_at = dt_util.start_of_local_day()
        self._publish_energy()
        self._notify()
        self._schedule_save()

    @callback
    def _defrost_tick(self, _now: datetime) -> None:
        self._publish_defrost(_now_ms())
        self._notify()

    # ---- daily statistics (weekly report, 0.10.0)

    def _hub(self) -> Any:
        """Return the heating hub of this entry (None without one)."""
        return getattr(self.entry.runtime_data, "hub", None)

    def _room_samples(self) -> list[RoomSample]:
        """Heated rooms of the hub and the indoor temperature adaptive control uses."""
        rooms: list[RoomSample] = []
        hub = self._hub()
        if hub is not None and hub.config.enabled:
            names = {room.id: room.name for room in hub.config.rooms}
            rooms.extend(
                RoomSample(state.room_id, names[state.room_id], state.temperature, state.target)
                for state in hub.room_states
                if state.room_id in names
            )
        if self.full and self.adaptive_enabled:
            indoor = self.indoor_temperature()
            rooms.append(RoomSample(HOUSE, "House", indoor, self.effective_desired_indoor))
        return rooms

    # ---- daily energy: which source is real (0.10.0 fix)

    @property
    def external_power_configured(self) -> bool:
        """An external power meter is configured (the *External energy* sensors measure it)."""
        return bool(self.settings.get(source_option(SOURCE_POWER)))

    def daily_energy_keys(self) -> tuple[str, ...]:
        """Sensor keys of the daily energy, best first (the panel takes the first that exists).

        The *External energy today* sensor only counts an external power meter: it leads when
        one is configured and is left out otherwise (it would stay 0). Then the device's own
        counters: the Aurora's daily energy (DPS 18) and the Fjord's interval-energy total (a
        ``total_increasing`` sensor: the panel takes each day's change from its statistics).
        """
        device: list[str] = []
        if self.profile.find("energy_today") is not None:
            device.append("energy_today")
        if self.profile.energy_total_key:
            device.append(self.profile.energy_total_key)
        if self.external_power_configured:
            return ("external_energy_daily", *device)
        return tuple(device)

    def energy_today_kwh(self, now_ms: float | None = None) -> float | None:
        """Electricity used today (kWh) from the same source as :meth:`daily_energy_keys`."""
        if self.external_power_configured:
            return _num(self.values.get("external_energy_daily"))
        if self.profile.find("energy_today") is not None:
            return _num(self.coordinator.get_value("energy_today"))
        day = self.stats.get(local_date(_now_ms() if now_ms is None else now_ms, self.tz))
        return round(day.electricity_kwh, 3) if day is not None else None

    def _stats_energy(self) -> tuple[float | None, str]:
        """(counter kWh, source) for the daily statistics; the source never mixes counters."""
        if self.interval_cost:
            total = self.coordinator.interval_energy_total(self.profile.energy_total_key or "")
            return total, "interval"
        if not self.external_power_configured and self.profile.find("energy_today") is not None:
            # the device's own daily counter (resets at midnight; DailyStats handles the reset)
            return _num(self.coordinator.get_value("energy_today")), "device_daily"
        return self.tracker.cumulative_energy_kwh, "measured"

    def _stats_sample(self, now_ms: float) -> StatsSample:
        get = self.coordinator.get_value
        po = self.price_optimizer
        price = po.get_effective_price(now_ms=now_ms) if po.get_current_price(now_ms) else None
        level = level_at(classify_hours(self.hour_prices, self.tz), now_ms)
        energy, energy_source = self._stats_energy()
        heater = (
            self.coordinator.interval_energy_total(HW_HEATER_ENERGY)
            if self.hot_water_cop is not None
            else None
        )
        running = self.coordinator.compressor_running() if self.full else None
        integral = None
        if (
            self.controller is not None
            and self.adaptive_enabled
            and self.controller.state.last_control_mode == "positional"
        ):
            integral = self.controller.positional_pi.get_integral()
        return StatsSample(
            energy_kwh=energy,
            energy_source=energy_source,
            cop=_num(self.values.get("cop")) if running else None,
            price=price,
            price_level=level,
            outdoor=self.outdoor_with_fallback(now_ms),
            flow=_num(get("outlet_temperature")) if self.full else None,
            return_temp=_num(get("inlet_temperature")) if self.full else None,
            running=running,
            integral=integral,
            rooms=self._room_samples(),
            heater_kwh=heater,
        )

    def _cycles_from_hub(self, now_ms: float) -> None:
        """Compressor starts / runs of today (and yesterday early on) from the hub tracker."""
        hub = self._hub()
        cycling = getattr(hub, "cycling", None) if hub is not None else None
        if cycling is None:
            return
        today = local_date(now_ms, self.tz)
        for day in (today - timedelta(days=1), today):
            start = day_start_ms(day, self.tz)
            if day != today and now_ms - start > CYCLES_YESTERDAY_MS:
                continue
            end = day_start_ms(day + timedelta(days=1), self.tz)
            self.stats.set_cycles(
                day, cycling.starts_between(start, end), cycling.runs_between(start, end)
            )

    @callback
    def _stats_tick(self, _now: datetime | None = None) -> None:
        now_ms = _now_ms()
        try:
            self.stats.sample(now_ms, self.tz, self._stats_sample(now_ms))
            self._cycles_from_hub(now_ms)
        except Exception:
            _LOGGER.exception("%s: recording the daily statistics failed", self.entry.title)
            return
        self._schedule_stats_save()

    # ---- energy ledger (0.11.0)

    def _ledger_power(self) -> float | None:
        """Electrical power for the ledger: fresh external meter, else the power module (W)."""
        external = _num(self.tracker.capabilities.get("adlar_external_power"))
        if external is not None and external >= 0:
            return external
        if not self.full or not self.coordinator.connected:
            return None
        if self.coordinator.get_value("power_module") == "none":
            return None  # no power module: DPS 104 is not a measurement
        power = _num(self.coordinator.get_value("electric_power"))
        return power if power is not None and power >= 0 else None

    def _ledger_use(self) -> tuple[bool, Use]:
        """Return (unit switched on, use) from the operating mode (combined: space heating)."""
        climate = self.profile.climate
        if climate is None:
            return True, "hot_water"
        power, comp = mode_state(self.coordinator, climate.mode, climate.power_dp)
        if comp is None:
            return power, "space_heating"
        if comp.space == "cool":
            return power, "cooling"
        if comp.space is None and comp.dhw:
            return power, "hot_water"
        return power, "space_heating"

    def _ledger_heat_w(self, now_ms: float, power: float | None) -> tuple[float | None, bool]:
        """(thermal power W, estimated) while the compressor runs (Aurora)."""
        get = self.coordinator.get_value
        flow = self.fresh_external(SOURCE_FLOW, now_ms)
        if flow is None:
            flow = _num(get("water_flow"))
        inlet, outlet = _num(get("inlet_temperature")), _num(get("outlet_temperature"))
        if flow is not None and inlet is not None and outlet is not None:
            return (heat_power_w(flow, inlet, outlet) if flow > 0 else 0.0), False
        cop = _num(self.values.get("cop"))
        if flow is None and cop is not None and cop > 0 and power is not None and power > 0:
            return cop * power, True  # no flow known: estimate from the instantaneous COP
        return None, False

    def _ledger_sample(self, now_ms: float) -> LedgerSample | None:
        """Return what the heat pump does now (None: unknown, the next interval is skipped)."""
        power = self._ledger_power()
        if self.full:
            if not self.coordinator.connected:
                return None
            on, use = self._ledger_use()
            defrost = self._defrosting()
            running = on and (bool(self.coordinator.compressor_running()) or defrost)
            heat_w, estimated = (None, False)
            if running and use != "cooling":
                heat_w, estimated = self._ledger_heat_w(now_ms, power)
            return LedgerSample(
                power_w=power,
                use=use,
                running=running,
                defrost=defrost,
                heat_w=heat_w,
                heat_estimated=estimated,
            )
        if not self.external_power_configured or power is None:
            return None  # Fjord without a meter: the interval energy is booked when counted
        state = self.coordinator.get_value(HW_COMPRESSOR_STATE_KEY)
        heater = self.coordinator.get_value("heater_running") is True
        running = state in HW_COMPRESSOR_HEATING or heater
        return LedgerSample(power_w=power, use="hot_water", running=running, discrete_heat=True)

    def _extra_power(self) -> float | None:
        """Sum of the system's extra power sensors (W); None when none reports."""
        total: float | None = None
        for entity_id in self.settings.get(SYSTEM_EXTRA_POWER) or []:
            value = read_state(self.hass, SOURCE_POWER, self.hass.states.get(entity_id))
            if value is not None:
                total = (total or 0.0) + value
        return total

    @callback
    def _ledger_tick(self, _now: datetime | None = None) -> None:
        now_ms = _now_ms()
        try:
            self.ledger.sample(now_ms, self.tz, self._ledger_sample(now_ms))
            if self.extra_ledger is not None:
                extra = self._extra_power()
                self.extra_ledger.sample(
                    now_ms, self.tz, LedgerSample(power_w=extra) if extra is not None else None
                )
            publish = not 0 <= now_ms - self._ledger_published_ms < LEDGER_PUBLISH_INTERVAL_MS
            if publish:
                self._publish_ledger(now_ms)
        except Exception:
            _LOGGER.exception("%s: updating the energy ledger failed", self.entry.title)
            return
        self._schedule_history_save()
        if publish:
            # every 5 min, not every 30 s: the COP attributes change on every running tick
            self._ledger_published_ms = now_ms
            self._notify()

    def system_ledgers(self) -> tuple[list[tuple[str, EnergyLedger]], list[str]]:
        """((title, ledger) of every loaded entry that measures heat, titles left out).

        The extra power ledger of this entry is included (title ``""``) when configured.
        """
        included: list[tuple[str, EnergyLedger]] = []
        excluded: list[str] = []
        for entry in self.hass.config_entries.async_loaded_entries(DOMAIN):
            smart = getattr(getattr(entry, "runtime_data", None), "smart", None)
            if not isinstance(smart, SmartManager):
                continue
            if GROUP_LEDGER in smart.groups:
                included.append((entry.title, smart.ledger))
            else:
                excluded.append(entry.title)
        if self.extra_ledger is not None and self.settings.get(SYSTEM_EXTRA_POWER):
            included.append(("", self.extra_ledger))
        return included, excluded

    def system_totals(self, now_ms: float, hours: int) -> LedgerTotals:
        """Return the combined ledger totals of the system over a window."""
        totals = LedgerTotals()
        for _title, ledger in self.system_ledgers()[0]:
            totals = totals + ledger.totals(now_ms, self.tz, hours)
        return totals

    def _publish_ledger(self, now_ms: float) -> None:
        if GROUP_LEDGER not in self.groups:
            return

        def r2(value: float | None) -> float | None:
            return js_round_to(value, 2) if value is not None else None

        for name, hours in WINDOW_HOURS.items():
            totals = self.ledger.totals(now_ms, self.tz, hours)
            self.values[f"cop_{name}"] = r2(totals.cop)
            self.attrs[f"cop_{name}"] = totals.attributes()
            if name == "7d" and GROUP_LEDGER_SPLIT in self.groups:
                self.values["space_heating_cop_7d"] = r2(totals.space_heating_cop)
                self.attrs["space_heating_cop_7d"] = {
                    "heat_kwh": js_round_to(totals.heat_sh, 3),
                    "electricity_kwh": js_round_to(totals.space_heating_electricity, 3),
                }
                self.values["dhw_cop_7d"] = r2(totals.hot_water_cop)
                self.attrs["dhw_cop_7d"] = {
                    "heat_kwh": js_round_to(totals.heat_dhw, 3),
                    "electricity_kwh": js_round_to(totals.hot_water_electricity, 3),
                }
        if GROUP_HEAT_PRODUCED in self.groups:
            self.values["heat_produced"] = js_round_to(self.ledger.heat_produced_kwh, 3)
        if GROUP_SYSTEM_COP not in self.groups:
            return
        included, excluded = self.system_ledgers()
        devices = [title for title, _ledger in included if title]
        for name, hours in WINDOW_HOURS.items():
            totals = LedgerTotals()
            extra = 0.0
            for title, ledger in included:
                part = ledger.totals(now_ms, self.tz, hours)
                totals = totals + part
                if not title:
                    extra = part.electricity
            self.values[f"system_cop_{name}"] = r2(totals.cop)
            self.attrs[f"system_cop_{name}"] = {
                **totals.attributes(),
                "extra_electricity_kwh": js_round_to(extra, 3),
                "devices": devices,
                "not_included": excluded,
            }

    def cold_minutes_last_day(self, now_ms: float) -> float | None:
        """Longest time a heated room was > 0.5 °C below target on the previous local day."""
        day = self.stats.get(local_date(now_ms, self.tz) - timedelta(days=1))
        return day.max_cold_minutes() if day is not None else None

    def _autotune_eligible(self) -> bool:
        """Space heating runs with the compressor allowed and no price shift (self-tuning)."""
        climate = self.profile.climate
        if climate is None or not self.coordinator.connected or self._defrosting():
            return False
        power, comp = mode_state(self.coordinator, climate.mode, climate.power_dp)
        if not power or comp is None or comp.space not in HEATING_SPACES:
            return False
        hub = self._hub()
        if hub is not None:
            if getattr(getattr(hub, "flow", None), "heat_off_by_hub", False):
                return False
            if any(state.price_adjust_c for state in hub.room_states if state.heated):
                return False
        return self.hub_input is None or not self.hub_input.price_shift_c

    # ---- COP

    def _cop_sources(self, now_ms: float) -> COPDataSources:
        """device.ts gatherDeviceDataSources + getExternalDeviceData (external wins)."""
        get = self.coordinator.get_value
        data = COPDataSources()
        power = _num(self.tracker.capabilities.get("measure_power"))
        if power is not None and power > 0:
            data.electrical_power = power
        flow = _num(get("water_flow"))
        if flow is not None and flow > 0:
            data.water_flow_rate = flow
        data.inlet_temperature = _num(get("inlet_temperature"))
        data.outlet_temperature = _num(get("outlet_temperature"))
        data.ambient_temperature = _num(get("ambient_temperature"))
        data.compressor_frequency = _num(get("compressor_frequency"))
        data.is_defrosting = self._defrosting()
        mode = self.coordinator.get_raw(2)
        data.system_mode = mode if isinstance(mode, str) else None
        external_power = _num(self.tracker.capabilities.get("adlar_external_power"))
        if external_power is not None and external_power > 0:
            data.electrical_power = external_power
        if (external_flow := self.fresh_external(SOURCE_FLOW, now_ms)) is not None:
            data.water_flow_rate = external_flow
        if (external_ambient := self.fresh_external(SOURCE_OUTDOOR, now_ms)) is not None:
            data.ambient_temperature = external_ambient
        return data

    @callback
    def _cop_tick(self, _now: datetime | None = None) -> None:
        now_ms = _now_ms()
        if self._scop_hour.hour_start is not None:
            self._flush_scop(now_ms)
        data = self._cop_sources(now_ms)
        s = self.settings
        config = COPCalculationConfig(
            force_method=s.get("cop_calculation_method") or "auto",
            custom_outlier_thresholds=(
                float(s.get("cop_min_threshold") or 0.5),
                float(s.get("cop_max_threshold") or 8.0),
            ),
            enable_outlier_detection=s.get("cop_outlier_detection_enabled") is not False,
        )
        result = calculate_cop(data, config)
        self.cop_diagnostic = describe_cop(
            result,
            now_ms,
            electrical_power=data.electrical_power,
            water_flow_rate=data.water_flow_rate,
            inlet_temperature=data.inlet_temperature,
            outlet_temperature=data.outlet_temperature,
        )
        if result.is_outlier and not self._last_outlier:
            self._fire_event(
                "cop_outlier_detected",
                {
                    "outlier_cop": js_round(result.cop * 100) / 100
                    if math.isfinite(result.cop)
                    else None,
                    "outlier_reason": result.outlier_reason or "Unknown reason",
                    "calculation_method": result.method,
                },
            )
        self._last_outlier = result.is_outlier
        self._set_cop_method(result)
        if result.cop > 0 and not result.is_outlier:
            rounded = js_round(result.cop * 100) / 100
            self.values["cop"] = rounded
            if (
                self._last_cop_value > 0
                and abs(rounded - self._last_cop_value) >= COP_CHANGE_THRESHOLD
            ):
                self._fire_event(
                    "cop_efficiency_changed",
                    {
                        "current_cop": rounded,
                        "previous_cop": self._last_cop_value,
                        "change": js_round((rounded - self._last_cop_value) * 100) / 100,
                        "calculation_method": result.method,
                        "confidence_level": result.confidence,
                    },
                )
            self._last_cop_value = rounded
            self._add_scop(result, data, now_ms)
            self._add_rolling(result, data, now_ms)
        elif result.is_outlier:
            self.values["cop"] = None
        else:
            self.values["cop"] = self.cop_diagnostic.accepted_cop
        self._notify()
        self._schedule_save()

    def _set_cop_method(self, result: COPResult) -> None:
        method = result.method if result.method in COP_METHOD_STATES else None
        self.values["cop_method"] = method
        self.attrs["cop_method"] = {
            "confidence": result.confidence,
            "outlier": result.is_outlier,
            "outlier_reason": result.outlier_reason,
            "diagnostic": self.cop_diagnostic.to_dict() if self.cop_diagnostic else None,
        }

    @staticmethod
    def _load_ratio(data: COPDataSources) -> float:
        """device.ts estimateLoadRatio."""
        freq = data.compressor_frequency
        if freq and freq > 0:
            base = min(freq / 120, 1.0)
            ambient = data.ambient_temperature
            if ambient is not None:
                adjust = 0.2 if ambient < 0 else 0.1 if ambient < 5 else 0.0
                return min(base + adjust, 1.0)
            return base
        return 0.5

    def _add_scop(self, result: COPResult, data: COPDataSources, now_ms: float) -> None:
        """Accumulate the result into the energy-weighted COP of the current clock hour."""
        power = (result.data_sources.get("electricalPower") or {}).get("value")
        self._store_scop_hour(
            self._scop_hour.add(
                now_ms,
                result.cop,
                _num(power) if power is not None else data.electrical_power,
                _SCOP_METHOD.get(result.method, result.method),
                data.ambient_temperature if data.ambient_temperature is not None else 10,
                self._load_ratio(data),
                result.confidence,
            ),
            now_ms,
        )

    def _flush_scop(self, now_ms: float) -> None:
        """Close the accumulated hour once it has ended (also without new COP results)."""
        self._store_scop_hour(self._scop_hour.flush(now_ms), now_ms)

    def _store_scop_hour(self, measurement: dict[str, Any] | None, now_ms: float) -> None:
        # the open hour is saved with the next history save / on stop (losing it is acceptable;
        # a delayed save per COP result would keep postponing the write)
        if measurement is None:
            return
        self.scop.add_cop_measurement(measurement, now_ms)
        self._schedule_history_save()
        self._publish_scop()

    def _add_rolling(self, result: COPResult, data: COPDataSources, now_ms: float) -> None:
        if not result.cop or result.cop <= 0 or not math.isfinite(result.cop):
            return
        running = bool(self.coordinator.compressor_running())
        # keep the runtime tracker and the idle detection current on every COP result
        runtime = self._runtime.minutes(running, now_ms)
        self._last_cop_point_time = now_ms
        if self._last_rolling_sample and now_ms - self._last_rolling_sample < ROLLING_COP_SAMPLE_MS:
            return
        self._last_rolling_sample = now_ms
        self._schedule_history_save()
        thermal = (result.calculation_details or {}).get("thermalOutput")
        self.rolling.add_data_point(
            COPDataPoint(
                timestamp=now_ms,
                cop=result.cop,
                method=result.method,
                confidence=result.confidence,
                electrical_power=data.electrical_power,
                thermal_output=thermal if isinstance(thermal, (int, float)) else None,
                ambient_temperature=data.ambient_temperature,
                compressor_runtime=runtime,
            ),
            now_ms,
        )
        if now_ms - self._last_rolling_update >= ROLLING_COP_UPDATE_MS:
            self._publish_rolling(now_ms)
            self._last_rolling_update = now_ms

    @callback
    def _idle_tick(self, _now: datetime | None = None) -> None:
        """device.ts handleIdlePeriodTracking: zero-COP points while the compressor idles."""
        now_ms = _now_ms()
        running = bool(self.coordinator.compressor_running())
        since = now_ms - self._last_cop_point_time if self._last_cop_point_time > 0 else 0
        if running or since <= IDLE_COP_AFTER_MS:
            return
        power = _num(self.tracker.capabilities.get("measure_power"))
        self.rolling.add_data_point(
            COPDataPoint(
                timestamp=now_ms,
                cop=0,
                method="idle_period",
                confidence="high",
                compressor_runtime=0,
                electrical_power=power if power and power < 500 else 50,
                is_idle_period=True,
            ),
            now_ms,
        )
        self._last_cop_point_time = now_ms
        self._publish_rolling(now_ms)
        self._notify()
        self._schedule_save()
        self._schedule_history_save()

    @callback
    def _scop_tick(self, _now: datetime | None = None) -> None:
        self._publish_scop()
        self._notify()

    # ---- adaptive control

    def _try_start_adaptive(self, *, raise_errors: bool) -> bool:
        assert self.controller is not None
        try:
            result = self.controller.start(
                _num(self.coordinator.get_value("target_temperature")),
                indoor_configured=self.indoor_temperature() is not None,
            )
        except ValueError as err:
            if raise_errors:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="adaptive_start_failed",
                    translation_placeholders={"error": str(err)},
                ) from err
            _LOGGER.info("Adaptive control not started yet: %s", err)
            return False
        self.adaptive_started = True
        self._apply_cycle_result(result)
        self._schedule_cycle(ADAPTIVE_FIRST_DELAY)
        return True

    @callback
    def _schedule_cycle(self, delay: float) -> None:
        """Run an extra adaptive cycle after ``delay`` seconds (replaces a pending one)."""
        if self._pending_cycle is not None:
            self._pending_cycle()
        self._pending_cycle = async_call_later(self.hass, delay, self._async_pending_cycle)

    async def _async_pending_cycle(self, _now: datetime) -> None:
        self._pending_cycle = None
        await self._async_adaptive_cycle()

    async def async_set_adaptive_enabled(self, enabled: bool) -> None:
        """Switch adaptive control on/off (switch entity); mirrors the option."""
        if self.controller is None:
            return
        if enabled and not self.adaptive_enabled:
            self._try_start_adaptive(raise_errors=True)
        elif not enabled and self.adaptive_enabled:
            self._apply_cycle_result(self.controller.stop())
            self.adaptive_started = False
        self.settings["adaptive_control_enabled"] = enabled
        self.controller.settings["adaptive_control_enabled"] = enabled
        self._write_options({"adaptive_control_enabled": enabled})
        self._notify()
        self._schedule_save()

    @callback
    def set_apply_setpoint(self, enabled: bool) -> None:
        """Switch writing the recommendation to the setpoint on/off."""
        self.apply_setpoint = enabled
        self._notify()
        self._schedule_save()

    @callback
    def set_desired_indoor(self, value: float) -> None:
        """Desired indoor temperature (target_temperature.indoor)."""
        self.desired_indoor = float(value)
        self._notify()
        self._schedule_save()

    def _forecast_advice(self, outdoor: float) -> tuple[dict[str, Any] | None, float | None]:
        if GROUP_FORECAST not in self.groups:
            return None, None
        advice = self.advisor.calculate_advice(outdoor, 6)
        return (
            advice.to_dict() if advice is not None else None,
            self.advisor.get_current_cop_correction_pct(),
        )

    def _building_inputs(self) -> BuildingInputs | None:
        if self.sampler is None:
            return None
        model = self.sampler.learner.get_model()
        return BuildingInputs(
            enabled=bool(self.settings.get("building_model_enabled")),
            confidence=model.confidence,
            tau=model.tau,
            sample_count=self.sampler.learner.sample_count,
            learned_c=model.C,
            learned_ua=model.UA,
        )

    def _solar_radiation(self, now: datetime) -> tuple[float, str]:
        s = self.settings
        power = self.external.get(SOURCE_SOLAR_POWER)
        radiation = self.external.get(SOURCE_SOLAR_RADIATION)
        return get_solar_radiation_with_priority(
            SolarInputs(
                solar_power_w=power.value if power else None,
                solar_power_ts=power.timestamp if power else None,
                solar_panel_wp=s.get("solar_panel_wp"),
                solar_panel_efficiency=s.get("solar_panel_efficiency"),
                radiation_w_m2=radiation.value if radiation else None,
                radiation_ts=radiation.timestamp if radiation else None,
                open_meteo_radiation=self.advisor.get_current_solar_radiation(),
                latitude=s.get("forecast_location_lat"),
                longitude=s.get("forecast_location_lon"),
            ),
            now,
        )

    def _cycle_inputs(self, now_ms: float) -> CycleInputs:
        get = self.coordinator.get_value
        now = datetime.fromtimestamp(now_ms / 1000, tz=UTC)
        indoor = self.indoor_temperature()
        outdoor_ext = self.external.get(SOURCE_OUTDOOR)
        outdoor = resolve_outdoor_temperature(
            now_ms=now_ms,
            flow_temp=outdoor_ext.value if outdoor_ext else None,
            flow_timestamp_ms=outdoor_ext.timestamp if outdoor_ext else None,
            location_user_set=is_location_user_set(
                self.settings.get("forecast_location_lat"),
                self.settings.get("forecast_location_lon"),
            ),
            sensor_temp=self.outdoor_with_fallback(now_ms),
            forecast_temp=self.advisor.get_temp_at(0),
        )
        building = self._building_inputs()
        thermal = None
        if self.sampler is not None and indoor is not None:
            radiation, _source = self._solar_radiation(now)
            thermal = calculate_thermal_adjustment(
                self.sampler.learner.get_model(),
                indoor,
                self.effective_desired_indoor,
                radiation,
                now,
                self.tz,
            )
        advice, correction = self._forecast_advice(outdoor)
        return CycleInputs(
            indoor_temp=indoor,
            current_setpoint=_num(get("target_temperature")),
            desired_indoor=self.effective_desired_indoor,
            outdoor_temp=outdoor,
            outlet_temp=_num(get("outlet_temperature")),
            indoor_staleness=self.indoor_staleness(now_ms),
            pause_reason=None,
            heat_pump_curve=None,
            cop=self.values.get("cop"),
            cop_daily=self.values.get("cop_daily"),
            compressor_freq=_num(get("compressor_frequency")),
            external_energy_daily=self.tracker.capabilities.get("adlar_external_energy_daily"),
            building=building,
            thermal_action=thermal,  # type: ignore[arg-type]
            forecast_wind_speed=self.advisor.get_current_wind_speed()
            if GROUP_FORECAST in self.groups
            else None,
            forecast_advice=advice,  # type: ignore[arg-type]
            forecast_cop_correction_pct=correction,
            hub_offset=self.hub_input.flow_offset if self.hub_input is not None else 0.0,
            price_shift_c=self.hub_input.price_shift_c if self.hub_input is not None else 0.0,
            autotune_eligible=self._autotune_eligible(),
            cold_minutes_last_day=self.cold_minutes_last_day(now_ms),
        )

    async def _async_adaptive_cycle(self, _now: datetime | None = None) -> None:
        """One 5-minute adaptive control cycle (TS executeControlCycle)."""
        if self.controller is None or not self.adaptive_enabled:
            return
        if not self.adaptive_started and not self._try_start_adaptive(raise_errors=False):
            return
        now_ms = _now_ms()
        if GROUP_FORECAST in self.groups and not self.advisor.has_fresh_forecast(now_ms):
            await self._async_update_forecast(now_ms)
        result = self.controller.run_cycle(self._cycle_inputs(now_ms), now_ms)
        self._apply_cycle_result(result)
        if GROUP_PRICE in self.groups:
            self._publish_prices(now_ms)
        if self.apply_setpoint:
            await self._async_apply_recommendation(result)
        self._notify()
        self._schedule_save()

    @callback
    def _apply_cycle_result(self, result: CycleResult) -> None:
        for capability, value in result.capability_writes:
            if capability == "cop_optimizer_diagnostics":
                self.attrs.setdefault("adaptive_diagnostics", {})["cop_optimizer"] = value
                continue
            key = CAPABILITY_TO_KEY.get(capability)
            if key is not None:
                self.values[key] = value
        if result.recommended_setpoint is not None:
            self.values["recommended_setpoint"] = result.recommended_setpoint
        if result.diagnostics is not None:
            skipped = result.diagnostics.get("cycleSkipped")
            self.values["adaptive_diagnostics"] = skipped or "active"
            attrs = self.attrs.setdefault("adaptive_diagnostics", {})
            attrs["diagnostics"] = result.diagnostics
        for event in result.events:
            self._fire_event(event.type, event.tokens)
        if result.settings_updates:
            # self-tuned heating curve: keep the options in step (like the fixed-curve prefill)
            self.settings.update(result.settings_updates)
            self._write_options(result.settings_updates)
        if self.controller is not None:
            self.attrs.setdefault("adaptive_diagnostics", {})["curve_autotune"] = (
                self.controller.autotune_status(_now_ms())
            )
        for key in result.notifications:
            persistent_notification.async_create(
                self.hass,
                core_text(key),
                title=self.entry.title,
                notification_id=f"{DOMAIN}_{self.entry.entry_id}_indoor_staleness",
            )

    async def _async_apply_recommendation(self, result: CycleResult) -> None:
        """Write the recommendation to the heat pump setpoint (opt-in switch)."""
        recommended = result.recommended_setpoint
        current = _num(self.coordinator.get_value("target_temperature"))
        if recommended is None or current is None:
            return
        defn = self.profile.find("target_temperature")
        target = recommended
        if defn is not None:
            if defn.min_value is not None:
                target = max(defn.min_value, target)
            if defn.max_value is not None:
                target = min(defn.max_value, target)
        target = float(js_round(target))
        if target == current:
            return
        _LOGGER.info(
            "%s: applying adaptive setpoint %s °C (was %s °C)", self.entry.title, target, current
        )
        try:
            await self.coordinator.async_write_values({"target_temperature": target})
        except HomeAssistantError as err:
            _LOGGER.warning("Applying the adaptive setpoint failed: %s", err)

    # ---- building model / insights

    def _sample_inputs(self, now_ms: float) -> SampleInputs:
        now = datetime.fromtimestamp(now_ms / 1000, tz=UTC)
        measurement = self.tracker.current_measurement
        radiation, source = self._solar_radiation(now)
        mode = self.coordinator.get_raw(2)
        return SampleInputs(
            enabled=bool(self.settings.get("building_model_enabled")),
            indoor_temp=self.indoor_temperature(),
            outdoor_temp=self.outdoor_with_fallback(now_ms),
            power_w=measurement.value if measurement is not None else None,
            cop=self.values.get("cop"),
            compressor_on=self.coordinator.compressor_running(),
            heating_mode=mode if isinstance(mode, str) else None,
            defrost_active=parse_bool(self.coordinator.get_raw(33)),
            indoor_staleness=self.indoor_staleness(now_ms),
            solar_radiation=radiation,
            solar_source=source,
        )

    @callback
    def _building_tick(self, _now: datetime | None = None) -> None:
        if self.sampler is None:
            return
        now_ms = _now_ms()
        result = self.sampler.collect(
            self._sample_inputs(now_ms), now_ms, self.settings, self.coordinator.get_raw(2)
        )
        self._fire_core_events(result.events)
        self._publish_building(now_ms)
        self._notify()
        self._schedule_save()

    def _insight_context(self, now_ms: float) -> InsightContext | None:
        if self.sampler is None:
            return None
        indoor = self.indoor_temperature()
        outdoor = self.outdoor_with_fallback(now_ms)
        return InsightContext(
            diagnostics=self.sampler.get_diagnostic_status(
                bool(self.settings.get("building_model_enabled")), indoor, outdoor
            ),
            model=self.sampler.learner.get_model(),
            pre_heat_model=self.sampler.get_pre_heat_model(now_ms),
            pre_heat_conditions=self.sampler.get_pre_heat_conditions(now_ms, outdoor),
            building_profile=self.settings.get("building_profile") or "average",
            language="nl" if (self.hass.config.language or "").startswith("nl") else "en",
            has_dynamic_pricing=self.controller.has_dynamic_pricing() if self.controller else False,
            indoor_temp=indoor,
            target_indoor_temp=self.effective_desired_indoor,
        )

    @callback
    def _insights_tick(self, _now: datetime | None = None) -> None:
        now_ms = _now_ms()
        ctx = self._insight_context(now_ms)
        if ctx is None:
            return
        self._fire_core_events(self.insights.evaluate(ctx, now_ms))
        self._publish_insights()
        self._notify()
        self._schedule_save()

    def force_insight_analysis(self) -> dict[str, Any]:
        """``force_insight_analysis`` action: evaluate now and fire the events."""
        now_ms = _now_ms()
        ctx = self._insight_context(now_ms)
        if ctx is None:
            raise ValueError("Building model not available")
        result = self.insights.force_insight_analysis(ctx, now_ms)
        self._fire_core_events(result.events)
        self._publish_insights()
        self._notify()
        self._schedule_save()
        return result.to_dict()

    def calculate_preheat(self, target_indoor: float, hour: int, minute: int) -> dict[str, Any]:
        """``calculate_preheat_time`` action (flow-card-manager-service)."""
        if self.sampler is None:
            raise ValueError("Building model service not available")
        now_ms = _now_ms()
        confidence = self.sampler.learner.get_model().confidence
        model = self.sampler.get_pre_heat_model(now_ms)
        tau = model.C / model.UA if model.UA else math.inf
        indoor = self.indoor_temperature()
        if indoor is None:
            raise ValueError("No indoor temperature available")
        delta = target_indoor - indoor
        if delta <= 0:
            return {
                "start_time": "Now",
                "duration_hours": 0,
                "suggested_setpoint_boost": 0,
                "confidence": confidence,
            }
        duration = estimate_pre_heat_duration(
            tau,
            indoor,
            target_indoor,
            self.sampler.get_pre_heat_conditions(now_ms, self.outdoor_with_fallback(now_ms)),
        )
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("Unable to calculate pre-heat time")
        now = dt_util.utcnow()
        target_time = next_local_time(hour, minute, self.tz, now)
        start = target_time - timedelta(hours=duration)
        start_text = "Now" if start <= now else format_hour_minute(start, self.tz)
        boost = min(3.0, max(1.0, delta * 0.5))
        return {
            "start_time": start_text,
            "duration_hours": float(f"{duration:.1f}"),
            "suggested_setpoint_boost": float(f"{boost:.1f}"),
            "confidence": confidence,
        }

    @callback
    def reset_building_model(self) -> None:
        """Reset button (TS ``reset_building_model`` setting)."""
        if self.sampler is None:
            return
        self.sampler.reset(self.settings)
        self._publish_building(_now_ms())
        self._notify()
        self._schedule_save()

    @callback
    def reset_external_energy(self, *, total: bool) -> None:
        """Reset the external energy total or daily counter (buttons)."""
        data = self.tracker.to_dict()
        if total:
            data["external_cumulative_energy_kwh"] = 0
            self.tracker.capabilities["adlar_external_energy_total"] = 0
        else:
            data["external_daily_consumption_kwh"] = 0
            self.tracker.capabilities["adlar_external_energy_daily"] = 0
        self.tracker.load_dict(data)
        self._publish_energy()
        self._notify()
        self._schedule_save()

    # ---- forecast / report

    async def _async_update_forecast(self, now_ms: float) -> None:
        forecast = await async_fetch_forecast(
            self.hass,
            self.settings.get("forecast_location_lat"),
            self.settings.get("forecast_location_lon"),
            self.advisor.forecast,
            now_ms,
        )
        self.advisor.set_forecast(forecast)

    async def _async_forecast_tick(self, _now: datetime | None = None) -> None:
        await self._async_update_forecast(_now_ms())
        self._schedule_save()

    def _report_capabilities(self) -> dict[str, Any]:
        get = self.coordinator.get_value
        caps: dict[str, Any] = {
            "measure_frequency.compressor_strength": get("compressor_frequency"),
            "measure_power": self.tracker.capabilities.get("measure_power"),
            "measure_temperature.around_temp": get("ambient_temperature"),
            "measure_temperature.temp_top": get("inlet_temperature"),
            "measure_temperature.temp_bottom": get("outlet_temperature"),
            "measure_temperature.venting_temp": get("discharge_temperature"),
            "measure_temperature.temp_current_f": get("high_pressure_temperature"),
            "measure_temperature.top_temp_f": get("low_pressure_temperature"),
            "measure_temperature.bottom_temp_f": get("condenser_temperature"),
            "measure_water": get("water_flow"),
            "adlar_state_compressor_state": self.coordinator.compressor_running(),
            "adlar_fault": str(self.coordinator.get_raw(15) or 0),
            "adlar_connection_status": "connected"
            if self.coordinator.connected
            else "disconnected",
            "adlar_external_energy_daily": self.tracker.capabilities.get(
                "adlar_external_energy_daily"
            ),
            "adlar_energy_cost_daily": self.tracker.capabilities.get("adlar_energy_cost_daily"),
        }
        if GROUP_COP in self.groups:
            caps["adlar_cop"] = self.values.get("cop")
            caps["adlar_cop_daily"] = self.values.get("cop_daily")
            caps["adlar_scop"] = self.values.get("scop")
        if GROUP_PRICE in self.groups:
            caps["adlar_energy_price_current"] = self.values.get("energy_price_current")
        if GROUP_BUILDING in self.groups and self.sampler is not None:
            model = self.sampler.learner.get_model()
            caps["adlar_building_tau"] = model.tau
            caps["adlar_building_ua"] = model.UA
            diagnostics = self.attrs.get("building_model_diagnostics")
            caps["building_model_diagnostics"] = json.dumps(diagnostics) if diagnostics else None
        return caps

    def generate_report(self) -> dict[str, Any]:
        """Generate the performance report and publish score + report."""
        report = generate_report(
            self._report_capabilities(),
            self.settings,
            language=(self.hass.config.language or "en")[:2],
            has_dynamic_pricing=self.controller.has_dynamic_pricing() if self.controller else False,
            now=dt_util.utcnow(),
        )
        self.last_report = report
        self.values["performance_score"] = report["overallScore"]
        self.attrs["performance_score"] = {
            "rating": report["rating"],
            "summary": report["summary"],
            "recommendations": report["recommendations"],
            "scores": report["scores"],
            "timestamp": report["timestamp"],
        }
        self._notify()
        return {
            "overall_score": report["overallScore"],
            "rating": report["rating"],
            "summary": report["summary"],
            "recommendations": "\n".join(report["recommendations"]),
            "report_json": json.dumps(report),
        }

    @callback
    def _performance_tick(self, _now: datetime | None = None) -> None:
        self.generate_report()

    @callback
    def _daily_report(self, _now: datetime) -> None:
        tokens = self.generate_report()
        self._fire_event("performance_report_ready", tokens)

    # ------------------------------------------------------------------ publishing

    def _publish_all(self, now_ms: float) -> None:
        self._publish_energy()
        self._publish_ledger(now_ms)
        if self.full:
            self._publish_defrost(now_ms)
            self._publish_rolling(now_ms)
            self._publish_scop()
            self._publish_building(now_ms)
            self._publish_insights()
            self._publish_prices(now_ms)
            if not self.settings.get("cop_calculation_enabled", True):
                self.values["cop_method"] = "disabled"
        else:
            self._publish_prices(now_ms)
        self._publish_hot_water_cop(now_ms)
        self._publish_cheap_hours(dt_util.utcnow())
        self._notify()

    def _publish_energy(self) -> None:
        caps = self.tracker.capabilities
        self.values["measured_power"] = caps.get("measure_power")
        self.attrs["measured_power"] = {
            "source": self.tracker.current_measurement.source
            if self.tracker.current_measurement
            else None
        }
        self.values["external_energy_total"] = round(self.tracker.external_cumulative_energy_kwh, 3)
        self.values["external_energy_daily"] = round(self.tracker.external_daily_consumption_kwh, 3)
        self.values["energy_cost_hourly"] = caps.get("adlar_energy_cost_hourly")
        self.values["energy_cost_daily"] = caps.get("adlar_energy_cost_daily")

    def _publish_hot_water_cop(self, now_ms: float) -> None:
        tracker = self.hot_water_cop
        if tracker is None:
            return
        last = tracker.last_cycle
        self.values["hot_water_cop_last_cycle"] = round(last.cop, 2) if last else None
        self.attrs["hot_water_cop_last_cycle"] = (
            {
                "heat_kwh": round(last.heat_kwh, 3),
                "electricity_kwh": round(last.electricity_kwh, 3),
                "temperature_rise": round(last.temperature_rise, 1),
                "duration_min": round(last.duration_min),
                "started_at": datetime.fromtimestamp(last.start_ms / 1000, tz=UTC).isoformat(),
                "ended_at": datetime.fromtimestamp(last.end_ms / 1000, tz=UTC).isoformat(),
                "tank_volume_l": tracker.tank_volume_l,
            }
            if last
            else {"tank_volume_l": tracker.tank_volume_l}
        )
        week = tracker.summary(now_ms)
        self.values["hot_water_cop_7d"] = round(week.cop, 2) if week else None
        last_outcome = tracker.last_outcome
        self.attrs["hot_water_cop_7d"] = {
            "cycles": week.cycles if week else 0,
            "heat_kwh": round(week.heat_kwh, 3) if week else 0.0,
            "electricity_kwh": round(week.electricity_kwh, 3) if week else 0.0,
            "last_rejected_reason": last_outcome.reason if last_outcome else None,
        }
        self.values["hot_water_heat_delivered"] = round(tracker.heat_delivered_kwh, 3)

    def _publish_defrost(self, now_ms: float) -> None:
        stats = self.defrost.get_stats(now_ms)
        self.values["defrost_count_24h"] = stats["count"]
        self.values["defrost_minutes_24h"] = stats["minutes"]

    def _publish_rolling(self, now_ms: float) -> None:
        daily = self.rolling.get_daily_cop_with_idle_awareness(
            now_ms
        ) or self.rolling.get_daily_cop(now_ms)
        self.values["cop_daily"] = daily.average_cop if daily else None
        if daily:
            self.attrs["cop_daily"] = {
                "data_points": daily.data_points,
                "confidence": daily.confidence_level,
            }
        weekly = self.rolling.get_weekly_cop(now_ms)
        if weekly:
            self.values["cop_weekly"] = weekly.average_cop
        monthly = self.rolling.get_monthly_cop(now_ms)
        if monthly:
            self.values["cop_monthly"] = monthly.average_cop
        trend = self.rolling.get_trend_analysis(now_ms, 24)
        if trend:
            self.values["cop_trend"] = trend["trendKey"]
            self.attrs["cop_trend"] = {"trend": trend["trend"], "strength": trend["strength"]}

    def _publish_scop(self) -> None:
        result = self.scop.calculate_scop()
        if result:
            self.values["scop"] = js_round(result["scop"] * 10) / 10
            self.values["scop_quality"] = result["dataQuality"]
            self.attrs["scop"] = {
                "confidence": result.get("confidence"),
                "seasonal_coverage": result.get("seasonalCoverage"),
            }
        else:
            self.values["scop_quality"] = "7+ days of data needed"

    def _publish_building(self, now_ms: float) -> None:
        if self.sampler is None:
            return
        model = self.sampler.learner.get_model()
        self.values["building_thermal_mass"] = round(model.C, 2)
        self.values["building_heat_loss"] = round(model.UA, 3)
        self.values["building_time_constant"] = round(model.tau, 1)
        self.values["building_solar_gain"] = round(model.g, 3)
        self.values["building_internal_gains"] = round(model.p_int, 2)
        self.values["building_emitter_delay"] = round(self.sampler.emitter.get_delay_minutes(), 0)
        self.values["building_confidence"] = round(model.confidence, 1)
        status = self.sampler.get_diagnostic_status(
            bool(self.settings.get("building_model_enabled")),
            self.indoor_temperature(),
            self.outdoor_with_fallback(now_ms),
        )
        min_conf = self.settings.get("insights_min_confidence") or 70
        diagnostics = self.sampler.get_diagnostics(status, min_conf, now_ms)
        self.values["building_model_diagnostics"] = diagnostics["status"]
        self.attrs["building_model_diagnostics"] = diagnostics
        if self.advisor is not None:
            self.advisor.building_tau = model.tau

    def _publish_insights(self) -> None:
        texts = self.insights.get_category_texts()
        self.values["building_insight_insulation"] = texts.get("insulation_performance") or None
        self.values["building_insight_preheating"] = texts.get("pre_heating") or None
        self.values["building_insight_thermal_storage"] = texts.get("thermal_storage") or None
        self.values["building_insight_profile"] = texts.get("profile_mismatch") or None
        diagnostics = self.insights.get_diagnostics()
        self.values["building_insights_diagnostics"] = len(diagnostics["active_insights"])
        self.attrs["building_insights_diagnostics"] = diagnostics

    def _publish_prices(self, now_ms: float) -> None:
        """Port of updateEnergyPriceCapabilities (also outside the control cycle)."""
        po = self.price_optimizer
        current = po.get_current_price(now_ms)
        if not current:
            return
        effective_now = po.get_effective_price(now_ms)
        effective_next = po.get_effective_price(now_ms + 3_600_000)
        self.values["energy_price_current"] = js_round(effective_now * 10000) / 10000
        self.values["energy_price_category"] = current.get("category")
        if effective_next > 0:
            self.values["energy_price_next"] = js_round(effective_next * 10000) / 10000
        if not self.full:
            return
        if forecast_4h := po.get_average_price(now_ms, 4):
            self.values["price_forecast_4h"] = js_round(forecast_4h["price"] * 10000) / 10000
        if forecast_24h := po.get_average_price(now_ms, 24):
            self.values["price_forecast_24h"] = js_round(forecast_24h["price"] * 10000) / 10000
        block_hours = self.settings.get("adaptive_price_block_hours") or 4
        block = po.find_cheapest_block(block_hours)
        if block:
            start = datetime.fromtimestamp(block["startTime"] / 1000, tz=UTC)
            end = datetime.fromtimestamp(block["endTime"] / 1000, tz=UTC)
            self.values["cheapest_block_start"] = start
            self.attrs["cheapest_block_start"] = {
                "end": end.isoformat(),
                "average_price": js_round(block["avgPrice"] * 10000) / 10000,
                "hours": block["totalHours"],
                "range": f"{format_hour_minute(start, self.tz)}-{format_hour_minute(end, self.tz)}",
            }
        else:
            self.values["cheapest_block_start"] = None
        self.values["price_savings_potential"] = (
            js_round(self._daily_savings_potential() * 100) / 100
        )

    def _daily_savings_potential(self) -> float:
        """Port of calculateDailySavingsPotential."""
        stats = self.price_optimizer.get_price_statistics()
        if not stats or stats["sampleSize"] < 6:
            return 0
        daily_kwh = _num(self.tracker.capabilities.get("adlar_external_energy_daily")) or 0
        if daily_kwh == 0:
            return 0
        always_on = daily_kwh * stats["avg"]
        shiftable = daily_kwh * 0.20
        optimized = (daily_kwh - shiftable) * stats["avg"] + shiftable * stats["avg"] * 0.7
        savings = always_on - optimized
        if savings < 0 or savings > always_on * 0.50:
            return 0
        return savings

    # ------------------------------------------------------------------ diagnostics

    def diagnostics(self) -> dict[str, Any]:
        """Summary of the smart state for config-entry diagnostics."""
        now_ms = _now_ms()
        return {
            "profile_full": self.full,
            "groups": sorted(self.groups),
            "adaptive_enabled": self.adaptive_enabled,
            "adaptive_started": self.adaptive_started,
            "apply_setpoint": self.apply_setpoint,
            "desired_indoor": self.desired_indoor,
            "hub_input": {
                "indoor_temperature": self.hub_input.indoor_temperature,
                "desired_indoor": self.hub_input.desired_indoor,
                "flow_offset": self.hub_input.flow_offset,
                "price_shift_c": self.hub_input.price_shift_c,
            }
            if self.hub_input is not None
            else None,
            "sources": dict.fromkeys(self.sources.entities, "configured"),
            "external": {
                kind: {"value": v.value, "age_s": round((now_ms - v.timestamp) / 1000)}
                for kind, v in self.external.items()
            },
            "indoor_staleness": self.indoor_staleness(now_ms),
            "values": {
                k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in self.values.items()
            },
            "energy_store": self.tracker.to_dict(),
            "price_hours": len(self.price_optimizer.get_price_data()),
            "rolling_cop_points": self.rolling.total_points,
            "cop_diagnostic": self.cop_diagnostic.to_dict() if self.cop_diagnostic else None,
            "adaptive_state": self.controller.state.to_dict() if self.controller else None,
            "curve_autotune": self.controller.autotune_status(now_ms) if self.controller else None,
            "stats_days": len(self.stats.days),
            "ledger": self.ledger.summary(now_ms, self.tz),
            "system_cop": {
                "devices": [title or "extra power" for title, _l in self.system_ledgers()[0]],
                "windows": {
                    name: self.system_totals(now_ms, hours).summary()
                    for name, hours in WINDOW_HOURS.items()
                },
            }
            if GROUP_SYSTEM_COP in self.groups
            else None,
            "report_last_sent_ms": self.report_last_sent_ms,
            "building_samples": self.sampler.learner.sample_count if self.sampler else None,
            "forecast_received_at": self.advisor.forecast.received_at
            if self.advisor.forecast
            else None,
            "performance_score": self.values.get("performance_score"),
            "hot_water_cop": {
                "state": self.hot_water_cop.state,
                "tank_volume_l": self.hot_water_cop.tank_volume_l,
                "accepted_cycles_30d": len(self.hot_water_cop.cycles),
                "rejected": dict(self.hot_water_cop.rejected),
                "last_rejected_reason": self.hot_water_cop.last_outcome.reason
                if self.hot_water_cop.last_outcome
                else None,
            }
            if self.hot_water_cop is not None
            else None,
        }
