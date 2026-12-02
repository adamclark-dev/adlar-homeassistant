"""Pure parts of lib/tuya/services/building-model-service.ts (``collectAndLearn`` and helpers).

The Homey service ran a 5-minute timer, read capabilities/settings/store and fired flow cards.
Here everything is explicit:

- :func:`gate_sample` turns the current readings into a learner sample or a blocking reason
  (same gate order and messages as ``collectAndLearn``).
- :func:`get_solar_radiation_with_priority` (panels > W/m² value > Open-Meteo > astronomical
  estimate), :func:`outdoor_temperature_with_fallback`, :func:`calculate_thermal_adjustment`.
- :class:`MilestoneTracker` detects the 70 % confidence crossing (ADR-062 A6).
- :class:`BuildingModelSampler` owns the learner, the power/model histories and the emitter
  delay tracker and performs one collection cycle per :meth:`BuildingModelSampler.collect`
  call. It returns events and the names of the states to persist; the caller (HA glue) runs the
  timer and the ``Store``.

Store keys are kept from the Homey app (``building_model_state`` etc.) for clarity only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
import logging
import math
from typing import Any

from ..util.jscompat import js_number_str, js_round, js_to_fixed
from ..util.time_format import (
    TimeZoneLike,
    epoch_ms,
    get_solar_hour,
    get_zoned_hour,
    get_zoned_parts,
)
from .blocking import is_transient_blocking_key, should_show_blocked
from .emitter_delay import EMITTER_DELAY_SETTING_KEYS, EmitterDelaySample, EmitterDelayTracker
from .heating_power_history import HeatingPowerHistory
from .model_history import ModelHistory, ModelParameters
from .model_learner import (
    RLS_COVARIANCE,
    BuildingModel,
    BuildingModelConfig,
    BuildingModelLearner,
    Measurement,
    get_dynamic_p_int,
)
from .preheat import PreHeatConditions

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL_MS = 5 * 60 * 1000
AUX_HEATING_THRESHOLD_W = 300  # DeviceConstants.BUILDING_MODEL_AUX_HEATING_THRESHOLD_W
NON_HEATING_MODES = ("hot_water", "cold", "cold_and_hotwater")
SOLAR_TTL_MS = 1 * 60 * 60 * 1000
MIN_SAMPLES = 288
MILESTONE_CONFIDENCE = 70

STORE_KEY_STATE = "building_model_state"
STORE_KEY_MILESTONE = "building_model_milestone_70"
STORE_KEY_POWER_HISTORY = "preheat_power_history"
STORE_KEY_MODEL_HISTORY = "preheat_model_history"
STORE_KEY_EMITTER_DELAY = EmitterDelayTracker.STORE_KEY


# --------------------------------------------------------------------------- gating
@dataclass(slots=True)
class SampleInputs:
    """Readings for one collection cycle.

    ``power_w`` is the best available electrical power measurement (W) or ``None`` when there is
    none; ``indoor_staleness`` is ``fresh``/``warn``/``stale`` (ADR-067 D2).
    """

    enabled: bool
    indoor_temp: float | None
    outdoor_temp: float | None
    power_w: float | None
    cop: float | None
    compressor_on: bool | None
    heating_mode: str | None = None
    defrost_active: bool | None = None
    indoor_staleness: str = "fresh"
    solar_radiation: float = 0.0
    solar_source: str = "estimation"


@dataclass(slots=True)
class GateResult:
    """Outcome of :func:`gate_sample`: a measurement, or a blocking reason and its locale key."""

    measurement: Measurement | None = None
    blocking_reason: str | None = None
    blocking_reason_key: str | None = None
    thermal_power_kw: float | None = None
    heat_pump_power_kw: float = 0.0

    @property
    def accepted(self) -> bool:
        """True when a sample goes to the learner."""
        return self.measurement is not None


def _blocked(reason: str, key: str) -> GateResult:
    return GateResult(blocking_reason=reason, blocking_reason_key=key)


def gate_sample(inputs: SampleInputs, now_ms: float) -> GateResult:
    """Apply the ``collectAndLearn`` gates in TS order and build the measurement."""
    if not inputs.enabled:
        return _blocked("Learning disabled in settings", "building_model.blocked_disabled")
    if inputs.indoor_temp is None:
        return _blocked(
            "No indoor temperature (external sensor flow not running)",
            "building_model.blocked_no_indoor_temp",
        )
    if inputs.indoor_staleness == "stale":
        return _blocked(
            "Indoor temperature unchanged for 24 h (sensor or flow stopped)",
            "building_model.blocked_indoor_temp_unchanged",
        )
    if inputs.outdoor_temp is None:
        return _blocked(
            "No outdoor temperature (ambient sensor not available)",
            "building_model.blocked_no_outdoor_temp",
        )
    mode = inputs.heating_mode
    if mode is not None and mode in NON_HEATING_MODES:
        return _blocked(f"Not in heating mode (current: {mode})", "building_model.blocked_dhw_mode")
    if inputs.defrost_active is True:
        return _blocked("Defrost cycle active", "building_model.blocked_defrost")
    power = inputs.power_w
    if power is None or isinstance(power, bool) or not isinstance(power, int | float):
        return _blocked("No valid power measurement available", "building_model.blocked_no_power")

    cop = inputs.cop
    if inputs.compressor_on is False:
        if power > AUX_HEATING_THRESHOLD_W:
            return _blocked(
                f"Compressor off with {js_number_str(js_round(power))}W power (auxiliary heating)",
                "building_model.blocked_aux_heating",
            )
        thermal_power: float = 0
    else:
        if cop is None or cop <= 0:
            return _blocked(
                "No valid COP measurement (required for thermal power)",
                "building_model.blocked_no_cop",
            )
        thermal_power = (power / 1000) * cop

    measurement = Measurement(
        timestamp=now_ms,
        t_indoor=inputs.indoor_temp,
        t_outdoor=inputs.outdoor_temp,
        p_heating=thermal_power,
        solar_radiation=inputs.solar_radiation,
        solar_source=inputs.solar_source,
        delta_t_per_hour=0,
    )
    heat_pump_power = HeatingPowerHistory.thermal_power_kw(
        power, None if inputs.compressor_on is False else cop
    )
    return GateResult(
        measurement=measurement, thermal_power_kw=thermal_power, heat_pump_power_kw=heat_pump_power
    )


def outdoor_temperature_with_fallback(
    external: float | None, internal: float | None
) -> float | None:
    """External ambient sensor first, the heat pump's own sensor as fallback (device.ts v2.0.2)."""
    return external if external is not None else internal


