"""Port of lib/tuya/services/adaptive-control-service.ts (the adaptive control cycle).

:class:`AdaptiveController` is a pure version of ``AdaptiveControlService.executeControlCycle``:
everything the TS service read from the Homey device (capabilities, store, other services) is an
explicit :class:`CycleInputs` field, and everything it wrote (capabilities, flow triggers,
notifications, the diagnostics JSON) is returned in a :class:`CycleResult`. Event ``type`` values
are the Homey trigger ids; tokens keep the Homey token names.

Settings are read live from :attr:`AdaptiveController.settings` (Homey setting keys), exactly like
``device.getSetting()`` in TS; :meth:`AdaptiveController.apply_settings` ports the side effects of
``onSettings``.

Deviations from the TS service:
- The outdoor temperature is chosen upstream (:func:`resolve_outdoor_temperature`, same priority
  logic) and passed in once per cycle; TS evaluated the same logic up to three times per cycle.
- The building model is an input (:class:`BuildingInputs` + ``thermal_action``); ``building=None``
  behaves like the TS path where ``getDiagnosticStatus`` throws (no thermal, forecast or wind step).
- Forecast advice is an input (computed by the forecast module upstream).
- Not ported: the v2.13.0 accumulator migration and other Homey store migrations, timers.
- REPLICATED on purpose: the positional manual-mode coast oscillation (ADR-065 D6, PORT_SPEC #10).
- Added (0.6.0, no TS original): ``CycleInputs.hub_offset``, the heating hub's valve-led flow
  adjustment (°C, cumulative). It is an additive component like the wind correction: positional
  control adds the offset itself to the final adjustment (it is relative to the basis), classic
  control adds the change of the offset since the previous cycle (its accumulator is relative to
  the current setpoint, so adding the full offset every cycle would compound). 0 = TS behaviour.
- Added (0.10.0, no TS original): the self-tuning app curve (:mod:`.curve_autotune`). In the
  positional modes with the app curve as basis, every cycle with ``CycleInputs.autotune_eligible``
  (set by the caller: heating with the compressor allowed, no defrost / DHW, no hub price
  adjustment), no coast, no price/COP room-target shift and no hub flow offset records the
  integral and the outdoor temperature. The first cycle of a new local day evaluates the buffer
  when ``adaptive_curve_autotune`` is on; a change is returned in
  ``CycleResult.settings_updates`` (the caller writes it to the options), the integral is shifted
  by the curve change (bumpless) and event ``heating_curve_tuned`` is returned. The curve is
  never lowered when ``CycleInputs.cold_minutes_last_day`` exceeds an hour (comfort guard).
  Changing the curve, the curve source or the control mode by hand clears the recorded samples.
- Added (0.12.0, no TS original): ``CycleInputs.price_shift_c``, the heating hub's price
  adjustment of the room target (load shifting into cheap hours; already part of
  ``desired_indoor``). Positional modes only, when ``|price_shift_c| >= 0.05``: it is treated as
  a room-target shift like the price optimizer's own one: the basis gets the feed-forward
  ``basis_feedforward`` ((1 + curve slope) · shift) at once, P acts on the full error and the
  integral is held (hold reason ``"price_shift"``) so the temporary target does not wind it up.
  With the price optimizer enabled as well, the larger shift by magnitude is used, never the sum
  (``combine_target_shifts``: the hub shift is taken out of ``desired_indoor`` and the combined
  shift added). Such cycles are not recorded for the self-tuning curve. Classic mode and
  ``price_shift_c == 0`` behave exactly as before.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, tzinfo
import logging
import math
from typing import Any, TypedDict

from ..building.indoor_staleness import INDOOR_UNCHANGED_STALE_HOURS, SKIP_REASON_INDOOR_UNCHANGED
from ..cop.cop_optimizer import COPOptimizer
from ..util.jscompat import (
    iso_from_ms,
    js_fixed_number,
    js_max,
    js_min,
    js_number_str,
    js_or_zero,
    js_round,
    js_to_fixed,
)
from ..util.time_format import epoch_ms, format_hour_minute, from_epoch_ms, start_of_local_day
from .curve_autotune import CurveAutotune
from .defrost_learner import DefrostLearner
from .heating_controller import ControllerAction, HeatingController
from .positional_pi import (
    APP_CURVE_DEFAULTS,
    POSITIONAL_DEFAULTS,
    AppCurve,
    ControlParams,
    CurveBasis,
    PositionalPIController,
    basis_feedforward,
    combine_target_shifts,
    curve_preset_for,
    fixed_curve_for,
    limit_target_shift,
    resolve_basis,
    resolve_control_params,
    room_target_shift,
    round_recommendation,
)
from .price_optimizer import EnergyPriceOptimizer
from .settings import (
    resolve_cop_min_acceptable,
    resolve_cop_optimizer_settings,
    resolve_cop_strategy,
    resolve_cop_target,
    resolve_max_pre_heat_offset,
    resolve_max_setpoint,
    resolve_pi_controller_settings,
)
from .weighted_decision import (
    CoastAction,
    CombinedAction,
    ConfidenceMetrics,
    ThermalAction,
    WeightedDecisionMaker,
)
from .wind_correction import WindCorrection

_LOGGER = logging.getLogger(__name__)

# Constants of AdaptiveControlService / DeviceConstants
ADAPTIVE_MAX_SETPOINT = 65.0
CONTROL_INTERVAL_MS = 5 * 60 * 1000
TREND_WINDOW_SIZE = 3
OUTLET_TREND_WINDOW_SIZE = 4
COAST_MAX_CYCLES = 24
COAST_STEP_LIMIT = -1.5
STALE_COAST_ADJ_THRESHOLD = 0.5
ACCUMULATOR_CLAMP = 2.0
HOUR_MS = 3_600_000
OUTDOOR_FLOW_TTL_MS = 1 * 60 * 60 * 1000

# C (kWh/degC) and UA (kW/degC) of BUILDING_PROFILES in lib/shared/adaptive/building-model-learner.ts
BUILDING_PROFILE_CU: dict[str, tuple[float, float]] = {
    "light": (7, 0.35),
    "average": (15, 0.3),
    "heavy": (20, 0.25),
    "passive": (30, 0.05),
}

DEFAULT_PRIORITIES = {"comfort": 0.60, "efficiency": 0.25, "cost": 0.15, "thermal": 0.20}

# self-tuning curve (0.10.0): never lower the curve after a day with a room this long too cold
AUTOTUNE_COMFORT_GUARD_MIN = 60.0
AUTOTUNE_SHIFT_EPSILON = 0.01  # °C: a room-target shift below this counts as none
HUB_PRICE_SHIFT_MIN_C = 0.05  # °C: smaller hub price shifts are ignored (0.12.0)


class ForecastAdvice(TypedDict):
    """Weather-forecast advice passed into a control cycle."""

    delayHours: float
    currentCop: float
    expectedCop: float
    adviceText: str


def resolve_outdoor_temperature(
    *,
    now_ms: float,
    flow_temp: float | None,
    flow_timestamp_ms: float | None,
    location_user_set: bool,
    sensor_temp: float | None,
    forecast_temp: float | None,
    ttl_ms: float = OUTDOOR_FLOW_TTL_MS,
) -> float:
    """Outdoor temperature for adaptive control (TS ``getEffectiveOutdoorTemp``).

    1. A received value (flow card / source entity) younger than ``ttl_ms`` and within -50..60.
    2. Without a user-set forecast location: the heat pump's own sensor (R21).
    3. The forecast (Open-Meteo) for the current hour.
    4. The heat pump's sensor, else 0.
    """
    if (
        flow_timestamp_ms is not None
        and (now_ms - flow_timestamp_ms) < ttl_ms
        and flow_temp is not None
        and -50 < flow_temp < 60
    ):
        return flow_temp
    if not location_user_set and sensor_temp is not None:
        return sensor_temp
    if forecast_temp is not None:
        return forecast_temp
    return js_or_zero(sensor_temp)


@dataclass(slots=True)
class BuildingInputs:
    """Building model status (TS ``getDiagnosticStatus`` + ``getLearner().getModel()``)."""

    enabled: bool
    confidence: float  # 0-100
    tau: float
    sample_count: int
    learned_c: float
    learned_ua: float


@dataclass(slots=True)
class CycleInputs:
    """Everything one control cycle reads (device capabilities and other services)."""

    indoor_temp: float | None
    current_setpoint: float | None  # DPS 4 (target_temperature)
    desired_indoor: float | None  # target_temperature.indoor
    outdoor_temp: float  # from resolve_outdoor_temperature()
    outlet_temp: float | None = None  # measure_temperature.temp_bottom
    indoor_staleness: str = "fresh"  # 'fresh' | 'warn' | 'stale'
    pause_reason: str | None = None  # 'defrost' | 'dhw' | None
    heat_pump_curve: float | None = None  # heat pump's own curve at outdoor_temp
    cop: float | None = 0  # adlar_cop
    cop_daily: float | None = 0  # adlar_cop_daily
    compressor_freq: float | None = 0  # measure_frequency.compressor_strength
    external_energy_daily: float | None = 0  # adlar_external_energy_daily (kWh)
    building: BuildingInputs | None = None
    thermal_action: ThermalAction | None = None  # building model calculateThermalAdjustment()
    forecast_wind_speed: float | None = None  # Open-Meteo fallback for wind correction
    forecast_advice: ForecastAdvice | None = None
    forecast_cop_correction_pct: float | None = None
    hub_offset: float = 0.0  # heating hub flow adjustment (°C, cumulative; 0.6.0 addition)
    # self-tuning curve (0.10.0): the caller's conditions for recording the integral, and the
    # longest time (min) a heated room was > 0.5 °C below target on the last completed day
    autotune_eligible: bool = False
    cold_minutes_last_day: float | None = None
    # heating hub price adjustment of the room target (°C, included in desired_indoor; 0.12.0)
    price_shift_c: float = 0.0


@dataclass(slots=True)
class AdaptiveEvent:
    """A discrete event (``type`` = Homey trigger id)."""

    type: str
    tokens: dict[str, Any]
    state: dict[str, Any] | None = None


@dataclass(slots=True)
class CycleResult:
    """Outputs of one control cycle."""

    skipped_reason: str | None = None
    recommended_setpoint: float | None = None
    simulated_target: float | None = None  # value written to adlar_simulated_target, if written
    diagnostics: dict[str, Any] | None = None  # adaptive_control_diagnostics, if written
    capability_writes: list[tuple[str, Any]] = field(default_factory=list)
    events: list[AdaptiveEvent] = field(default_factory=list)
    notifications: list[str] = field(default_factory=list)  # translation keys
    settings_updates: dict[str, Any] = field(default_factory=dict)  # options to write (0.10.0)

    @property
    def capability_values(self) -> dict[str, Any]:
        """Last written value per capability (price/forecast/simulated target, ...)."""
        return dict(self.capability_writes)


# Fields that the TS service persists in the device store (restored after a restart).
_PERSISTED_FIELDS = frozenset(
    {
        "accumulated_adjustment",
        "flat_basis",
        "last_control_mode",
        "curve_user_set",
        "last_dps4",
        "stored_indoor_staleness",
        "last_hub_offset",  # 0.6.0 addition: the hub offset is persisted too
    }
)


@dataclass(slots=True)
class AdaptiveState:
    """Mutable state of the adaptive control service."""

    accumulated_adjustment: float = 0
    flat_basis: float | None = None
    last_control_mode: str | None = None
    curve_user_set: bool = False
    last_dps4: float | None = None
    stored_indoor_staleness: str | None = None
    # runtime state (not persisted by TS)
    last_indoor_staleness: str | None = None
    last_observed_setpoint: float | None = None
    last_skip_reason: str | None = None
    last_recommended_temp: float | None = None
    last_raw_recommendation: float | None = None
    last_positional_step: dict[str, Any] | None = None
    last_basis: dict[str, Any] | None = None
    last_target_shift: float = 0
    last_feedforward: float = 0
    coast_active: bool = False
    cooldown_cycle_count: int = 0
    coast_cycle_count: int = 0
    consecutive_watchdog_exits: int = 0
    indoor_temp_history: list[float] = field(default_factory=list)
    outlet_temp_history: list[float] = field(default_factory=list)
    last_price_category: str | None = None
    last_daily_cost_check: float = 0
    daily_cost_threshold_triggered: bool = False
    last_cheapest_block_start: float = 0
    last_expensive_block_warning: float = 0
    last_price_trend: str | None = None
    last_forecast_advice_signature: str | None = None
    simulated_target_temp: float | None = None
    last_control_cycle_time: float = 0
    last_hub_offset: float = 0  # hub offset already handed to the classic accumulator
    last_hub_price_shift: float = 0  # hub price shift of the last positional cycle (0.12.0)

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form."""
        return asdict(self)

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any] | None, *, restore_runtime: bool = False
    ) -> AdaptiveState:
        """Restore; by default only what TS keeps across restarts (runtime state starts fresh)."""
        state = cls()
        if not data:
            return state
        names = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key in names and (restore_runtime or key in _PERSISTED_FIELDS):
                setattr(state, key, value)
        if state.last_control_mode not in ("positional", "classic"):
            state.last_control_mode = None
        if not isinstance(state.flat_basis, int | float) or isinstance(state.flat_basis, bool):
            state.flat_basis = None
        if not isinstance(state.accumulated_adjustment, int | float):
            state.accumulated_adjustment = 0
        if not isinstance(state.last_hub_offset, int | float) or isinstance(
            state.last_hub_offset, bool
        ):
            state.last_hub_offset = 0
        return state


