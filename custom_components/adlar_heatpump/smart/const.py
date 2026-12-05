"""Constants and option definitions of the smart-features layer.

Option keys are the Homey device setting ids of drivers/intelligent-heat-pump/
driver.settings.compose.json (same keys, defaults and ranges), so the pure ``core/``
modules can read them unchanged. They are stored in ``entry.options`` grouped by
options-flow section; :func:`flatten_options` turns them back into one settings dict.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Final, Literal

from ..const import DOMAIN, EVENT_ADLAR as _EVENT_ADLAR

EVENT_ADLAR: Final = _EVENT_ADLAR

STORE_VERSION: Final = 1
# minor 2 (0.10.0): the adaptive state holds the self-tuning curve (``curve_autotune``)
STORE_MINOR_VERSION: Final = 2
# 2 (0.9.1): SCOP history dropped once (it was built from biased instantaneous samples)
# 3 (0.11.0): energy ledger (hourly heat / electricity buckets, heat produced) added
HISTORY_STORE_VERSION: Final = 3
SAVE_DELAY: Final = 60  # seconds (debounced Store writes)
HISTORY_SAVE_DELAY: Final = 600  # seconds (rolling COP + SCOP history Store)
# daily statistics for the weekly report (0.10.0)
STATS_STORE_VERSION: Final = 1
STATS_SAVE_DELAY: Final = 600  # seconds
STATS_INTERVAL: Final = timedelta(minutes=1)
# energy ledger (0.11.0): integration step of heat and electricity
LEDGER_INTERVAL: Final = timedelta(seconds=30)
# the ledger sensors (COP windows, heat produced) are republished at most this often: their
# attributes change on every tick while the compressor runs (state writes / recorder rows)
LEDGER_PUBLISH_INTERVAL_MS: Final = 5 * 60_000


def smart_store_key(entry_id: str) -> str:
    """Store key of the smart-features state."""
    return f"{DOMAIN}.{entry_id}.smart"


def history_store_key(entry_id: str) -> str:
    """Store key of the (large, slowly changing) rolling COP + SCOP history."""
    return f"{DOMAIN}.{entry_id}.history"


def stats_store_key(entry_id: str) -> str:
    """Store key of the daily statistics (weekly report, 60 days)."""
    return f"{DOMAIN}.{entry_id}.stats"


# Timer periods (same as the TS services)
ENERGY_TICK: Final = timedelta(seconds=10)  # ENERGY_TRACKING_INTERVAL_MS
COP_INTERVAL: Final = timedelta(seconds=30)  # COP_CALCULATION_INTERVAL_MS
ADAPTIVE_INTERVAL: Final = timedelta(minutes=5)
ADAPTIVE_FIRST_DELAY: Final = 1.0  # seconds after start (TS 1 s)
ADAPTIVE_RECONNECT_DELAY: Final = 3.0  # seconds after reconnect (TS 3 s)
BUILDING_INTERVAL: Final = timedelta(minutes=5)
INSIGHTS_INTERVAL: Final = timedelta(minutes=50)
IDLE_COP_INTERVAL: Final = timedelta(minutes=30)
DEFROST_REFRESH_INTERVAL: Final = timedelta(minutes=30)
SCOP_INTERVAL: Final = timedelta(hours=24)
FORECAST_INTERVAL: Final = timedelta(hours=1)
PERFORMANCE_INTERVAL: Final = timedelta(hours=1)
PERFORMANCE_FIRST_DELAY: Final = 120.0  # seconds (TS init report after 2 min)
DAILY_REPORT_HOUR: Final = 23

ROLLING_COP_UPDATE_MS: Final = 5 * 60 * 1000
# At most one rolling-COP point per 5 min: 30 days = 8640 points, under the 10_000 safety cap.
ROLLING_COP_SAMPLE_MS: Final = 5 * 60 * 1000
IDLE_COP_AFTER_MS: Final = 60 * 60 * 1000
COP_CHANGE_THRESHOLD: Final = 0.3
EXTERNAL_TTL_MS: Final = 60 * 60 * 1000  # DeviceConstants.EXTERNAL_DATA_TTL_MS
INDOOR_MIN: Final = -10.0
INDOOR_MAX: Final = 50.0

# Options-flow sections (the foundation owns "connection")
SECTION_SOURCES: Final = "sources"
SECTION_COP: Final = "cop"
SECTION_ADAPTIVE: Final = "adaptive"
SECTION_BUILDING: Final = "building_model"
SECTION_INSIGHTS: Final = "insights"
SECTION_WEATHER: Final = "weather_forecast"
SECTION_PRICING: Final = "pricing"
SECTION_COP_OPTIMIZER: Final = "cop_optimizer"
SECTION_WIND: Final = "wind"
SECTION_SOLAR: Final = "solar"
SECTION_ENERGY: Final = "energy"
SECTION_HOT_WATER: Final = "hot_water"

SMART_SECTIONS: Final = (
    SECTION_SOURCES,
    SECTION_COP,
    SECTION_ADAPTIVE,
    SECTION_BUILDING,
    SECTION_INSIGHTS,
    SECTION_WEATHER,
    SECTION_PRICING,
    SECTION_COP_OPTIMIZER,
    SECTION_WIND,
    SECTION_SOLAR,
    SECTION_ENERGY,
    SECTION_HOT_WATER,
)

# Source entity option keys
SOURCE_INDOOR: Final = "indoor_temperature"
SOURCE_OUTDOOR: Final = "outdoor_temperature"
SOURCE_POWER: Final = "power"
SOURCE_FLOW: Final = "flow"
SOURCE_WIND: Final = "wind_speed"
SOURCE_SOLAR_POWER: Final = "solar_power"
SOURCE_SOLAR_RADIATION: Final = "solar_radiation"
SOURCE_PRICE: Final = "electricity_price"

VALUE_KINDS: Final = (
    SOURCE_INDOOR,
    SOURCE_OUTDOOR,
    SOURCE_POWER,
    SOURCE_FLOW,
    SOURCE_WIND,
    SOURCE_SOLAR_POWER,
    SOURCE_SOLAR_RADIATION,
)

CONF_SOURCE_SUFFIX: Final = "_entity"


# option: power sensors (W / kW) added to the electricity of the system COP (0.11.0)
SYSTEM_EXTRA_POWER: Final = "system_extra_power_entities"


def source_option(kind: str) -> str:
    """Option key of the source entity for a value kind."""
    return f"{kind}{CONF_SOURCE_SUFFIX}"


# Smart feature groups (decided per entry from profile features + options)
GROUP_ENERGY: Final = "energy"
GROUP_COST: Final = "cost"
GROUP_COP: Final = "cop"
GROUP_ADAPTIVE: Final = "adaptive"
GROUP_BUILDING: Final = "building"
GROUP_INSIGHTS: Final = "insights"
GROUP_PRICE: Final = "price"
GROUP_FORECAST: Final = "forecast"
GROUP_DEFROST: Final = "defrost"
GROUP_REPORT: Final = "report"
GROUP_INDOOR: Final = "indoor"
# hot water COP estimate per heating cycle (DHW profiles with interval energy, e.g. Fjord)
GROUP_HOT_WATER_COP: Final = "hot_water_cop"
# energy-based COP of the ledger (0.11.0): Aurora always, Fjord with the hot water estimate
GROUP_LEDGER: Final = "ledger"
# space heating / hot water split of the ledger COP (Aurora heating a hot water tank)
GROUP_LEDGER_SPLIT: Final = "ledger_split"
# lifetime heat produced (Aurora; the Fjord has hot_water_heat_delivered)
GROUP_HEAT_PRODUCED: Final = "heat_produced"
# house-level COP of every adlar heat pump (on the first Aurora entry only)
GROUP_SYSTEM_COP: Final = "system_cop"

OptionKind = Literal["bool", "number", "select", "entity", "entities", "text"]


@dataclass(frozen=True, slots=True, kw_only=True)
class OptionDef:
    """One user option (Homey setting) of the smart features."""

    key: str
    section: str
    kind: OptionKind
    default: Any = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str | None = None
    options: tuple[str, ...] = ()
    # profile features of which at least one must be present to show the option
    features: frozenset[str] = frozenset({"adaptive"})
    # entity selector: allowed domains / device classes
    domains: tuple[str, ...] = ("sensor",)
    device_classes: tuple[str, ...] = ()


_FULL = frozenset({"adaptive"})
_ENERGY = frozenset({"adaptive", "energy"})
_DHW = frozenset({"dhw"})


def _n(  # noqa: PLR0917 - compact option table
    key: str,
    section: str,
    default: float,
    min_: float,
    max_: float,
    step: float,
    unit: str | None = None,
    features: frozenset[str] = _FULL,
) -> OptionDef:
    return OptionDef(
        key=key,
        section=section,
        kind="number",
        default=default,
        min=min_,
        max=max_,
        step=step,
        unit=unit,
        features=features,
    )


def _b(key: str, section: str, default: bool, features: frozenset[str] = _FULL) -> OptionDef:
    return OptionDef(key=key, section=section, kind="bool", default=default, features=features)


def _s(
    key: str, section: str, default: str, options: tuple[str, ...], features: frozenset[str] = _FULL
) -> OptionDef:
    return OptionDef(
        key=key, section=section, kind="select", default=default, options=options, features=features
    )


def _e(
    kind: str,
    domains: tuple[str, ...] = ("sensor", "input_number", "number"),
    device_classes: tuple[str, ...] = (),
    features: frozenset[str] = _FULL,
) -> OptionDef:
    return OptionDef(
        key=source_option(kind),
        section=SECTION_SOURCES,
        kind="entity",
        domains=domains,
        device_classes=device_classes,
        features=features,
    )


OPTION_DEFS: Final[tuple[OptionDef, ...]] = (
    # ---- source entities (replace the receive_external_* flow cards)
    _e(SOURCE_INDOOR, ("sensor", "input_number", "number", "climate"), ("temperature",)),
    _e(SOURCE_OUTDOOR, ("sensor", "input_number", "number", "weather"), ("temperature",)),
    _e(SOURCE_POWER, device_classes=("power",), features=_ENERGY),
    _e(SOURCE_FLOW, device_classes=("volume_flow_rate",)),
    _e(SOURCE_WIND, ("sensor", "input_number", "number", "weather"), ("wind_speed",)),
    _e(SOURCE_SOLAR_POWER, device_classes=("power",)),
    _e(SOURCE_SOLAR_RADIATION, device_classes=("irradiance",)),
    # "event": Octopus Energy day-rates events (see smart/price_source.py)
    _e(SOURCE_PRICE, ("sensor", "input_number", "number", "event"), (), features=_ENERGY),
    # extra electricity of the heating system for the system COP (0.11.0): pumps, backup heater
    OptionDef(
        key=SYSTEM_EXTRA_POWER,
        section=SECTION_SOURCES,
        kind="entities",
        domains=("sensor",),
        device_classes=("power",),
    ),
    # ---- COP
    _b("cop_calculation_enabled", SECTION_COP, True),
    _s(
        "cop_calculation_method",
        SECTION_COP,
        "auto",
        (
            "auto",
            "direct_thermal",
            "power_module",
            "refrigerant_circuit",
            "carnot_estimation",
            "valve_correlation",
            "temperature_difference",
        ),
    ),
    _b("cop_outlier_detection_enabled", SECTION_COP, True),
    _n("cop_min_threshold", SECTION_COP, 0.5, 0.1, 2.0, 0.1),
    _n("cop_max_threshold", SECTION_COP, 8.0, 4.0, 15.0, 0.5),
    # ---- adaptive control
    _b("adaptive_control_enabled", SECTION_ADAPTIVE, False),
    _s(
        "adaptive_control_mode",
        SECTION_ADAPTIVE,
        "classic",
        ("classic", "positional_radiator", "positional_floor", "positional_manual"),
    ),
    _n("adaptive_min_setpoint", SECTION_ADAPTIVE, 18, 15, 30, 1, "°C"),
    _n("adaptive_max_setpoint", SECTION_ADAPTIVE, 65, 25, 65, 1, "°C"),
    _s(
        "adaptive_curve_fixed",
        SECTION_ADAPTIVE,
        "none",
        ("none", *(f"hh{i}" for i in range(1, 9)), *(f"hl{i}" for i in range(1, 9))),
    ),
    # step 0.1 (0.10.0): the self-tuning curve moves the points in tenths of a degree
    _n("adaptive_curve_at_minus15", SECTION_ADAPTIVE, 45, 20, 65, 0.1, "°C"),
    _n("adaptive_curve_at_plus15", SECTION_ADAPTIVE, 30, 15, 50, 0.1, "°C"),
    _b("adaptive_curve_autotune", SECTION_ADAPTIVE, False),
    _n("adaptive_pos_kp", SECTION_ADAPTIVE, 3, 1, 8, 0.5),
    _n("adaptive_pos_ti", SECTION_ADAPTIVE, 3, 1, 12, 0.5, "h"),
    _n("adaptive_pi_kp", SECTION_ADAPTIVE, 5.0, 0.5, 10.0, 0.1),
    _n("adaptive_pi_ki", SECTION_ADAPTIVE, 1.5, 0.1, 5.0, 0.1),
    _n("adaptive_pi_deadband", SECTION_ADAPTIVE, 0.3, 0.1, 1.0, 0.1, "°C"),
    _b("adaptive_coast_enabled", SECTION_ADAPTIVE, True),
    _n("adaptive_cooldown_offset", SECTION_ADAPTIVE, 1, 0.5, 5, 0.5, "°C"),
    _n("adaptive_cooldown_hysteresis", SECTION_ADAPTIVE, 0.3, 0.1, 1.0, 0.1, "°C"),
    _n("adaptive_cooldown_strength", SECTION_ADAPTIVE, 0.8, 0.6, 0.95, 0.05),
    _n("priority_comfort", SECTION_ADAPTIVE, 50, 0, 100, 5, "%"),
    _n("priority_efficiency", SECTION_ADAPTIVE, 15, 0, 100, 5, "%"),
    _n("priority_cost", SECTION_ADAPTIVE, 15, 0, 100, 5, "%"),
    _n("priority_thermal", SECTION_ADAPTIVE, 20, 0, 50, 5, "%"),
    # ---- building model
    _b("building_model_enabled", SECTION_BUILDING, False),
    _n("building_model_forgetting_factor", SECTION_BUILDING, 0.999, 0.9985, 0.9995, 0.0005),
    _s("building_profile", SECTION_BUILDING, "average", ("light", "average", "heavy", "passive")),
    _s("building_model_emitter_type", SECTION_BUILDING, "auto", ("auto", "radiator", "floor")),
    _n("building_model_buffer_volume", SECTION_BUILDING, 0, 0, 2000, 10, "L"),
    _b("enable_dynamic_pint", SECTION_BUILDING, True),
    # ---- building insights
    _b("building_insights_enabled", SECTION_INSIGHTS, False),
    _n("insights_min_confidence", SECTION_INSIGHTS, 70, 50, 90, 5, "%"),
    # ---- weather forecast (lat/lon defaults come from hass.config, see default_settings)
    _b("enable_weather_forecast", SECTION_WEATHER, False),
    _n("forecast_location_lat", SECTION_WEATHER, 52.37, -90, 90, 0.01),
    _n("forecast_location_lon", SECTION_WEATHER, 4.9, -180, 180, 0.01),
    # ---- energy prices
    _b("price_optimizer_enabled", SECTION_PRICING, False),
    _s(
        "price_calculation_mode",
        SECTION_PRICING,
        "all_in",
        ("market", "market_plus", "all_in"),
        features=_ENERGY,
    ),
    _n("supplier_fee_inc_vat", SECTION_PRICING, 0.0182, 0, 0.5, 0.0001, features=_ENERGY),
    _n("electricity_tax_inc_vat", SECTION_PRICING, 0.11085, 0, 0.5, 0.0001, features=_ENERGY),
    _n("vat_percentage", SECTION_PRICING, 21, 0, 30, 1, "%", features=_ENERGY),
    _s("price_threshold_mode", SECTION_PRICING, "auto", ("auto", "fixed")),
    _n("price_threshold_very_low", SECTION_PRICING, 0.04, -0.1, 0.3, 0.01),
    _n("price_threshold_low", SECTION_PRICING, 0.06, -0.05, 0.3, 0.01),
    _n("price_threshold_normal", SECTION_PRICING, 0.10, 0.0, 0.3, 0.01),
    _n("price_threshold_high", SECTION_PRICING, 0.12, 0.0, 0.5, 0.01),
    _n("price_max_preheat_offset", SECTION_PRICING, 1.5, 0.0, 3.0, 0.5, "°C"),
    _n("daily_cost_threshold", SECTION_PRICING, 10, 1, 50, 0.5),
    _n("adaptive_price_block_hours", SECTION_PRICING, 4, 1, 12, 1, "h"),
    _n("adaptive_price_warning_hours", SECTION_PRICING, 2, 1, 4, 1, "h"),
    _n("adaptive_price_trend_hours", SECTION_PRICING, 6, 3, 24, 1, "h"),
    _n("cheap_hours_per_day", SECTION_PRICING, 3, 1, 12, 1, "h", features=_ENERGY),
    _b("cheap_hours_contiguous", SECTION_PRICING, False, features=_ENERGY),
    # ---- COP optimizer
    _b("cop_optimizer_enabled", SECTION_COP_OPTIMIZER, False),
    _n("cop_min_acceptable", SECTION_COP_OPTIMIZER, 2.5, 1.5, 4.0, 0.1),
    _n("cop_target", SECTION_COP_OPTIMIZER, 3.5, 2.0, 5.0, 0.1),
    _s(
        "cop_strategy",
        SECTION_COP_OPTIMIZER,
        "balanced",
        ("conservative", "balanced", "aggressive"),
    ),
    # ---- wind correction
    _b("wind_correction_enabled", SECTION_WIND, False),
    _n("wind_max_correction", SECTION_WIND, 3.0, 0.5, 5.0, 0.5, "°C"),
    # ---- solar radiation source
    _n("solar_panel_wp", SECTION_SOLAR, 0, 0, 50000, 10, "Wp"),
    _n("solar_panel_efficiency", SECTION_SOLAR, 0.85, 0.5, 1.0, 0.01),
    # ---- energy tracking (replaces per-Flow arguments of the Homey triggers)
    _n("daily_consumption_threshold_kwh", SECTION_ENERGY, 50, 1, 500, 1, "kWh", features=_ENERGY),
    OptionDef(
        key="power_thresholds",
        section=SECTION_ENERGY,
        kind="text",
        default="",
        features=_ENERGY,
    ),
    # ---- hot water estimate (profiles with a DHW tank temperature)
    _n("tank_volume_l", SECTION_HOT_WATER, 200, 50, 500, 10, "L", features=_DHW),
    _n("cold_water_temp", SECTION_HOT_WATER, 10, 0, 25, 1, "°C", features=_DHW),
    _n("shower_temp", SECTION_HOT_WATER, 40, 35, 45, 1, "°C", features=_DHW),
    _n("shower_flow_lpm", SECTION_HOT_WATER, 8, 4, 20, 0.5, "L/min", features=_DHW),
    _n("shower_minutes", SECTION_HOT_WATER, 8, 2, 30, 1, "min", features=_DHW),
)

OPTIONS_BY_KEY: Final = {opt.key: opt for opt in OPTION_DEFS}


def options_for(features: frozenset[str] | set[str]) -> list[OptionDef]:
    """Options relevant for a profile."""
    return [opt for opt in OPTION_DEFS if opt.features & features]


def default_settings(
    latitude: float | None = None, longitude: float | None = None
) -> dict[str, Any]:
    """Defaults of every option (forecast location defaults to the HA home location)."""
    defaults = {opt.key: opt.default for opt in OPTION_DEFS}
    if latitude is not None:
        defaults["forecast_location_lat"] = round(latitude, 2)
    if longitude is not None:
        defaults["forecast_location_lon"] = round(longitude, 2)
    return defaults


def flatten_options(
    options: Mapping[str, Any], latitude: float | None = None, longitude: float | None = None
) -> dict[str, Any]:
    """Merge the option sections into one settings dict with defaults filled in."""
    settings = default_settings(latitude, longitude)
    for section in SMART_SECTIONS:
        values = options.get(section)
        if isinstance(values, Mapping):
            settings.update({k: v for k, v in values.items() if v is not None})
    return settings


def parse_power_thresholds(text: Any) -> list[float]:
    """Parse "1500, 3000" (W) into a list of positive thresholds."""
    if not isinstance(text, str):
        return []
    values: list[float] = []
    for part in text.replace(";", ",").split(","):
        item = part.strip()
        if not item:
            continue
        try:
            value = float(item)
        except ValueError:
            continue
        if value > 0:
            values.append(value)
    return values


# English texts for notifications / blocked reasons that the core returns as Homey
# translation keys (locales/en.json). Shown in persistent notifications and insight texts.
CORE_TEXTS: Final[dict[str, str]] = {
    "adaptive_control.indoor_unchanged_warn": (
        "The indoor temperature has been the same value for 12 hours. "
        "Check the sensor that provides it."
    ),
    "adaptive_control.indoor_unchanged_stale": (
        "The indoor temperature has not changed for 24 hours. The adaptive control no longer "
        "corrects on it and the building model has stopped learning, until a different value arrives."
    ),
    "adaptive_control.indoor_changed_again": (
        "The indoor temperature is changing again. The adaptive control and the building model "
        "use it again."
    ),
    "building_model.blocked_prefix": "Blocked",
    "building_model.blocked_no_indoor_temp": "No indoor temp",
    "building_model.blocked_indoor_temp_unchanged": "Indoor temp unchanged",
    "building_model.blocked_no_outdoor_temp": "No outdoor temp",
    "building_model.blocked_no_power": "No power data",
    "building_model.blocked_disabled": "Disabled",
    "building_model.blocked_dhw_mode": "Not in heating mode",
    "building_model.blocked_defrost": "Defrost active",
    "building_model.blocked_no_cop": "No COP measurement",
    "building_model.blocked_dhw_active": "Hot water heating",
    "building_model.blocked_aux_heating": "Auxiliary heating active",
}


def core_text(key: str) -> str:
    """Translate a core (Homey locale) key to English; unknown keys are returned as-is."""
    return CORE_TEXTS.get(key, key)


COP_METHOD_STATES: Final = (
    "direct_thermal",
    "carnot_estimation",
    "temperature_difference",
    "refrigerant_circuit",
    "valve_correlation",
    "power_module",
    "power_estimation",
    "insufficient_data",
    "idle_mode",
    "disabled",
)

COP_TREND_STATES: Final = (
    "strong_improvement",
    "moderate_improvement",
    "slight_improvement",
    "significant_decline",
    "moderate_decline",
    "slight_decline",
    "stable",
)

PRICE_CATEGORY_STATES: Final = ("very_low", "low", "normal", "high", "very_high")
