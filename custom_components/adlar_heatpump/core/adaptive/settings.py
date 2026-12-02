"""Settings resolution for adaptive control.

Ports of lib/shared/adaptive/setpoint-range.ts, lib/shared/adaptive/pi-controller-settings.ts and
lib/shared/adaptive/optimizer-settings.ts (Homey settings migrations are not ported).
"""

from __future__ import annotations

from collections.abc import Callable
import math
from typing import Literal, TypedDict

from ..util.jscompat import is_js_number, js_fixed_number, js_min

# ============================================================================
# setpoint-range.ts
# ============================================================================

SETPOINT_RANGE_MIN_GAP = 2
_HEATING_LIMIT_PLAUSIBLE_MIN_C = 10
_HEATING_LIMIT_PLAUSIBLE_MAX_C = 85

SetpointLimitSource = Literal["register", "heat_pump", "setting"]


class WaterTempLimits(TypedDict):
    """A water temperature range in degC."""

    min: float
    max: float


class EffectiveSetpointRange(TypedDict):
    """Effective range plus the layer that determines each bound."""

    min: float
    max: float
    minSource: str
    maxSource: str


def is_setpoint_range_valid(min_setpoint: float, max_setpoint: float) -> bool:
    """Return True when the maximum lies at least SETPOINT_RANGE_MIN_GAP above the minimum."""
    return max_setpoint >= min_setpoint + SETPOINT_RANGE_MIN_GAP


def resolve_max_setpoint(configured: float | None, hard_max: float) -> float:
    """Return configured maximum, never above the hard maximum; missing -> hard maximum."""
    return js_min(hard_max, configured if configured is not None else hard_max)


def plausible_heating_limits(
    min_value: float | None, max_value: float | None
) -> WaterTempLimits | None:
    """Heating limits read from the heat pump, or None when missing or implausible."""
    if (
        min_value is None
        or max_value is None
        or not math.isfinite(min_value)
        or not math.isfinite(max_value)
    ):
        return None
    if (
        min_value >= max_value
        or min_value < _HEATING_LIMIT_PLAUSIBLE_MIN_C
        or max_value > _HEATING_LIMIT_PLAUSIBLE_MAX_C
    ):
        return None
    return {"min": js_fixed_number(min_value, 1), "max": js_fixed_number(max_value, 1)}


def resolve_effective_range(
    register: WaterTempLimits, heat_pump: WaterTempLimits | None, setting: WaterTempLimits
) -> EffectiveSetpointRange:
    """Intersection of register range, heat pump limits and user settings (innermost wins ties)."""
    layers: list[tuple[str, WaterTempLimits]] = [("setting", setting)]
    if heat_pump:
        layers.append(("heat_pump", heat_pump))
    layers.append(("register", register))

    min_source, min_value = layers[0][0], layers[0][1]["min"]
    max_source, max_value = layers[0][0], layers[0][1]["max"]
    for source, limits in layers[1:]:
        if limits["min"] > min_value:
            min_source, min_value = source, limits["min"]
        if limits["max"] < max_value:
            max_source, max_value = source, limits["max"]
    return {"min": min_value, "max": max_value, "minSource": min_source, "maxSource": max_source}


# ============================================================================
# pi-controller-settings.ts
# ============================================================================

DEFAULT_PI_KP = 5.0
DEFAULT_PI_KI = 1.5
DEFAULT_PI_DEADBAND = 0.3


def _in_range_or(value: object, low: float, high: float, fallback: float) -> float:
    if is_js_number(value) and math.isfinite(value) and low <= value <= high:  # type: ignore[arg-type, operator]
        return value  # type: ignore[return-value]
    return fallback


def resolve_pi_kp(value: object) -> float:
    """Return setting adaptive_pi_kp (0.1-10, default 5.0)."""
    return _in_range_or(value, 0.1, 10, DEFAULT_PI_KP)


def resolve_pi_ki(value: object) -> float:
    """Return setting adaptive_pi_ki (0.1-10, default 1.5)."""
    return _in_range_or(value, 0.1, 10, DEFAULT_PI_KI)


def resolve_pi_deadband(value: object) -> float:
    """Return setting adaptive_pi_deadband in degC (0.1-2, default 0.3)."""
    return _in_range_or(value, 0.1, 2, DEFAULT_PI_DEADBAND)


class PiControllerSettings(TypedDict):
    """The three Classic PI settings as the controller takes them."""

    Kp: float
    Ki: float
    deadband: float


def resolve_pi_controller_settings(get_setting: Callable[[str], object]) -> PiControllerSettings:
    """Resolve the PI controller settings from device settings."""
    return {
        "Kp": resolve_pi_kp(get_setting("adaptive_pi_kp")),
        "Ki": resolve_pi_ki(get_setting("adaptive_pi_ki")),
        "deadband": resolve_pi_deadband(get_setting("adaptive_pi_deadband")),
    }


# ============================================================================
# optimizer-settings.ts
# ============================================================================

CopStrategy = Literal["conservative", "balanced", "aggressive"]

DEFAULT_COP_MIN_ACCEPTABLE = 2.5
DEFAULT_COP_TARGET = 3.5
DEFAULT_COP_STRATEGY: CopStrategy = "balanced"
DEFAULT_MAX_PREHEAT_OFFSET = 1.5
_COP_STRATEGIES: tuple[CopStrategy, ...] = ("conservative", "balanced", "aggressive")


def _number_or(value: object, fallback: float) -> float:
    if is_js_number(value) and math.isfinite(value):  # type: ignore[arg-type]
        return value  # type: ignore[return-value]
    return fallback


def resolve_cop_min_acceptable(value: object) -> float:
    """Return setting cop_min_acceptable (default 2.5)."""
    return _number_or(value, DEFAULT_COP_MIN_ACCEPTABLE)


def resolve_cop_target(value: object) -> float:
    """Return setting cop_target (default 3.5)."""
    return _number_or(value, DEFAULT_COP_TARGET)


def resolve_cop_strategy(value: object) -> CopStrategy:
    """Return setting cop_strategy (default 'balanced')."""
    for strategy in _COP_STRATEGIES:
        if strategy == value:
            return strategy
    return DEFAULT_COP_STRATEGY


def resolve_max_pre_heat_offset(value: object) -> float:
    """Return setting price_max_preheat_offset; never negative (default 1.5)."""
    return max(0, _number_or(value, DEFAULT_MAX_PREHEAT_OFFSET))


class CopOptimizerSettings(TypedDict):
    """COP settings as the optimizer takes them at construction."""

    minAcceptableCOP: float
    targetCOP: float
    strategy: str


def resolve_cop_optimizer_settings(get_setting: Callable[[str], object]) -> CopOptimizerSettings:
    """Resolve the COP optimizer settings from device settings."""
    return {
        "minAcceptableCOP": resolve_cop_min_acceptable(get_setting("cop_min_acceptable")),
        "targetCOP": resolve_cop_target(get_setting("cop_target")),
        "strategy": resolve_cop_strategy(get_setting("cop_strategy")),
    }