# --------------------------------------------------------------------------- solar
@dataclass(slots=True)
class SolarInputs:
    """Sources for the solar radiation cascade (timestamps in epoch ms)."""

    solar_power_w: float | None = None
    solar_power_ts: float | None = None
    solar_panel_wp: float | None = None
    solar_panel_efficiency: float | None = None
    radiation_w_m2: float | None = None
    radiation_ts: float | None = None
    open_meteo_radiation: float | None = None
    latitude: float | None = None
    longitude: float | None = None


def get_day_of_year(date: datetime) -> int:
    """Day of year (1-366) in UTC (the Homey process timezone)."""
    p = get_zoned_parts(date, UTC)
    start = datetime(p.year - 1, 12, 31, tzinfo=UTC)
    return math.floor((epoch_ms(date) - epoch_ms(start)) / 86400000)


def compute_sunrise_sunset(lat: float, day_of_year: int) -> tuple[float, float]:
    """Sunrise and sunset (local solar hours), NOAA-simplified; polar night (12, 12), polar day (0, 24)."""
    lat_rad = (max(-89.9, min(89.9, lat)) * math.pi) / 180
    decl_rad = (23.45 * math.sin(((2 * math.pi) / 365) * (day_of_year - 81)) * math.pi) / 180
    cos_omega = -math.tan(lat_rad) * math.tan(decl_rad)
    if cos_omega > 1:
        return 12, 12
    if cos_omega < -1:
        return 0, 24
    half_day = (math.acos(cos_omega) * 180) / math.pi / 15
    return 12 - half_day, 12 + half_day


def estimate_solar_radiation(hour: float, lat: float, day_of_year: int) -> float:
    """Astronomical estimate (W/m²): sine between sunrise and sunset, peak 200-800 W/m² by season."""
    sunrise, sunset = compute_sunrise_sunset(lat, day_of_year)
    day_length = sunset - sunrise
    if day_length <= 0 or hour < sunrise or hour > sunset:
        return 0
    decl_deg = 23.45 * math.sin(((2 * math.pi) / 365) * (day_of_year - 81))
    peak = 500 + (decl_deg / 23.45) * 300
    return max(0, peak * math.sin(((hour - sunrise) / day_length) * math.pi))