class AdaptiveController:
    """Pure adaptive control orchestrator (heating PI, positional PI, price/COP/wind, coast)."""

    def __init__(self, settings: Mapping[str, Any], *, now_ms: float, tz: tzinfo = UTC) -> None:
        """Create the cycle with the given settings."""
        self.settings: dict[str, Any] = dict(settings)
        self.tz = tz
        self.state = AdaptiveState()
        self._writes: list[tuple[str, Any]] | None = None

        pi = resolve_pi_controller_settings(self.settings.get)
        self.heating_controller = HeatingController(pi["Kp"], pi["Ki"], pi["deadband"])
        self.positional_pi = PositionalPIController(
            POSITIONAL_DEFAULTS["kp"], POSITIONAL_DEFAULTS["tiHours"]
        )
        self.price_optimizer = EnergyPriceOptimizer(
            {
                "thresholds": {"veryLow": 0.04, "low": 0.06, "normal": 0.10, "high": 0.12},
                "maxPreHeatOffset": resolve_max_pre_heat_offset(
                    self.settings.get("price_max_preheat_offset")
                ),
                "maxReduceOffset": -1.0,
                "lookAheadHours": 4,
            },
            now_ms=now_ms,
            tz=tz,
        )
        cop_settings = resolve_cop_optimizer_settings(self.settings.get)
        self.cop_optimizer = COPOptimizer(
            {
                **cop_settings,
                "minSupplyTemp": self._get_min_setpoint(),
                "maxSupplyTemp": js_min(55, self._get_max_setpoint()),
                "historySize": 1000,
            },
            on_diagnostics_update=lambda payload: self._write("cop_optimizer_diagnostics", payload),
        )
        self.decision_maker = WeightedDecisionMaker(DEFAULT_PRIORITIES)
        self.wind = WindCorrection()
        self.defrost_learner = DefrostLearner()
        self.autotune = CurveAutotune()

    # ================================================================== persistence
    def to_dict(self) -> dict[str, Any]:
        """All learned/persistent state, JSON-serialisable."""
        return {
            "state": self.state.to_dict(),
            "pi_history": self.heating_controller.get_error_history(),
            "positional_integral": self.positional_pi.get_integral(),
            "cop_optimizer": self.cop_optimizer.get_state(),
            "price_optimizer": self.price_optimizer.to_dict(),
            "wind": self.wind.to_dict(),
            "defrost_learner": self.defrost_learner.get_state(),
            "curve_autotune": self.autotune.to_dict(),
        }

    def restore(
        self, data: Mapping[str, Any] | None, *, now_ms: float, restore_runtime: bool = False
    ) -> None:
        """Restore from :meth:`to_dict` output (TS ``initialize`` restore steps)."""
        if not data:
            return
        self.state = AdaptiveState.from_dict(data.get("state"), restore_runtime=restore_runtime)
        history = data.get("pi_history")
        if isinstance(history, list) and history:
            self.heating_controller.restore_history(history)
        integral = data.get("positional_integral")
        if isinstance(integral, int | float) and not isinstance(integral, bool):
            self.positional_pi.restore_integral(integral)
        if data.get("cop_optimizer"):
            self.cop_optimizer.restore_state(data["cop_optimizer"])
        price = data.get("price_optimizer")
        if price:
            self.price_optimizer.restore_state(price, now_ms=now_ms)
            if price.get("thresholdMode"):
                self.price_optimizer.set_threshold_mode(price["thresholdMode"])
        if data.get("wind"):
            self.wind = WindCorrection.from_dict(data["wind"])
        if data.get("defrost_learner"):
            self.defrost_learner.restore_state(data["defrost_learner"])
        self.autotune = CurveAutotune.from_dict(data.get("curve_autotune"))

    # ================================================================== settings
    def _setting(self, key: str, default: Any) -> Any:
        """``getSetting(key) ?? default``."""
        value = self.settings.get(key)
        return default if value is None else value

    def _setting_or(self, key: str, default: Any) -> Any:
        """``getSetting(key) || default``."""
        value = self.settings.get(key)
        return value if value else default

    def load_price_settings(self) -> None:
        """Port of ``loadPriceSettings`` (call at start-up)."""
        po = self.price_optimizer
        po.set_price_mode(self._setting("price_calculation_mode", "all_in"))
        po.set_threshold_mode(
            "auto" if self.settings.get("price_threshold_mode") == "auto" else "fixed"
        )
        po.set_financial_components(
            {
                "storageFee": self._setting("supplier_fee_inc_vat", 0.0182),
                "energyTax": self._setting("electricity_tax_inc_vat", 0.11085),
                "vatPercentage": self._setting("vat_percentage", 21),
            }
        )
        po.set_thresholds(
            {
                "veryLow": self._setting("price_threshold_very_low", 0.04),
                "low": self._setting("price_threshold_low", 0.06),
                "normal": self._setting("price_threshold_normal", 0.10),
                "high": self._setting("price_threshold_high", 0.12),
            }
        )

    def load_priority_settings(self, settings: Mapping[str, Any] | None = None) -> None:
        """Port of ``loadPrioritySettings`` (percent settings, all-zero -> defaults)."""
        source = settings if settings is not None else self.settings

        def pct(key: str, default: float) -> float:
            value = source.get(key)
            return default if value is None else value

        comfort = pct("priority_comfort", 60)
        efficiency = pct("priority_efficiency", 25)
        cost = pct("priority_cost", 15)
        thermal = pct("priority_thermal", 20)
        if comfort == 0 and efficiency == 0 and cost == 0 and thermal == 0:
            self.decision_maker.set_priorities(DEFAULT_PRIORITIES)
            return
        self.decision_maker.set_priorities(
            {
                "comfort": comfort / 100,
                "efficiency": efficiency / 100,
                "cost": cost / 100,
                "thermal": thermal / 100,
            }
        )

    def apply_settings(
        self, new_settings: Mapping[str, Any], changed_keys: list[str] | set[str]
    ) -> dict[str, Any]:
        """Port of the adaptive parts of ``onSettings``.

        Returns settings that should be written back (app curve prefill / fixed curve); the caller
        applies them. Start/stop of the control loop is handled by the caller.
        """
        changed = set(changed_keys)
        updates: dict[str, Any] = {}

        if "enable_weather_forecast" in changed and not new_settings.get("enable_weather_forecast"):
            self.state.last_forecast_advice_signature = None
        if changed & {
            "priority_comfort",
            "priority_efficiency",
            "priority_cost",
            "priority_thermal",
        }:
            self.load_priority_settings(new_settings)
        if changed & {"adaptive_pi_kp", "adaptive_pi_ki", "adaptive_pi_deadband"}:
            pi = resolve_pi_controller_settings(new_settings.get)
            self.heating_controller.update_parameters(pi["Kp"], pi["Ki"], pi["deadband"])
        if "adaptive_min_setpoint" in changed:
            value = new_settings.get("adaptive_min_setpoint")
            self.cop_optimizer.update_min_supply_temp(18 if value is None else value)
        if "adaptive_max_setpoint" in changed:
            max_setpoint = resolve_max_setpoint(
                new_settings.get("adaptive_max_setpoint"), ADAPTIVE_MAX_SETPOINT
            )
            self.cop_optimizer.update_max_supply_temp(js_min(55, max_setpoint))
        if "price_calculation_mode" in changed:
            self.price_optimizer.set_price_mode(
                new_settings.get("price_calculation_mode") or "all_in"
            )
        if "price_threshold_mode" in changed:
            self.price_optimizer.set_threshold_mode(
                "auto" if new_settings.get("price_threshold_mode") == "auto" else "fixed"
            )
        if changed & {"supplier_fee_inc_vat", "electricity_tax_inc_vat", "vat_percentage"}:
            components = {
                "storageFee": new_settings.get("supplier_fee_inc_vat"),
                "energyTax": new_settings.get("electricity_tax_inc_vat"),
                "vatPercentage": new_settings.get("vat_percentage"),
            }
            self.price_optimizer.set_financial_components(
                {k: v for k, v in components.items() if v is not None}
            )
        if changed & {
            "price_threshold_very_low",
            "price_threshold_low",
            "price_threshold_normal",
            "price_threshold_high",
        }:

            def th(key: str, default: float) -> float:
                value = new_settings.get(key)
                return default if value is None else value

            self.price_optimizer.set_thresholds(
                {
                    "veryLow": th("price_threshold_very_low", 0.04),
                    "low": th("price_threshold_low", 0.06),
                    "normal": th("price_threshold_normal", 0.10),
                    "high": th("price_threshold_high", 0.12),
                }
            )
        if "cop_min_acceptable" in changed:
            self.cop_optimizer.update_min_acceptable_cop(
                resolve_cop_min_acceptable(new_settings.get("cop_min_acceptable"))
            )
        if "cop_target" in changed:
            self.cop_optimizer.update_target_cop(resolve_cop_target(new_settings.get("cop_target")))
        if "cop_strategy" in changed:
            self.cop_optimizer.update_strategy(
                resolve_cop_strategy(new_settings.get("cop_strategy"))
            )
        if "price_max_preheat_offset" in changed:
            self.price_optimizer.set_max_pre_heat_offset(
                resolve_max_pre_heat_offset(new_settings.get("price_max_preheat_offset"))
            )

        fixed_curve = (
            fixed_curve_for(new_settings.get("adaptive_curve_fixed"))
            if "adaptive_curve_fixed" in changed
            else None
        )
        if changed & {
            "adaptive_curve_fixed",
            "adaptive_curve_at_minus15",
            "adaptive_curve_at_plus15",
            "adaptive_curve_source",
            "adaptive_control_mode",
        }:
            self.autotune.reset_samples()  # recorded deviations belong to the old curve
        if fixed_curve:
            self.state.curve_user_set = True
            updates = {
                "adaptive_curve_at_minus15": fixed_curve["atMinus15"],
                "adaptive_curve_at_plus15": fixed_curve["atPlus15"],
                "adaptive_curve_fixed": "none",
            }
        elif changed & {"adaptive_curve_at_minus15", "adaptive_curve_at_plus15"}:
            self.state.curve_user_set = True
        elif "adaptive_control_mode" in changed and not self.state.curve_user_set:
            preset = curve_preset_for(new_settings.get("adaptive_control_mode"))
            if preset:
                updates = {
                    "adaptive_curve_at_minus15": preset["atMinus15"],
                    "adaptive_curve_at_plus15": preset["atPlus15"],
                }

        self.settings = {**self.settings, **dict(new_settings), **updates}
        return updates

    # ================================================================== lifecycle helpers
    @staticmethod
    def initial_simulated_target(
        stored_dps4: float | None, current_dps4: float | None
    ) -> float | None:
        """Early restore of adlar_simulated_target: stored DPS 4, else current DPS 4, else unchanged."""
        if isinstance(stored_dps4, int | float) and not isinstance(stored_dps4, bool):
            return stored_dps4
        return current_dps4

    def store_dps4(self, value: float) -> None:
        """Remember the last DPS 4 value (TS ``storeDPS4Value``)."""
        self.state.last_dps4 = value

    def start(
        self, current_setpoint: float | None, *, indoor_configured: bool = True
    ) -> CycleResult:
        """Port of ``start`` (without the timer): raises ValueError when it cannot start."""
        if not indoor_configured:
            raise ValueError(
                "Cannot start adaptive control: no external indoor temperature configured. "
                "Please send temperature via flow card first."
            )
        if current_setpoint is None:
            raise ValueError(
                "Cannot start adaptive control: target_temperature (DPS 4) is not available. "
                "Device may not be connected."
            )
        result = CycleResult()
        self.state.simulated_target_temp = current_setpoint
        result.capability_writes.append(("adlar_simulated_target", current_setpoint))
        result.simulated_target = current_setpoint
        result.events.append(
            AdaptiveEvent(
                "adaptive_status_change",
                {
                    "status": "simulate",
                    "reason": "Adaptive control started in SIMULATION mode (implicit)",
                },
            )
        )
        return result

    def stop(self) -> CycleResult:
        """Port of ``stop``: clears the simulated target, change detection and coast state."""
        s = self.state
        s.simulated_target_temp = None
        s.last_recommended_temp = None
        s.coast_active = False
        s.cooldown_cycle_count = 0
        s.coast_cycle_count = 0
        s.consecutive_watchdog_exits = 0
        s.indoor_temp_history = []
        s.outlet_temp_history = []
        result = CycleResult()
        result.events.append(
            AdaptiveEvent(
                "adaptive_status_change",
                {"status": "disabled", "reason": "Adaptive temperature control disabled"},
            )
        )
        return result

    @staticmethod
    def on_connection_restored(enabled: bool, running: bool) -> bool:
        """TS ``onConnectionRestored``: True = schedule an immediate cycle (TS waits 3 s)."""
        return enabled and running

    def reset_pi_history(self) -> None:
        """Reset PI history, accumulator and positional integral."""
        self.heating_controller.reset_history()
        self.state.accumulated_adjustment = 0
        self.positional_pi.reset()

    def on_defrost_complete(
        self, outdoor_temp: float, duration_sec: float, humidity: float | None, *, now_ms: float
    ) -> None:
        """Record a completed defrost (humidity: current forecast hour, None when unknown)."""
        self.defrost_learner.record_event(outdoor_temp, duration_sec, humidity, now_ms=now_ms)

    def has_dynamic_pricing(self) -> bool:
        """Whether dynamic price data is available."""
        if self.settings.get("price_optimizer_enabled") is False:
            return False
        return len(self.price_optimizer.get_price_data()) > 0

    # ================================================================== helpers
    def _write(self, key: str, value: Any) -> None:
        if self._writes is not None:
            self._writes.append((key, value))

    def _get_min_setpoint(self) -> float:
        return self._setting("adaptive_min_setpoint", 18)  # type: ignore[no-any-return]

    def _get_max_setpoint(self) -> float:
        return resolve_max_setpoint(
            self.settings.get("adaptive_max_setpoint"), ADAPTIVE_MAX_SETPOINT
        )

    def _effective_range(self) -> dict[str, float]:
        return {"min": self._get_min_setpoint(), "max": self._get_max_setpoint()}

    def _clamp_recommendation(self, value: float) -> float:
        r = self._effective_range()
        return js_max(r["min"], js_min(r["max"], value))

    def _get_control_params(self) -> ControlParams:
        return resolve_control_params(
            {
                "adaptive_control_mode": self.settings.get("adaptive_control_mode"),
                "adaptive_pos_kp": self.settings.get("adaptive_pos_kp"),
                "adaptive_pos_ti": self.settings.get("adaptive_pos_ti"),
                "adaptive_coast_enabled": self.settings.get("adaptive_coast_enabled"),
            }
        )

    def _app_curve(self) -> AppCurve:
        return {
            "atMinus15": self._setting(
                "adaptive_curve_at_minus15", APP_CURVE_DEFAULTS["atMinus15"]
            ),
            "atPlus15": self._setting("adaptive_curve_at_plus15", APP_CURVE_DEFAULTS["atPlus15"]),
        }

    def _handle_control_mode(self, mode: str, current_setpoint: float) -> None:
        s = self.state
        if mode == "positional" and s.flat_basis is None:
            s.flat_basis = current_setpoint
        if s.last_control_mode == mode:
            return
        if s.last_control_mode is not None:
            s.accumulated_adjustment = 0
            self.positional_pi.reset()
            s.last_raw_recommendation = None
            s.last_recommended_temp = None
            if mode == "positional":
                s.flat_basis = current_setpoint
        s.last_control_mode = mode

    def _resolve_positional_basis(self, current_setpoint: float, inputs: CycleInputs) -> CurveBasis:
        basis = resolve_basis(
            curve_source="auto" if self.settings.get("adaptive_curve_source") == "auto" else "app",
            heat_pump_curve=inputs.heat_pump_curve,
            app_curve=self._app_curve(),
            outdoor_temp=inputs.outdoor_temp,
            flat_basis=self.state.flat_basis,
        ) or {"value": current_setpoint, "source": "flat"}
        self.state.last_basis = dict(basis)
        return basis

    def _positional_heating_action(
        self, error: float, current_setpoint: float, inputs: CycleInputs
    ) -> ControllerAction:
        s = self.state
        pause = "coast" if s.coast_active else inputs.pause_reason
        if pause is None and s.last_hub_price_shift != 0:
            pause = "price_shift"  # 0.12.0: no wind-up from the temporary hub target
        step = self.positional_pi.step(
            error=error,
            current_setpoint=current_setpoint,
            last_recommendation=s.last_recommended_temp,
            last_raw_recommendation=s.last_raw_recommendation,
            setpoint_range=self._effective_range(),  # type: ignore[arg-type]
            pause=pause,
        )
        s.last_positional_step = dict(step)
        hold = f" (integral held: {step['holdReason']})" if step["holdReason"] else ""
        return {
            "temperatureAdjustment": step["u"] / self.decision_maker.get_comfort_anchor(),
            "reason": (
                f"Positional PI: P {js_to_fixed(step['p'], 2)} + I {js_to_fixed(step['i'], 2)} "
                f"= {js_to_fixed(step['u'], 2)}°C{hold}"
            ),
            "priority": "medium",
            "controller": "heating",
        }

    @staticmethod
    def _hub_price_shift(inputs: CycleInputs) -> float:
        """Return the hub's price shift of the room target, 0 below HUB_PRICE_SHIFT_MIN_C (0.12.0)."""
        shift = float(inputs.price_shift_c)
        if not math.isfinite(shift) or abs(shift) < HUB_PRICE_SHIFT_MIN_C:
            return 0.0
        return shift

    def _shifted_room_target(self, desired: float, hub_shift: float) -> float:
        """Room target incl. the price/COP shift; the hub shift is not summed with it (0.12.0).

        ``desired`` already contains the hub shift: it is taken out and the larger of the two
        shifts by magnitude put back. Without a hub shift this is the TS ``desired + shift``.
        """
        s = self.state
        if not hub_shift:
            return desired + s.last_target_shift
        return desired - hub_shift + combine_target_shifts(s.last_target_shift, hub_shift)

    def _positional_recommendation(self, basis: CurveBasis, correction: float) -> float:
        self.state.last_raw_recommendation = basis["value"] + correction
        return self._clamp_recommendation(
            round_recommendation(
                self.state.last_raw_recommendation, self.state.last_recommended_temp
            )
        )

    def _get_control_diagnostics(self) -> dict[str, Any]:
        control = self._get_control_params()
        step = self.state.last_positional_step
        result: dict[str, Any] = {
            "mode": control["mode"],
            "emitter": control["emitter"],
            "source": control["source"],
            "coastEnabled": control["coastEnabled"],
        }
        if control["mode"] == "positional":
            basis = self.state.last_basis
            result.update(
                {
                    "kp": control["kp"],
                    "tiHours": control["tiHours"],
                    "basis": {
                        "value": js_fixed_number(basis["value"], 1),
                        "source": basis["source"],
                    }
                    if basis
                    else None,
                    "p": js_fixed_number(step["p"], 2) if step else None,
                    "i": js_fixed_number(step["i"], 2) if step else None,
                    "u": js_fixed_number(step["u"], 2) if step else None,
                    "integralHold": step["holdReason"] if step else None,
                    "targetShift": js_fixed_number(self.state.last_target_shift, 2),
                    "feedforward": js_fixed_number(self.state.last_feedforward, 2),
                    # 0.12.0 addition (None = no hub price shift)
                    "hubPriceShift": js_fixed_number(self.state.last_hub_price_shift, 2)
                    if self.state.last_hub_price_shift
                    else None,
                }
            )
        return result

    # ------------------------------------------------------------------ coast (ADR-024/040/047)
    def _hysteresis(self) -> float:
        return self._setting("adaptive_cooldown_hysteresis", 0.3)  # type: ignore[no-any-return]

    def _record_indoor_temp(self, value: float) -> None:
        history = self.state.indoor_temp_history
        history.append(value)
        if len(history) > TREND_WINDOW_SIZE:
            history.pop(0)

    def _record_outlet_temp(self, value: float) -> None:
        history = self.state.outlet_temp_history
        history.append(value)
        if len(history) > OUTLET_TREND_WINDOW_SIZE:
            history.pop(0)

    def _outlet_drop_rate(self) -> float:
        history = self.state.outlet_temp_history
        if len(history) < OUTLET_TREND_WINDOW_SIZE:
            return 0
        return (history[-1] - history[0]) / OUTLET_TREND_WINDOW_SIZE

    def _is_temperature_rising(self) -> bool:
        history = self.state.indoor_temp_history
        if len(history) < TREND_WINDOW_SIZE:
            return True
        return history[-1] >= history[0]

    def _is_cooldown_confirmed(self, indoor: float, target: float) -> bool:
        magnitude_ok = indoor > target + self._hysteresis()
        trend_ok = self._is_temperature_rising()
        if magnitude_ok and trend_ok:
            self.state.cooldown_cycle_count += 1
        else:
            self.state.cooldown_cycle_count = 0
        return self.state.cooldown_cycle_count >= 2

    def _is_cooldown_exit_condition(self, indoor: float, target: float) -> bool:
        return indoor < target + self._hysteresis() / 2

    def _compute_coast_adjustment(
        self, reference: float, apply_step_limit: bool, outlet_temp: float | None
    ) -> tuple[float, float | None, float, float]:
        """Return (adj, outletTemp, dropRateMultiplier, outletDropRate)."""
        if outlet_temp is None:
            return 0, None, 1.0, 0
        self._record_outlet_temp(outlet_temp)
        offset = self._setting("adaptive_cooldown_offset", 1.0)
        raw = (outlet_temp - offset) - reference
        base = js_min(0, raw)
        clamped = js_max(COAST_STEP_LIMIT, base) if apply_step_limit else base
        drop_rate = self._outlet_drop_rate()
        multiplier = js_max(0.3, 1.0 + drop_rate * 0.5) if drop_rate < 0 else 1.0
        return clamped * multiplier, outlet_temp, multiplier, drop_rate

    def _is_stale_coast(self, coast_adj: float) -> bool:
        history = self.state.indoor_temp_history
        is_falling = len(history) >= TREND_WINDOW_SIZE and history[-1] < history[0]
        return is_falling and abs(coast_adj) < STALE_COAST_ADJ_THRESHOLD

    def _build_coast_action(
        self, adj: float, outlet: float, multiplier: float, drop_rate: float
    ) -> CoastAction:
        offset = self._setting("adaptive_cooldown_offset", 1.0)
        strength = self._setting("adaptive_cooldown_strength", 0.80)
        return {
            "adjustment": adj,
            "reason": (
                f"Coast: uitlaattemp {js_to_fixed(outlet, 1)}°C − offset {js_number_str(offset)}°C "
                f"→ delta {js_to_fixed(adj, 1)}°C "
                f"(dropRate: {js_to_fixed(drop_rate, 2)}°C/cyclus, multiplier: {js_to_fixed(multiplier, 2)}, "
                f"staplimiet: {js_number_str(COAST_STEP_LIMIT)}°C)"
            ),
            "priority": "high",
            "strength": strength,
        }

    def _end_coast(self) -> None:
        self.heating_controller.reset_history()
        self.state.coast_active = False
        self.state.cooldown_cycle_count = 0
        self.state.coast_cycle_count = 0

    # ================================================================== the cycle
    def run_cycle(self, inputs: CycleInputs, now_ms: float) -> CycleResult:
        """One adaptive control cycle (TS ``executeControlCycle``)."""
        result = CycleResult()
        self._writes = result.capability_writes
        try:
            self._run_cycle(inputs, now_ms, result)
            self._daily_autotune(inputs, now_ms, result)
        except Exception:
            _LOGGER.exception("Adaptive control cycle failed")
        finally:
            self._writes = None
        return result

    def _run_cycle(self, inputs: CycleInputs, now_ms: float, result: CycleResult) -> None:
        s = self.state
        indoor = inputs.indoor_temp
        if indoor is None:
            self._report_skipped("no_indoor_temperature", result, now_ms)
            return
        setpoint = inputs.current_setpoint
        if setpoint is None:
            self._report_skipped("no_heat_pump_setpoint", result, now_ms)
            return
        desired = inputs.desired_indoor
        if desired is None:
            self._report_skipped("no_desired_indoor_temperature", result, now_ms)
            return

        control = self._get_control_params()
        positional = control["mode"] == "positional"
        self._handle_control_mode(control["mode"], setpoint)
        self.positional_pi.set_params(control["kp"], control["tiHours"])
        basis = self._resolve_positional_basis(setpoint, inputs) if positional else None

        self._track_indoor_staleness(inputs.indoor_staleness, result)
        if inputs.indoor_staleness == "stale":
            self._indoor_unchanged_fallback(basis, setpoint, result, now_ms)
            return

        # ADR-059 W1: settlement-on-observation
        if (
            not positional
            and s.last_observed_setpoint is not None
            and setpoint != s.last_observed_setpoint
        ):
            applied_delta = setpoint - s.last_observed_setpoint
            matches = (
                s.last_recommended_temp is not None
                and abs(setpoint - s.last_recommended_temp) <= 1.0
            )
            if matches:
                s.accumulated_adjustment -= applied_delta
        s.last_observed_setpoint = setpoint

        self._record_indoor_temp(indoor)

        # ADR-065 D6: positional coast is relative to basis + PI output, without step limit
        hub_shift = self._hub_price_shift(inputs) if positional else 0.0
        s.last_hub_price_shift = hub_shift
        coast_reference = (
            basis["value"]
            + s.last_feedforward
            + self.positional_pi.output(self._shifted_room_target(desired, hub_shift) - indoor)
            if basis
            else setpoint
        )
        coast_adj, outlet_for_coast, coast_multiplier, coast_drop_rate = (
            self._compute_coast_adjustment(coast_reference, not positional, inputs.outlet_temp)
        )

        if not control["coastEnabled"] and s.coast_active:
            s.coast_active = False
            s.cooldown_cycle_count = 0
            s.coast_cycle_count = 0

        if s.coast_active and self._is_cooldown_exit_condition(indoor, desired):  # hard exit
            self._end_coast()
            s.consecutive_watchdog_exits = 0
        if s.coast_active and self._is_stale_coast(coast_adj):  # soft exit
            self._end_coast()
            s.consecutive_watchdog_exits = 0
        if s.coast_active and s.coast_cycle_count >= COAST_MAX_CYCLES:  # watchdog
            self._end_coast()
            s.consecutive_watchdog_exits += 1
            if s.consecutive_watchdog_exits >= 2:
                _LOGGER.debug(
                    "%d consecutive coast watchdog exits; probably an external heat source",
                    s.consecutive_watchdog_exits,
                )
        if not s.coast_active and control["coastEnabled"]:
            s.coast_active = self._is_cooldown_confirmed(indoor, desired)
            if s.coast_active:
                s.coast_cycle_count = 0
        if s.coast_active:
            s.coast_cycle_count += 1

        # Component 1: classic PI (uses tau/UA set in the previous cycle, as in TS)
        heating_action: ControllerAction | None = (
            None if positional else self.heating_controller.calculate_action(indoor, desired)
        )

        # Component 3: price optimizer
        price_action = None
        if self.settings.get("price_optimizer_enabled"):
            try:
                price_action = self.price_optimizer.calculate_action(indoor, desired, now_ms=now_ms)
                self._update_energy_price_capabilities(inputs, now_ms)
                self._check_price_threshold_crossed(result, now_ms)
                self._check_daily_cost_threshold(inputs, result, now_ms)
                self._detect_price_blocks(result, now_ms)
            except Exception:
                _LOGGER.exception("Energy optimizer failed")

        # Component 4: COP optimizer
        cop_action = None
        cop_enabled = self.settings.get("cop_optimizer_enabled")
        cop_calculation_enabled = self.settings.get("cop_calculation_enabled") is not False
        if cop_enabled and cop_calculation_enabled:
            try:
                current_cop = js_or_zero(inputs.cop)
                daily_cop = js_or_zero(inputs.cop_daily)
                outdoor = inputs.outdoor_temp
                if current_cop > 0:
                    cop_action = self.cop_optimizer.calculate_action(
                        current_cop, daily_cop if daily_cop > 0 else current_cop, outdoor, setpoint
                    )
                compressor_freq = js_or_zero(inputs.compressor_freq)
                if current_cop > 0 and compressor_freq > 0:
                    self.cop_optimizer.add_measurement(
                        {
                            "timestamp": now_ms,
                            "outdoorTemp": outdoor,
                            "supplyTemp": setpoint,
                            "cop": current_cop,
                            "compressorFreq": compressor_freq,
                        },
                        now_ms=now_ms,
                    )
            except Exception:
                _LOGGER.exception("COP optimizer failed")

        # Step 5: building model, forecast advice, thermal action, wind (fail-safe)
        metrics: ConfidenceMetrics = {
            "copConfidence": self._calculate_cop_confidence(),
            "buildingModelConfidence": 0,
            "priceDataAvailable": len(self.price_optimizer.get_price_data()) > 0,
        }
        thermal_action: ThermalAction = {
            "adjustment": 0,
            "reason": "Building model unavailable",
            "priority": "low",
        }
        wind_correction = 0.0
        building = inputs.building
        if building is not None:
            metrics["buildingModelConfidence"] = building.confidence / 100
            if building.confidence >= 50:
                capacity, ua = building.learned_c, building.learned_ua
            else:
                profile = self.settings.get("building_profile") or "average"
                capacity, ua = BUILDING_PROFILE_CU.get(profile, BUILDING_PROFILE_CU["average"])
            tau = capacity / ua if ua > 0 else 0
            self.heating_controller.set_thermal_inertia(tau)
            self.heating_controller.set_dynamic_deadband_ua(ua if building.enabled else 0)
            self.price_optimizer.set_thermal_capacity(capacity)
            outdoor_for_thermal = inputs.outdoor_temp
            self._update_weather_forecast_advice(inputs, result)
            if inputs.thermal_action is not None:
                thermal_action = inputs.thermal_action
            if self.settings.get("wind_correction_enabled"):
                wind_result = self.wind.calculate_correction(
                    indoor,
                    outdoor_for_thermal,
                    self.settings,
                    now_ms=now_ms,
                    forecast_wind_speed=inputs.forecast_wind_speed,
                )
                wind_correction = wind_result["correction"]

        coast_action = (
            self._build_coast_action(coast_adj, outlet_for_coast, coast_multiplier, coast_drop_rate)
            if s.coast_active and outlet_for_coast is not None
            else None
        )

        # Step 6: weighted decision (ADR-065 O14/O16: positional shifts the room target instead)
        decision_metrics: ConfidenceMetrics = (
            {**metrics, "thermalExcluded": True} if positional else metrics
        )
        if positional and basis:
            optimizers = self.decision_maker.combine_actions_with_thermal(
                None, cop_action, price_action, None, decision_metrics, coast_action
            )
            s.last_target_shift = limit_target_shift(
                room_target_shift(optimizers["breakdown"]), s.last_target_shift, CONTROL_INTERVAL_MS
            )
            shift = (
                combine_target_shifts(s.last_target_shift, hub_shift)
                if hub_shift
                else s.last_target_shift
            )
            s.last_feedforward = basis_feedforward(shift, basis, self._app_curve())
            heating_action = self._positional_heating_action(
                self._shifted_room_target(desired, hub_shift) - indoor, setpoint, inputs
            )
            self._record_autotune(basis, inputs, now_ms)
        combined = self.decision_maker.combine_actions_with_thermal(
            heating_action,
            cop_action,
            price_action,
            None if positional else thermal_action,
            decision_metrics,
            coast_action,
        )
        if positional:
            breakdown = combined["breakdown"]
            combined["finalAdjustment"] += (
                s.last_feedforward - breakdown["efficiency"] - breakdown["cost"]
            )
            hub_text = ""
            if s.last_hub_price_shift:
                hub_shift_sign = "+" if s.last_hub_price_shift > 0 else ""
                hub_kind = "cheap-rate" if s.last_hub_price_shift > 0 else "expensive-rate"
                hub_text = (
                    f"hub {hub_kind} {hub_shift_sign}"
                    f"{js_to_fixed(s.last_hub_price_shift, 2)}°C (integral held), "
                )
            combined["reasoning"].append(
                f"Room target shift (price/COP): {js_to_fixed(s.last_target_shift, 2)}°C, "
                f"{hub_text}basis follows {js_to_fixed(s.last_feedforward, 2)}°C"
            )
        if wind_correction > 0:
            combined["finalAdjustment"] += wind_correction
            combined["breakdown"]["wind"] = wind_correction
            combined["reasoning"].append(
                f"Wind (additive): +{js_to_fixed(wind_correction, 2)}°C compensation for wind-driven heat loss"
            )

        # heating hub flow adjustment (0.6.0 addition, see the module docstring)
        hub_component = inputs.hub_offset if positional else inputs.hub_offset - s.last_hub_offset
        s.last_hub_offset = inputs.hub_offset
        if hub_component != 0:
            combined["finalAdjustment"] += hub_component
            combined["breakdown"]["hub"] = hub_component
            combined["reasoning"].append(
                f"Heating hub (additive): {js_to_fixed(hub_component, 2)}°C valve-led flow adjustment"
            )

        # ADR-059 W1 accumulator (classic only, ADR-065 D5)
        if not positional:
            s.accumulated_adjustment += combined["finalAdjustment"]
            s.accumulated_adjustment = js_max(
                -ACCUMULATOR_CLAMP, js_min(ACCUMULATOR_CLAMP, s.accumulated_adjustment)
            )

        recommended = (
            self._positional_recommendation(basis, combined["finalAdjustment"])
            if basis
            else self._clamp_recommendation(setpoint + js_round(s.accumulated_adjustment))
        )
        result.recommended_setpoint = recommended

        self._update_diagnostics(combined, inputs, result, now_ms)
        self._trigger_simulation_update(setpoint, recommended, combined, metrics, result)

        if s.last_recommended_temp is None:
            s.last_recommended_temp = setpoint
        recommendation_changed = recommended != s.last_recommended_temp
        significant_action = not positional and heating_action is not None

        if not recommendation_changed and not significant_action:
            s.simulated_target_temp = recommended if positional else setpoint
            self._set_simulated_target(s.simulated_target_temp, result)
            s.last_control_cycle_time = now_ms
            return

        s.last_recommended_temp = recommended
        self._trigger_temperature_recommendation(
            setpoint,
            recommended,
            combined["finalAdjustment"],
            combined["reasoning"],
            metrics["buildingModelConfidence"],
            "cooldown" if s.coast_active else "heating",
            result,
        )
        s.simulated_target_temp = recommended
        self._set_simulated_target(recommended, result)
        s.last_control_cycle_time = now_ms

    # ------------------------------------------------------------------ self-tuning curve
    def _record_autotune(self, basis: CurveBasis, inputs: CycleInputs, now_ms: float) -> None:
        """Record the integral of a representative cycle (see the module docstring)."""
        s = self.state
        step = s.last_positional_step
        if (
            step is None
            or not inputs.autotune_eligible
            or s.coast_active
            or inputs.pause_reason is not None
            or basis["source"] != "app_curve"
            or abs(s.last_target_shift) >= AUTOTUNE_SHIFT_EPSILON
            or inputs.hub_offset != 0
            or s.last_hub_price_shift != 0
        ):
            return
        self.autotune.record(now_ms, step["i"], inputs.outdoor_temp)

    def _daily_autotune(self, inputs: CycleInputs, now_ms: float, result: CycleResult) -> None:
        """Once per local day: tune the app curve when enabled (see the module docstring)."""
        if not self.autotune.new_day(now_ms, self.tz):
            return
        if not self.settings.get("adaptive_curve_autotune"):
            return
        if self._get_control_params()["mode"] != "positional":
            return
        if self.settings.get("adaptive_curve_source") == "auto":
            return  # the heat pump's own curve is the basis: the app curve is not used
        cold = inputs.cold_minutes_last_day
        allow_lower = cold is None or cold <= AUTOTUNE_COMFORT_GUARD_MIN
        tuned = self.autotune.evaluate(
            now_ms,
            self.tz,
            self._app_curve(),
            outdoor_now=inputs.outdoor_temp,
            allow_lower=allow_lower,
        )
        if tuned is None:
            _LOGGER.info(
                "Heating curve self-tuning: no change (%s)",
                "comfort guard active"
                if not allow_lower
                else "within tolerance or too little data",
            )
            return
        self.positional_pi.restore_integral(
            self.positional_pi.get_integral() - tuned.integral_shift
        )
        updates = {
            "adaptive_curve_at_minus15": tuned.curve["atMinus15"],
            "adaptive_curve_at_plus15": tuned.curve["atPlus15"],
        }
        self.settings.update(updates)
        self.state.curve_user_set = True
        result.settings_updates.update(updates)
        _LOGGER.info(
            "Heating curve self-tuned: %s/%s -> %s/%s °C at -15/+15 °C (%s)",
            js_number_str(tuned.previous["atMinus15"]),
            js_number_str(tuned.previous["atPlus15"]),
            js_number_str(tuned.curve["atMinus15"]),
            js_number_str(tuned.curve["atPlus15"]),
            tuned.reason,
        )
        result.events.append(
            AdaptiveEvent(
                "heating_curve_tuned",
                {"from": dict(tuned.previous), "to": dict(tuned.curve), "reason": tuned.reason},
            )
        )

    def autotune_status(self, now_ms: float) -> dict[str, Any]:
        """Self-tuning curve attributes of the adaptive status."""
        return self.autotune.status(
            now_ms, self.tz, enabled=bool(self.settings.get("adaptive_curve_autotune"))
        )

    # ------------------------------------------------------------------ cycle helpers
    def _set_simulated_target(self, value: float, result: CycleResult) -> None:
        self._write("adlar_simulated_target", value)
        result.simulated_target = value

    def _report_skipped(self, reason: str, result: CycleResult, now_ms: float) -> None:
        result.skipped_reason = reason
        if reason == self.state.last_skip_reason:
            return
        self.state.last_skip_reason = reason
        result.diagnostics = {"timestamp": iso_from_ms(now_ms), "cycleSkipped": reason}

    def _track_indoor_staleness(self, staleness: str, result: CycleResult) -> None:
        s = self.state
        if s.last_indoor_staleness is None:
            stored = s.stored_indoor_staleness
            s.last_indoor_staleness = stored if stored in ("warn", "stale") else "fresh"
        if staleness == s.last_indoor_staleness:
            return
        previous = s.last_indoor_staleness
        s.last_indoor_staleness = staleness
        s.stored_indoor_staleness = staleness
        key: str | None = None
        if staleness == "stale":
            key = "adaptive_control.indoor_unchanged_stale"
        elif staleness == "warn" and previous == "fresh":
            key = "adaptive_control.indoor_unchanged_warn"
        elif staleness == "fresh" and previous == "stale":
            key = "adaptive_control.indoor_changed_again"
        if key is not None:
            result.notifications.append(key)

    def _indoor_unchanged_fallback(
        self, basis: CurveBasis | None, current_setpoint: float, result: CycleResult, now_ms: float
    ) -> None:
        s = self.state
        self._report_skipped(SKIP_REASON_INDOOR_UNCHANGED, result, now_ms)
        if basis is None:
            return
        self.positional_pi.reset()
        s.last_target_shift = 0
        s.last_hub_price_shift = 0
        recommended = self._positional_recommendation(basis, 0)
        result.recommended_setpoint = recommended
        s.simulated_target_temp = recommended
        self._set_simulated_target(recommended, result)
        if s.last_recommended_temp is None:
            s.last_recommended_temp = current_setpoint
        if recommended != s.last_recommended_temp:
            s.last_recommended_temp = recommended
            self._trigger_temperature_recommendation(
                current_setpoint,
                recommended,
                0,
                [
                    f"Indoor temperature unchanged for {INDOOR_UNCHANGED_STALE_HOURS} h: following the heating curve"
                ],
                0,
                "heating",
                result,
            )
        s.last_control_cycle_time = now_ms

    def _trigger_temperature_recommendation(
        self,
        current: float,
        recommended: float,
        adjustment: float,
        reasoning: list[str],
        building_confidence: float,
        control_mode: str,
        result: CycleResult,
    ) -> None:
        result.events.append(
            AdaptiveEvent(
                "temperature_adjustment_recommended",
                {
                    "current_temperature": current,
                    "recommended_temperature": recommended,
                    "adjustment": adjustment,
                    "reason": "; ".join(reasoning),
                    "controller": "weighted",
                    "building_model_confidence": js_round(building_confidence * 100),
                    "control_mode": control_mode,
                },
            )
        )

    def _trigger_simulation_update(
        self,
        setpoint: float,
        simulated: float,
        combined: CombinedAction,
        metrics: ConfidenceMetrics,
        result: CycleResult,
    ) -> None:
        breakdown = combined["breakdown"]
        coast = breakdown.get("coast")
        result.events.append(
            AdaptiveEvent(
                "adaptive_simulation_update",
                {
                    "simulated_target": simulated,
                    "actual_target": setpoint,
                    "delta": simulated - setpoint,
                    "adjustment": combined["finalAdjustment"],
                    "comfort_component": breakdown["comfort"],
                    "efficiency_component": breakdown["efficiency"],
                    "cost_component": breakdown["cost"],
                    "coast_component": 0 if coast is None else coast,
                    "building_model_confidence": js_round(metrics["buildingModelConfidence"] * 100),
                    "cop_confidence": js_round(metrics["copConfidence"] * 100),
                    "reasoning": "; ".join(combined["reasoning"]),
                },
            )
        )

    def _calculate_cop_confidence(self) -> float:
        diag = self.cop_optimizer.get_diagnostics()
        if diag["bucketsLearned"] == 0:
            return 0.0
        total = 0.0
        weighted = 0.0
        for bucket in diag["bucketDetails"]:
            if bucket["confidence"] == "high":
                weight = 1.0
            elif bucket["confidence"] == "medium":
                weight = 0.5
            else:
                weight = 0.0
            total += 1.0
            weighted += weight
        return weighted / total if total > 0 else 0.0

    def _update_diagnostics(
        self, combined: CombinedAction, inputs: CycleInputs, result: CycleResult, now_ms: float
    ) -> None:
        self.state.last_skip_reason = None
        priorities = self.decision_maker.get_priorities()
        pi_status = self.heating_controller.get_status()
        cop_diag = self.cop_optimizer.get_diagnostics()
        breakdown = combined["breakdown"]
        weights = combined.get("effectiveWeights")
        details = cop_diag["bucketDetails"]
        result.diagnostics = {
            "timestamp": iso_from_ms(now_ms),
            "finalAdjustment": js_fixed_number(combined["finalAdjustment"], 2),
            "breakdown": {
                "comfort": js_fixed_number(breakdown["comfort"], 2),
                "efficiency": js_fixed_number(breakdown["efficiency"], 2),
                "cost": js_fixed_number(breakdown["cost"], 2),
                "coast": js_fixed_number(breakdown.get("coast") or 0, 2),
            },
            "priorities": {
                "comfort": js_fixed_number(priorities["comfort"], 2),
                "efficiency": js_fixed_number(priorities["efficiency"], 2),
                "cost": js_fixed_number(priorities["cost"], 2),
                "thermal": js_fixed_number(priorities.get("thermal") or 0, 2),
            },
            "effectiveWeights": {
                "comfort": js_fixed_number(weights["comfort"], 2),
                "efficiency": js_fixed_number(weights["efficiency"], 2),
                "cost": js_fixed_number(weights["cost"], 2),
                "thermal": js_fixed_number(weights.get("thermal") or 0, 2),
                "coast": js_fixed_number(weights.get("coast") or 0, 2),
            }
            if weights
            else None,
            "reasoning": list(combined["reasoning"]),
            "priority": combined["priority"],
            "piController": {
                "currentError": js_fixed_number(pi_status["currentError"], 2),
                "averageError": js_fixed_number(pi_status["averageError"], 2),
                "historySize": pi_status["historySize"],
                "maxHistorySize": pi_status["maxHistorySize"],
                "parameters": {
                    "Kp": pi_status["Kp"],
                    "Ki": pi_status["Ki"],
                    "deadband": pi_status["deadband"],
                },
            },
            "copOptimizer": {
                "samplesCollected": cop_diag["samplesCollected"],
                "historyCapacity": cop_diag["historyCapacity"],
                "fillPercentage": cop_diag["fillPercentage"],
                "bucketsLearned": cop_diag["bucketsLearned"],
                "confidenceLevels": {
                    "low": sum(1 for b in details if b["confidence"] == "low"),
                    "medium": sum(1 for b in details if b["confidence"] == "medium"),
                    "high": sum(1 for b in details if b["confidence"] == "high"),
                },
                "configuration": cop_diag["configuration"],
            },
            "control": self._get_control_diagnostics(),
            "buildingModel": self._building_model_diagnostics(inputs.building),
        }

    @staticmethod
    def _building_model_diagnostics(building: BuildingInputs | None) -> dict[str, Any] | None:
        if building is None:
            return None
        return {
            "enabled": building.enabled,
            "tau": js_fixed_number(building.tau, 1),
            "confidence": js_fixed_number(building.confidence, 1),
            "sampleCount": building.sample_count,
            "thermalMass": js_fixed_number(building.learned_c, 2),
            "heatLoss": js_fixed_number(building.learned_ua, 3),
        }

    def _update_weather_forecast_advice(self, inputs: CycleInputs, result: CycleResult) -> None:
        if self.settings.get("enable_weather_forecast") is not True:
            return
        advice = inputs.forecast_advice
        if not advice:
            return
        self._write("adlar_forecast_advice", advice["adviceText"])
        self._write("adlar_optimal_delay", advice["delayHours"])
        if inputs.forecast_cop_correction_pct is not None:
            self._write("adlar_forecast_cop_correction", inputs.forecast_cop_correction_pct)
        signature = (
            f"{js_number_str(advice['delayHours'])}|{js_to_fixed(advice['currentCop'], 2)}|"
            f"{js_to_fixed(advice['expectedCop'], 2)}"
        )
        if signature != self.state.last_forecast_advice_signature:
            self.state.last_forecast_advice_signature = signature
            result.events.append(
                AdaptiveEvent(
                    "forecast_heating_advice",
                    {
                        "delay_hours": advice["delayHours"],
                        "expected_cop": advice["expectedCop"],
                        "current_cop": advice["currentCop"],
                        "advice_text": advice["adviceText"],
                    },
                )
            )

    # ------------------------------------------------------------------ price capabilities/events
    def _format_time(self, ms: float) -> str:
        return format_hour_minute(from_epoch_ms(ms), self.tz)

    def _update_energy_price_capabilities(self, inputs: CycleInputs, now_ms: float) -> None:
        """Port of ``updateEnergyPriceCapabilities`` (writes go to the cycle result)."""
        po = self.price_optimizer
        try:
            current = po.get_current_price(now_ms)
            if not current:
                return
            effective_now = po.get_effective_price(now_ms)
            effective_next = po.get_effective_price(now_ms + HOUR_MS)
            self._write("adlar_energy_price_current", js_round(effective_now * 10000) / 10000)
            self._write("adlar_energy_price_category", current["category"])
            if effective_next > 0:
                self._write("adlar_energy_price_next", js_round(effective_next * 10000) / 10000)
            forecast_4h = po.get_average_price(now_ms, 4)
            if forecast_4h:
                self._write(
                    "adlar_price_forecast_4h", js_round(forecast_4h["price"] * 10000) / 10000
                )
            forecast_24h = po.get_average_price(now_ms, 24)
            if forecast_24h:
                self._write(
                    "adlar_price_forecast_24h", js_round(forecast_24h["price"] * 10000) / 10000
                )
            block_hours = self._setting_or("adaptive_price_block_hours", 4)
            block = po.find_cheapest_block(block_hours)
            if block:
                self._write(
                    "adlar_cheapest_block_start",
                    f"{self._format_time(block['startTime'])}-{self._format_time(block['endTime'])}",
                )
            else:
                self._write("adlar_cheapest_block_start", "N/A")
            savings = self._calculate_daily_savings_potential(inputs)
            self._write("adlar_price_savings_potential", js_round(savings * 100) / 100)
        except Exception:
            _LOGGER.exception("Failed to update energy price capabilities")

    def _calculate_daily_savings_potential(self, inputs: CycleInputs) -> float:
        stats = self.price_optimizer.get_price_statistics()
        if not stats or stats["sampleSize"] < 6:
            return 0
        daily_kwh = js_or_zero(inputs.external_energy_daily)
        if daily_kwh == 0:
            return 0
        always_on = daily_kwh * stats["avg"]
        shiftable = daily_kwh * 0.20
        reduction = 0.30
        optimized = ((daily_kwh - shiftable) * stats["avg"]) + (
            shiftable * stats["avg"] * (1 - reduction)
        )
        savings = always_on - optimized
        if savings < 0 or savings > always_on * 0.50:
            return 0
        return savings

    def _check_price_threshold_crossed(self, result: CycleResult, now_ms: float) -> None:
        current = self.price_optimizer.get_current_price(now_ms)
        if not current:
            return
        s = self.state
        if s.last_price_category is not None and s.last_price_category != current["category"]:
            next_hour = self.price_optimizer.get_current_price(now_ms + HOUR_MS)
            result.events.append(
                AdaptiveEvent(
                    "price_threshold_crossed",
                    {
                        "category": current["category"],
                        "price": current["price"],
                        "next_hour_price": (next_hour["price"] if next_hour else 0) or 0,
                    },
                )
            )
        s.last_price_category = current["category"]

    def _check_daily_cost_threshold(
        self, inputs: CycleInputs, result: CycleResult, now_ms: float
    ) -> None:
        s = self.state
        today_ms = epoch_ms(start_of_local_day(from_epoch_ms(now_ms), self.tz))
        if now_ms - today_ms < CONTROL_INTERVAL_MS:
            s.daily_cost_threshold_triggered = False
        if now_ms - s.last_daily_cost_check < HOUR_MS:
            return
        s.last_daily_cost_check = now_ms
        consumption = js_or_zero(inputs.external_energy_daily)
        if consumption == 0:
            return
        daily_cost = self.price_optimizer.calculate_daily_cost(consumption, self.tz, now_ms=now_ms)
        threshold = self._setting_or("daily_cost_threshold", 10)
        if daily_cost > threshold and not s.daily_cost_threshold_triggered:
            today_prices = [
                p["price"]
                for p in self.price_optimizer.get_price_data()
                if p["timestamp"] >= today_ms
            ]
            total = 0.0
            for price in today_prices:
                total += price
            avg_price = total / len(today_prices) if today_prices else 0
            result.events.append(
                AdaptiveEvent(
                    "daily_cost_threshold",
                    {
                        "daily_cost": daily_cost,
                        "daily_consumption": consumption,
                        "average_price": avg_price,
                    },
                    {"threshold": threshold},
                )
            )
            s.daily_cost_threshold_triggered = True

    def _detect_price_blocks(self, result: CycleResult, now_ms: float) -> None:
        s = self.state
        po = self.price_optimizer
        block_hours = self._setting_or("adaptive_price_block_hours", 4)
        warning_hours = self._setting_or("adaptive_price_warning_hours", 2)
        trend_hours = self._setting_or("adaptive_price_trend_hours", 6)
        try:
            cheapest = po.find_cheapest_block(block_hours)
            if cheapest:
                start, end = cheapest["startTime"], cheapest["endTime"]
                if start <= now_ms < end and s.last_cheapest_block_start != start:
                    result.events.append(
                        AdaptiveEvent(
                            "cheapest_block_started",
                            {
                                "block_start": self._format_time(start),
                                "block_end": self._format_time(end),
                                "avg_price": cheapest["avgPrice"],
                                "hours": block_hours,
                            },
                        )
                    )
                    s.last_cheapest_block_start = start
            expensive = po.find_most_expensive_block(block_hours)
            if expensive:
                start = expensive["startTime"]
                warning_time = start - warning_hours * HOUR_MS
                if warning_time <= now_ms < start and s.last_expensive_block_warning != start:
                    result.events.append(
                        AdaptiveEvent(
                            "expensive_block_approaching",
                            {
                                "starts_at": self._format_time(start),
                                "avg_price": expensive["avgPrice"],
                                "duration": block_hours,
                            },
                        )
                    )
                    s.last_expensive_block_warning = start
            trend = po.calculate_price_trend(trend_hours, now_ms=now_ms)
            if trend and trend["confidence"] > 0.5:
                current_trend = trend["trend"]
                if s.last_price_trend is not None and s.last_price_trend != current_trend:
                    result.events.append(
                        AdaptiveEvent(
                            "price_trend_changed",
                            {
                                "old_trend": s.last_price_trend,
                                "new_trend": current_trend,
                                "hours_analyzed": trend_hours,
                            },
                        )
                    )
                s.last_price_trend = current_trend
        except Exception:
            _LOGGER.exception("Error detecting price blocks")
