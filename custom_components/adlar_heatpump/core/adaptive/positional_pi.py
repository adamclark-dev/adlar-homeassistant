"""Port of lib/shared/adaptive/positional-pi-controller.ts (ADR-065 positional PI + curve helpers).

recommendation = round(clamp(basis + correction, setpoint range))
u = clamp(Kp*e + I, +-Umax)          e = desired indoor - indoor (degC)
I = clamp(I + Ki*e, +-Imax) per cycle  Ki = Kp / (Ti in cycles)

Data structures that the TypeScript code passes around as JSON-like objects keep their TS keys
(``tiHours``, ``atMinus15``, ``holdReason``) so diagnostics stay identical; the Python API itself
is snake_case.

Additions without a TS original (0.12.0): hold reason ``"price_shift"`` (the heating hub's
cheap-rate room-target shift, passed as ``pause`` by the adaptive cycle) and
:func:`combine_target_shifts` (price optimizer shift vs. hub price shift: the larger magnitude
wins, the two are never summed).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Literal, TypedDict

from ..util.jscompat import is_js_number, js_clamp, js_max, js_min, js_round

IntegralHoldReason = Literal[
    "small_error", "flow_behind", "at_limit", "coast", "defrost", "dhw", "price_shift"
]
IntegralPauseReason = Literal["coast", "defrost", "dhw", "price_shift"]
ControlMode = Literal["classic", "positional"]
EmitterType = Literal["radiator", "floor", "manual"]
BasisSource = Literal["heat_pump_curve", "app_curve", "flat"]


class AppCurve(TypedDict):
    """App heating curve (supply temperature at -15 and +15 degrees outdoor)."""

    atMinus15: float
    atPlus15: float


class CurveBasis(TypedDict):
    """Supply-temperature basis and where it came from."""

    value: float
    source: str


class SetpointRange(TypedDict):
    """Allowed setpoint range."""

    min: float
    max: float


class PositionalPIParams(TypedDict):
    """Positional PI tuning parameters."""

    kp: float
    tiHours: float


class PositionalPIStep(TypedDict):
    """Result of one positional PI step."""

    error: float
    p: float
    i: float
    u: float
    integrated: bool
    holdReason: str | None


class ControlParams(TypedDict):
    """Control parameters of an emitter preset."""

    mode: str
    emitter: str
    source: str
    kp: float
    tiHours: float
    coastEnabled: bool


class EmitterPreset(TypedDict):
    """Preset control parameters for an emitter type."""

    kp: float
    tiHours: float
    coastEnabled: bool


@dataclass(frozen=True, slots=True)
class PositionalPIOptions:
    """Tuning limits of the positional PI (TS ``PositionalPIOptions`` with defaults)."""

    cycle_minutes: float = 5
    i_max: float = 6
    u_max: float = 8
    integration_threshold: float = 0.1
    flow_lag_threshold: float = 1


class PositionalPIController:
    """Positional PI with conditional integration (anti-windup, ADR-065 D3)."""

    def __init__(
        self, kp: float, ti_hours: float, options: PositionalPIOptions | None = None
    ) -> None:
        """Create the controller with its PI parameters."""
        self._kp = kp
        self._ti_hours = ti_hours
        self._options = options or PositionalPIOptions()
        self._integral: float = 0

    def set_params(self, kp: float, ti_hours: float) -> None:
        """Update the PI parameters."""
        self._kp = kp
        self._ti_hours = ti_hours

    def get_params(self) -> PositionalPIParams:
        """Return the PI parameters."""
        return {"kp": self._kp, "tiHours": self._ti_hours}

    @property
    def ki(self) -> float:
        """Ki per cycle: Kp divided by Ti expressed in cycles."""
        cycles = (self._ti_hours * 60) / self._options.cycle_minutes
        return self._kp / cycles if cycles > 0 else 0

    def get_integral(self) -> float:
        """Return the integral term."""
        return self._integral

    def restore_integral(self, value: float) -> None:
        """Restore a persisted integral, clamped to +-Imax (non-finite -> 0)."""
        if is_js_number(value) and math.isfinite(value):
            self._integral = js_clamp(value, self._options.i_max)
        else:
            self._integral = 0

    def reset(self) -> None:
        """Reset the integral term."""
        self._integral = 0

    def output(self, error: float) -> float:
        """PI output for an error without updating the integral (e.g. the coast reference)."""
        return js_clamp(self._kp * error + self._integral, self._options.u_max)

    def step(
        self,
        *,
        error: float,
        current_setpoint: float | None,
        last_recommendation: float | None,
        last_raw_recommendation: float | None,
        setpoint_range: SetpointRange | None,
        pause: str | None = None,
    ) -> PositionalPIStep:
        """One control cycle: conditional integration, then the clamped output."""
        hold_reason = self._hold_reason(
            error,
            current_setpoint,
            last_recommendation,
            last_raw_recommendation,
            setpoint_range,
            pause,
        )
        if hold_reason is None:
            self._integral = js_clamp(self._integral + self.ki * error, self._options.i_max)
        p = self._kp * error
        return {
            "error": error,
            "p": p,
            "i": self._integral,
            "u": js_clamp(p + self._integral, self._options.u_max),
            "integrated": hold_reason is None,
            "holdReason": hold_reason,
        }

    def _hold_reason(
        self,
        error: float,
        current_setpoint: float | None,
        last_recommendation: float | None,
        last_raw: float | None,
        setpoint_range: SetpointRange | None,
        pause: str | None,
    ) -> str | None:
        if pause:
            return pause
        if abs(error) <= self._options.integration_threshold:
            return "small_error"
        if (
            current_setpoint is not None
            and last_recommendation is not None
            and abs(current_setpoint - last_recommendation) > self._options.flow_lag_threshold
        ):
            return "flow_behind"
        if (
            last_raw is not None
            and setpoint_range
            and (
                (last_raw >= setpoint_range["max"] and error > 0)
                or (last_raw <= setpoint_range["min"] and error < 0)
            )
        ):
            return "at_limit"
        return None


# ============================================================================
# Emitter presets (ADR-065 D8)
# ============================================================================

EMITTER_PRESETS: dict[str, EmitterPreset] = {
    "radiator": {"kp": 3, "tiHours": 3, "coastEnabled": False},
    "floor": {"kp": 3, "tiHours": 6, "coastEnabled": False},
}

POSITIONAL_DEFAULTS: PositionalPIParams = {"kp": 3, "tiHours": 3}


def _as_number(value: object, fallback: float) -> float:
    if is_js_number(value) and math.isfinite(value) and value > 0:  # type: ignore[operator, arg-type]
        return value  # type: ignore[return-value]
    return fallback


def resolve_control_params(settings: Mapping[str, object]) -> ControlParams:
    """Effective control parameters from adaptive_control_mode (+ manual fields)."""
    value = settings.get("adaptive_control_mode")
    if value in ("positional_radiator", "positional_floor"):
        emitter = "radiator" if value == "positional_radiator" else "floor"
        preset = EMITTER_PRESETS[emitter]
        return {
            "mode": "positional",
            "emitter": emitter,
            "source": "preset",
            "kp": preset["kp"],
            "tiHours": preset["tiHours"],
            "coastEnabled": preset["coastEnabled"],
        }
    return {
        "mode": "positional" if value == "positional_manual" else "classic",
        "emitter": "manual",
        "source": "manual",
        "kp": _as_number(settings.get("adaptive_pos_kp"), POSITIONAL_DEFAULTS["kp"]),
        "tiHours": _as_number(settings.get("adaptive_pos_ti"), POSITIONAL_DEFAULTS["tiHours"]),
        "coastEnabled": settings.get("adaptive_coast_enabled") is not False,
    }


# ============================================================================
# Basis: heating curve (ADR-065 D1/O2)
# ============================================================================

APP_CURVE_DEFAULTS: AppCurve = {"atMinus15": 45, "atPlus15": 30}

CURVE_PRESETS: dict[str, AppCurve] = {
    "radiator": {"atMinus15": 50, "atPlus15": 35},
    "floor": {"atMinus15": 35, "atPlus15": 27},
}


def curve_preset_for(control_mode: object) -> AppCurve | None:
    """Return starting app curve for a control setting, or None for classic and positional_manual."""
    if control_mode == "positional_radiator":
        return CURVE_PRESETS["radiator"]
    if control_mode == "positional_floor":
        return CURVE_PRESETS["floor"]
    return None


FIXED_CURVES: dict[str, AppCurve] = {
    "hh1": {"atMinus15": 54, "atPlus15": 51},
    "hh2": {"atMinus15": 54, "atPlus15": 46},
    "hh3": {"atMinus15": 53, "atPlus15": 42},
    "hh4": {"atMinus15": 49, "atPlus15": 46},
    "hh5": {"atMinus15": 49, "atPlus15": 41},
    "hh6": {"atMinus15": 44, "atPlus15": 41},
    "hh7": {"atMinus15": 44, "atPlus15": 36},
    "hh8": {"atMinus15": 39, "atPlus15": 36},
    "hl1": {"atMinus15": 37, "atPlus15": 33},
    "hl2": {"atMinus15": 34, "atPlus15": 31},
    "hl3": {"atMinus15": 32, "atPlus15": 30},
    "hl4": {"atMinus15": 34, "atPlus15": 29},
    "hl5": {"atMinus15": 32, "atPlus15": 29},
    "hl6": {"atMinus15": 30, "atPlus15": 27},
    "hl7": {"atMinus15": 28, "atPlus15": 27},
    "hl8": {"atMinus15": 28, "atPlus15": 25},
}


def fixed_curve_for(curve_id: object) -> AppCurve | None:
    """App-curve values for a fixed curve id ('hh1' ... 'hl8'), or None for 'none'/unknown ids."""
    if not isinstance(curve_id, str) or curve_id not in FIXED_CURVES:
        return None
    return FIXED_CURVES[curve_id]


_APP_CURVE_LIMITS = {
    "atMinus15": (20, 65),
    "atPlus15": (15, 50),
}


def diy_curve_to_app_curve(slope_k: float, intercept_b: float) -> AppCurve | None:
    """App-curve values from the Aurora DIY curve k*(T + 15) + b, or None when unusable."""
    if not math.isfinite(slope_k) or not math.isfinite(intercept_b) or not slope_k < 0:
        return None
    at_minus15 = js_round(intercept_b)
    at_plus15 = js_round(intercept_b + 30 * slope_k)

    def fits(value: float, limits: tuple[float, float]) -> bool:
        return limits[0] <= value <= limits[1]

    if not fits(at_minus15, _APP_CURVE_LIMITS["atMinus15"]) or not fits(
        at_plus15, _APP_CURVE_LIMITS["atPlus15"]
    ):
        return None
    return {"atMinus15": at_minus15, "atPlus15": at_plus15}


_CURVE_PLAUSIBLE_MIN_C = 15
_CURVE_PLAUSIBLE_MAX_C = 70


def plausible_curve_value(value: float | None) -> float | None:
    """Return a curve setpoint, or None when missing or implausible."""
    if value is None or not math.isfinite(value):
        return None
    return value if _CURVE_PLAUSIBLE_MIN_C <= value <= _CURVE_PLAUSIBLE_MAX_C else None


def app_curve_value(at_minus15: float, at_plus15: float, outdoor_temp: float) -> float:
    """App heating curve through the points at -15 degC and +15 degC outdoor."""
    k = (at_plus15 - at_minus15) / 30
    return k * (outdoor_temp + 15) + at_minus15


def resolve_basis(
    *,
    curve_source: str,
    heat_pump_curve: float | None,
    app_curve: AppCurve,
    outdoor_temp: float | None,
    flat_basis: float | None,
) -> CurveBasis | None:
    """Basis for the recommendation: heat pump curve ('auto'), app curve, or the flat setpoint."""
    if curve_source == "auto":
        value = plausible_curve_value(heat_pump_curve)
        if value is not None:
            return {"value": value, "source": "heat_pump_curve"}
    if outdoor_temp is not None:
        value = plausible_curve_value(
            app_curve_value(app_curve["atMinus15"], app_curve["atPlus15"], outdoor_temp)
        )
        if value is not None:
            return {"value": value, "source": "app_curve"}
    return {"value": flat_basis, "source": "flat"} if flat_basis is not None else None


# ============================================================================
# Rounding the recommendation (ADR-067 D3)
# ============================================================================

RECOMMENDATION_HYSTERESIS_C = 0.75


def round_recommendation(
    raw: float, previous: float | None, hysteresis: float = RECOMMENDATION_HYSTERESIS_C
) -> float:
    """Whole-degree recommendation with hysteresis against the previous recommendation."""
    if previous is None or not math.isfinite(previous):
        return js_round(raw)
    return previous if abs(raw - previous) < hysteresis else js_round(raw)


# ============================================================================
# Optimizers through the room target (ADR-065 O14/O16)
# ============================================================================

ROOM_TARGET_SHIFT_LIMIT_C = 1.5
_CURVE_SLOPE_MAX = 3
ROOM_TARGET_SHIFT_RATE_C_PER_HOUR = 0.24


def room_target_shift(contributions: Mapping[str, float]) -> float:
    """Room-target shift from the weighted price and COP contributions, clamped to +-1.5."""
    shift = contributions["efficiency"] + contributions["cost"]
    return js_clamp(shift, ROOM_TARGET_SHIFT_LIMIT_C) if math.isfinite(shift) else 0


def limit_target_shift(shift: float, previous: float, interval_ms: float) -> float:
    """Room-target shift limited to ROOM_TARGET_SHIFT_RATE_C_PER_HOUR from the previous one."""
    if not math.isfinite(shift):
        return 0
    if not math.isfinite(previous) or not math.isfinite(interval_ms) or interval_ms <= 0:
        return shift
    max_step = ROOM_TARGET_SHIFT_RATE_C_PER_HOUR * (interval_ms / 3_600_000)
    return js_max(previous - max_step, js_min(previous + max_step, shift))


def combine_target_shifts(optimizer_shift: float, hub_shift: float) -> float:
    """Room-target shift of the price optimizer and the hub's price shift: larger magnitude wins.

    Both express "store heat now / save now"; summing them would double count one price
    signal. On a tie the hub shift wins (0.12.0 addition, no TS original).
    """
    if not math.isfinite(hub_shift):
        return optimizer_shift
    if not math.isfinite(optimizer_shift):
        return hub_shift
    return hub_shift if abs(hub_shift) >= abs(optimizer_shift) else optimizer_shift


def app_curve_slope(app_curve: AppCurve) -> float:
    """Slope of the app curve (degC supply per degC colder outdoors), within 0-3."""
    slope = (app_curve["atMinus15"] - app_curve["atPlus15"]) / 30
    return js_max(0, js_min(_CURVE_SLOPE_MAX, slope)) if math.isfinite(slope) else 0


def basis_feedforward(shift: float, basis: CurveBasis, app_curve: AppCurve) -> float:
    """Feed-forward on the basis for a room-target shift: (1 + slope) * shift (flat: no slope)."""
    slope = 0 if basis["source"] == "flat" else app_curve_slope(app_curve)
    return (1 + slope) * shift