def get_solar_radiation_with_priority(inputs: SolarInputs, now: datetime) -> tuple[float, str]:
    """(radiation W/m², source): panels > flow/KNMI value > Open-Meteo > astronomical estimate."""
    now_ms = epoch_ms(now)
    if inputs.solar_power_ts and (now_ms - inputs.solar_power_ts) < SOLAR_TTL_MS:
        power = inputs.solar_power_w
        wp = inputs.solar_panel_wp or 0
        eff = inputs.solar_panel_efficiency or 0.85
        if power is not None and power > 0 and wp > 0:
            return min((power / (wp / 1000)) / eff, 1200), "solar_panels"
    if inputs.radiation_ts and (now_ms - inputs.radiation_ts) < SOLAR_TTL_MS:
        radiation = inputs.radiation_w_m2
        if radiation is not None and radiation >= 0:
            return radiation, "knmi_radiation"
    if inputs.open_meteo_radiation is not None and inputs.open_meteo_radiation >= 0:
        return inputs.open_meteo_radiation, "open_meteo"
    lon = inputs.longitude if inputs.longitude is not None else 4.90
    lat = inputs.latitude if inputs.latitude is not None else 52.37
    hour = get_solar_hour(now, lon)
    return estimate_solar_radiation(hour, lat, get_day_of_year(now)), "estimation"


# --------------------------------------------------------------------------- thermal action
def calculate_thermal_adjustment(
    model: BuildingModel,
    indoor_temp: float,
    target_indoor_temp: float,
    solar_radiation: float,
    now: datetime,
    time_zone: TimeZoneLike,
) -> dict[str, Any]:
    """Thermal action for the weighted decision maker (v2.6.0): ``{adjustment, reason, priority}``."""
    if model.confidence < 50:
        return {
            "adjustment": 0,
            "reason": f"Thermal: confidence {js_to_fixed(model.confidence, 0)}% < 50% - disabled",
            "priority": "low",
        }
    temp_delta = target_indoor_temp - indoor_temp
    if temp_delta <= 0:
        return {"adjustment": 0, "reason": "Thermal: at or above target", "priority": "low"}
    hour = math.floor(get_zoned_hour(now, time_zone))
    effective_p_int = get_dynamic_p_int(hour, model.p_int)
    solar_gain = model.g * (solar_radiation / 1000)
    total_gains = solar_gain + effective_p_int
    base_tau = model.C / model.UA
    gain_correction = total_gains / (model.UA * temp_delta) if temp_delta > 0.1 else 0
    effective_tau = base_tau / max(1.0, 1 + gain_correction)
    residual = 0.3
    predicted_hours = (
        effective_tau * math.log(temp_delta / residual) if temp_delta > residual else 0
    )
    tau_txt = js_to_fixed(effective_tau, 0)
    if predicted_hours > 2.0 and temp_delta > 1.0:
        return {
            "adjustment": 0.5,
            "reason": f"Thermal: τ={tau_txt}h (corr.), {js_to_fixed(predicted_hours, 1)}h to target → +0.5°C boost",
            "priority": "medium",
        }
    if predicted_hours < 0.5 and temp_delta < 0.5:
        return {
            "adjustment": -0.3,
            "reason": f"Thermal: τ={tau_txt}h (corr.), approaching target → -0.3°C slowdown",
            "priority": "medium",
        }
    return {
        "adjustment": 0,
        "reason": f"Thermal: τ={tau_txt}h (corr.), maintain",
        "priority": "low",
    }


def p_int_period(hour: int) -> tuple[str, float]:
    """Display period (``night``/``day``/``evening``) and P_int multiplier for an hour."""
    if hour >= 23 or hour < 6:
        return "night", 0.4
    if hour >= 18:
        return "evening", 1.8
    return "day", 1.0


# --------------------------------------------------------------------------- milestone
@dataclass(slots=True)
class MilestoneTracker:
    """Fires once when the confidence crosses 70 % (ADR-062 A6); ``fired`` is persisted."""

    last_confidence: float | None = None
    fired: bool = False

    def update(self, confidence: float) -> bool:
        """Record a confidence; True when the milestone event must fire now."""
        previous = self.last_confidence
        self.last_confidence = confidence
        if (
            previous is not None
            and previous < MILESTONE_CONFIDENCE <= confidence
            and not self.fired
        ):
            self.fired = True
            return True
        return False

    def clear(self, confidence: float) -> None:
        """After a reset or soft reset the milestone may fire again."""
        self.last_confidence = confidence
        self.fired = False


def milestone_event(model: BuildingModel) -> dict[str, Any]:
    """``learning_milestone_reached`` event payload."""
    return {
        "type": "learning_milestone_reached",
        "confidence": model.confidence,
        "milestone": "70%",
        "thermal_mass": model.C,
        "time_constant": model.tau,
    }


# --------------------------------------------------------------------------- orchestration
@dataclass(slots=True)
class CollectResult:
    """Outcome of one :meth:`BuildingModelSampler.collect` cycle."""

    accepted: bool
    blocking_reason: str | None
    blocking_reason_key: str | None
    events: list[dict[str, Any]] = field(default_factory=list)
    dirty: set[str] = field(default_factory=set)
    entities_changed: bool = False


def _setting(settings: Mapping[str, Any], key: str, default: Any) -> Any:
    value = settings.get(key)
    return default if value is None else value


class BuildingModelSampler:
    """Building-model service without timers or storage (see module docstring)."""

    def __init__(
        self,
        settings: Mapping[str, Any],
        time_zone: str = "UTC",
        heat_pump_mode: object = None,
    ) -> None:
        """Create the learner from the settings (profile, forgetting factor, dynamic P_int)."""
        self._time_zone = time_zone
        self.emitter = EmitterDelayTracker(settings, heat_pump_mode)
        self.learner = self._new_learner(settings)
        self.power_history = HeatingPowerHistory()
        self.model_history = ModelHistory()
        self.milestone = MilestoneTracker()
        self.last_blocking_reason: str | None = None
        self.last_blocking_reason_key: str | None = None
        self.blocking_streak = 0

    def _new_learner(self, settings: Mapping[str, Any]) -> BuildingModelLearner:
        return BuildingModelLearner(
            BuildingModelConfig(
                forgetting_factor=_setting(settings, "building_model_forgetting_factor", 0.999),
                initial_covariance=100,
                min_samples_for_confidence=MIN_SAMPLES,
                building_profile=settings.get("building_profile") or "average",
                enable_dynamic_p_int=_setting(settings, "enable_dynamic_pint", True),
                time_zone=self._time_zone,
                emitter_delay_minutes=self.emitter.get_delay_minutes(),
            )
        )

    # ------------------------------------------------------------------ persistence
    def restore(
        self, stored: Mapping[str, Any], settings: Mapping[str, Any], heat_pump_mode: object = None
    ) -> set[str]:
        """Restore from ``{store_key: value}``; returns the keys that must be written back."""
        dirty: set[str] = set()
        state = stored.get(STORE_KEY_STATE)
        if state:
            result = self.learner.restore_state(state)
            if not result.restored:
                _LOGGER.warning(
                    "Building model state rejected on restore: %s", "; ".join(result.reasons)
                )
        self.power_history.restore_state(stored.get(STORE_KEY_POWER_HISTORY))
        self.model_history.restore_state(stored.get(STORE_KEY_MODEL_HISTORY))
        self.emitter.restore(stored.get(STORE_KEY_EMITTER_DELAY))
        self.emitter.refresh_start(settings, heat_pump_mode)
        self.milestone.fired = bool(stored.get(STORE_KEY_MILESTONE))
        dirty |= self._apply_emitter_delay(settings.get("building_profile") or "average")
        self.milestone.last_confidence = self.learner.get_model().confidence
        return dirty

    def get_store_values(self) -> dict[str, Any]:
        """All persisted values by store key."""
        return {
            STORE_KEY_STATE: self.learner.get_state(),
            STORE_KEY_MILESTONE: self.milestone.fired,
            STORE_KEY_POWER_HISTORY: self.power_history.get_state(),
            STORE_KEY_MODEL_HISTORY: self.model_history.get_state(),
            STORE_KEY_EMITTER_DELAY: self.emitter.get_state(),
        }

    to_dict = get_store_values

    # ------------------------------------------------------------------ cycle
    def _milestone_events(self) -> list[dict[str, Any]]:
        model = self.learner.get_model()
        return [milestone_event(model)] if self.milestone.update(model.confidence) else []

    def collect(
        self,
        inputs: SampleInputs,
        now_ms: float,
        settings: Mapping[str, Any],
        heat_pump_mode: object = None,
    ) -> CollectResult:
        """One 5-minute collection cycle (TS ``collectAndLearn``)."""
        gate = gate_sample(inputs, now_ms)
        result = CollectResult(accepted=False, blocking_reason=None, blocking_reason_key=None)
        try:
            if gate.measurement is None:
                self.last_blocking_reason = gate.blocking_reason
                self.last_blocking_reason_key = gate.blocking_reason_key
                result.events += self._milestone_events()
                result.entities_changed = True
                return result

            measurement = gate.measurement
            self.learner.add_measurement(measurement)
            result.accepted = True

            delay = self.emitter.add_sample(
                EmitterDelaySample(
                    timestamp=measurement.timestamp,
                    t_indoor=measurement.t_indoor,
                    t_outdoor=measurement.t_outdoor,
                    p_heating=measurement.p_heating,
                    solar_radiation=measurement.solar_radiation,
                    p_int_multiplier=self.learner.p_int_multiplier_at(measurement.timestamp),
                ),
                settings,
                heat_pump_mode,
            )
            if delay.row_added:
                result.dirty.add(STORE_KEY_EMITTER_DELAY)
            if delay.delay_changed:
                changed = self._apply_emitter_delay(settings.get("building_profile") or "average")
                if changed:
                    result.dirty |= changed
                    result.events += self._milestone_events()
                    result.entities_changed = True

            if self.power_history.add_sample(measurement.timestamp, gate.heat_pump_power_kw):
                result.dirty.add(STORE_KEY_POWER_HISTORY)
            if self.model_history.add_sample(measurement.timestamp, self.learner.get_model()):
                result.dirty.add(STORE_KEY_MODEL_HISTORY)

            self.last_blocking_reason = None
            self.last_blocking_reason_key = None
            result.dirty.add(STORE_KEY_STATE)
            if self.learner.sample_count % 10 == 0:
                result.events += self._milestone_events()
                result.entities_changed = True
            return result
        finally:
            if not result.accepted:
                self.learner.interrupt_window()
                self.emitter.interrupt()
                if self.last_blocking_reason_key is not None:
                    self.blocking_streak += 1
            else:
                self.blocking_streak = 0
            result.blocking_reason = self.last_blocking_reason
            result.blocking_reason_key = self.last_blocking_reason_key
            if result.events:
                result.dirty.add(STORE_KEY_MILESTONE)

    # ------------------------------------------------------------------ settings / resets
    def _apply_emitter_delay(self, profile: str) -> set[str]:
        restart = self.learner.apply_emitter_delay(self.emitter.get_delay_minutes(), profile)
        if not restart:
            return set()
        _LOGGER.debug(
            "Building model soft reset to %s after emitter delay change (%s)", profile, restart
        )
        self.milestone.clear(self.learner.get_model().confidence)
        return {STORE_KEY_STATE, STORE_KEY_MILESTONE}

    def apply_learning_settings(
        self,
        new_settings: Mapping[str, Any],
        changed_keys: list[str],
        heat_pump_mode: object = None,
    ) -> set[str]:
        """Apply changed learning settings directly (ADR-062 A5); returns store keys to write."""
        dirty: set[str] = set()
        if any(key in changed_keys for key in EMITTER_DELAY_SETTING_KEYS):
            if self.emitter.refresh_start(new_settings, heat_pump_mode):
                dirty |= self._apply_emitter_delay(
                    new_settings.get("building_profile") or "average"
                )
            dirty.add(STORE_KEY_EMITTER_DELAY)
        if "building_model_forgetting_factor" in changed_keys:
            self.learner.set_forgetting_factor(
                _setting(new_settings, "building_model_forgetting_factor", 0.999)
            )
        if "enable_dynamic_pint" in changed_keys:
            enabled = bool(_setting(new_settings, "enable_dynamic_pint", True))
            profile = new_settings.get("building_profile") or "average"
            own_reset = "building_profile" not in changed_keys
            if self.learner.set_dynamic_p_int(enabled, profile, own_reset):
                if own_reset:
                    self.milestone.clear(self.learner.get_model().confidence)
                    dirty.add(STORE_KEY_MILESTONE)
                dirty.add(STORE_KEY_STATE)
        return dirty

    def soft_reset(self, profile: str) -> set[str]:
        """Profile change: soft reset the learner and clear the model history."""
        self.learner.soft_reset(profile)
        self.milestone.clear(self.learner.get_model().confidence)
        self.model_history.clear()
        return {STORE_KEY_STATE, STORE_KEY_MILESTONE, STORE_KEY_MODEL_HISTORY}

    def reset(self, settings: Mapping[str, Any]) -> set[str]:
        """Full reset to the profile defaults (the emitter delay and power history survive)."""
        self.learner = self._new_learner(settings)
        self.milestone.clear(self.learner.get_model().confidence)
        self.model_history.clear()
        return {STORE_KEY_STATE, STORE_KEY_MILESTONE, STORE_KEY_MODEL_HISTORY}

    # ------------------------------------------------------------------ pre-heat
    def get_pre_heat_model(self, now_ms: float) -> ModelParameters:
        """Day mean of the model (G19), or the momentary model while the day is not full."""
        mean = self.model_history.get_mean(now_ms)
        if mean is not None:
            return mean
        model = self.learner.get_model()
        return ModelParameters(C=model.C, UA=model.UA, p_int=model.p_int)

    def get_pre_heat_conditions(
        self, now_ms: float, outdoor_temp: float | None
    ) -> PreHeatConditions | None:
        """Conditions for the physical pre-heat estimate (G14), or ``None``."""
        max_kw = self.power_history.get_max_hourly_mean_kw(now_ms)
        if max_kw is None or outdoor_temp is None:
            return None
        model = self.get_pre_heat_model(now_ms)
        return PreHeatConditions(
            UA=model.UA, p_int=model.p_int, outdoor_temp=outdoor_temp, max_heating_power_kw=max_kw
        )

    # ------------------------------------------------------------------ diagnostics
    def get_diagnostic_status(
        self, enabled: bool, indoor_temp: float | None, outdoor_temp: float | None
    ) -> dict[str, Any]:
        """TS ``getDiagnosticStatus()`` (input for insights and the diagnostics sensor)."""
        model = self.learner.get_model()
        sample_count = self.learner.sample_count
        reason = self.last_blocking_reason
        key = self.last_blocking_reason_key
        if not enabled:
            reason, key = "Learning disabled in settings", "building_model.blocked_disabled"
        elif reason is None:
            if indoor_temp is None:
                reason = "No indoor temperature (external sensor flow not running)"
                key = "building_model.blocked_no_indoor_temp"
            elif outdoor_temp is None:
                reason = "No outdoor temperature (ambient sensor not available)"
                key = "building_model.blocked_no_outdoor_temp"
            elif sample_count < 10:
                reason = f"Collecting initial samples ({sample_count}/10)"
        is_default = abs(model.tau - 50) < 0.5 and sample_count < 10
        return {
            "enabled": enabled,
            "hasIndoorTemp": indoor_temp is not None,
            "hasOutdoorTemp": outdoor_temp is not None,
            "indoorTempValue": indoor_temp,
            "outdoorTempValue": outdoor_temp,
            "sampleCount": sample_count,
            "confidence": model.confidence,
            "tau": model.tau,
            "lastUpdateSamples": sample_count % 10,
            "isDefault": is_default,
            "blockingReason": reason,
            "blockingReasonKey": key,
            "predictionRmse24h": self.learner.get_prediction_rmse_24h(),
            "blockingStreak": self.blocking_streak,
            "blockingTransient": is_transient_blocking_key(key),
        }

    def get_diagnostics(
        self, status: Mapping[str, Any], min_confidence: float, now_ms: float
    ) -> dict[str, Any]:
        """TS ``getDiagnostics()`` JSON (``timestampReadable`` is ISO-8601 instead of nl-NL)."""
        state = self.learner.get_state()
        model = self.learner.get_model()
        if not status["enabled"]:
            learning_status = "disabled"
        elif should_show_blocked(status):
            learning_status = "insufficient_data"
        elif status["isDefault"] or status["confidence"] < min_confidence:
            learning_status = "learning"
        else:
            learning_status = "converged"

        p_trace = 0.0
        for i, row in enumerate(state["P"]):
            p_trace = p_trace + row[i]
        source = "default" if status["isDefault"] else "learned"
        sample_count = status["sampleCount"]

        recommendations: list[str] = []
        reason = status["blockingReason"]
        if reason:
            if "indoor temperature" in reason:
                recommendations.append("Configure indoor temperature sensor in device settings")
            if "outdoor temperature" in reason:
                recommendations.append("Check ambient temperature sensor availability")
            if "disabled" in reason:
                recommendations.append("Enable building model learning in advanced settings")
            if "initial samples" in reason:
                recommendations.append(
                    f"Wait for {10 - sample_count} more samples ({(10 - sample_count) * 5} minutes)"
                )

        warnings: list[str] = []
        if model.C <= 0 or model.C > 100:
            warnings.append(
                f"⚠️ Unrealistic thermal mass C={js_to_fixed(model.C, 1)} kWh/°C (expected 0-100)"
            )
        if model.UA <= 0 or model.UA > 2:
            warnings.append(
                f"⚠️ Unrealistic heat loss UA={js_to_fixed(model.UA, 3)} kW/°C (expected 0-2)"
            )
        if model.tau < 0:
            warnings.append(
                f"🚨 CRITICAL: Negative time constant τ={js_to_fixed(model.tau, 1)}h indicates RLS corruption"
            )
        elif model.tau > 500:
            warnings.append(
                f"⚠️ Unrealistic time constant τ={js_to_fixed(model.tau, 1)}h (expected 0-500)"
            )
        initial = RLS_COVARIANCE["INITIAL"]
        if p_trace > 4 * initial or p_trace <= 0:
            warnings.append(
                f"⚠️ P matrix trace={js_to_fixed(p_trace, 1)} outside valid range (0, {4 * initial}]"
                " - possible RLS state corruption"
            )
        elif state["sampleCount"] > 1 and p_trace > RLS_COVARIANCE["TRACE_MAX"]:
            warnings.append(
                f"⚠️ P matrix trace={js_to_fixed(p_trace, 1)} > 4 after updates"
                " - state may predate covariance bounding"
            )
        elif state["sampleCount"] > 1 and p_trace < RLS_COVARIANCE["TRACE_HEALTHY_MIN"]:
            warnings.append("⚠️ P matrix trace at floor - algorithm may be over-confident")
        excitation = self.learner.get_excitation_diagnostics()
        if excitation["consecutiveReverts"] >= 10:
            warnings.append(
                f"⚠️ RLS parameters pinned against physical bounds ({excitation['consecutiveReverts']} "
                "consecutive reverts) - model may not be learning effectively (poor excitation)"
            )

        def num(value: float, digits: int) -> float:
            return float(js_to_fixed(value, digits)) if math.isfinite(value) else value

        next_samples = 10 - status["lastUpdateSamples"]
        return {
            "timestamp": now_ms,
            "timestampReadable": datetime.fromtimestamp(now_ms / 1000, tz=UTC).isoformat(),
            "enabled": status["enabled"],
            "status": learning_status,
            "dataAvailability": {
                "hasIndoorTemp": status["hasIndoorTemp"],
                "hasOutdoorTemp": status["hasOutdoorTemp"],
                "indoorTempValue": status["indoorTempValue"],
                "outdoorTempValue": status["outdoorTempValue"],
            },
            "learning": {
                "samplesCollected": sample_count,
                "confidence": status["confidence"],
                "isDefault": status["isDefault"],
                "blockingReason": reason,
                "blockingStreak": status["blockingStreak"],
                "blockingTransient": status["blockingTransient"],
                "nextUpdateIn": {"samples": next_samples, "minutes": next_samples * 5},
            },
            "parameters": {
                "tau": {
                    "value": num(model.tau, 1),
                    "unit": "hours",
                    "source": source,
                    "description": "Time constant (thermal inertia)",
                },
                "C": {
                    "value": num(model.C, 1),
                    "unit": "kWh/°C",
                    "source": source,
                    "description": "Thermal mass (heat capacity)",
                },
                "UA": {
                    "value": num(model.UA, 3),
                    "unit": "kW/°C",
                    "source": source,
                    "description": "Heat loss coefficient",
                },
                "g": {
                    "value": num(model.g, 3),
                    "unit": "dimensionless",
                    "source": source,
                    "description": "Solar gain factor",
                },
                "pInt": {
                    "value": num(model.p_int, 2),
                    "unit": "kW",
                    "source": source,
                    "description": "Internal heat gains",
                },
            },
            "rlsState": {
                "theta": [num(v, 6) for v in state["theta"]],
                "P_diag": [num(row[i], 3) for i, row in enumerate(state["P"])],
                "P_trace": num(p_trace, 1),
                "sampleCount": state["sampleCount"],
                **excitation,
            },
            "emitterDelay": self.emitter.get_diagnostics(),
            "validation": {"parametersRealistic": not warnings, "warnings": warnings},
            "recommendations": recommendations,
        }
