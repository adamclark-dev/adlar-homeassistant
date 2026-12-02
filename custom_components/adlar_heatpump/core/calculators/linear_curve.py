"""Port of the ``calculate_linear_heating_curve`` and ``calculate_curve_value`` card logic in app.ts.

Adlar custom heating curve (L28/L29): ``y = slope·x + intercept`` with the reference point
(-15 °C, L29) and ``slope = L28 / 10``. Errors are raised as ``ValueError`` with the TS messages
(including the ``Custom heating curve failed:`` / ``Curve calculation failed:`` prefixes).
"""

from __future__ import annotations

import math
from typing import Any, TypedDict

from ..util.jscompat import js_number_str, js_parse_float, js_round
from . import curve as curve_calculator

REFERENCE_OUTDOOR_TEMP = -15


class LinearCurveResult(TypedDict):
    """Result of :func:`calculate_linear_heating_curve`."""

    supply_temperature: float
    formula: str


class CurveValueResult(TypedDict):
    """Result of :func:`calculate_curve_value`."""

    result_value: float


def _raw_str(value: object) -> str:
    """JS template-literal text of a raw argument."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return js_number_str(value)
    if value is None:
        return "null"
    return str(value)


def _parse_number(raw: object, type_error: str) -> float:
    if isinstance(raw, int | float) and not isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, str):
        return js_parse_float(raw)
    raise ValueError(type_error)


def calculate_linear_heating_curve(
    outdoor_temp: object, reference_temp: float, slope_grade: float
) -> LinearCurveResult:
    """Supply temperature (1 decimal) and the formula text for the L28/L29 curve."""
    try:
        outdoor = _parse_number(
            outdoor_temp, "Outdoor temperature must be a number or numeric string"
        )
        if not math.isfinite(outdoor):
            raise ValueError(
                f'Outdoor temperature must be valid (received: "{_raw_str(outdoor_temp)}")'
            )
        if _is_nan(reference_temp) or _is_nan(slope_grade):
            raise ValueError("All parameters must be valid numbers")
        slope = slope_grade / 10
        intercept = reference_temp - (slope * REFERENCE_OUTDOOR_TEMP)
        supply = (slope * outdoor) + intercept
        rounded_supply = js_round(supply * 10) / 10
        rounded_slope = js_round(slope * 100) / 100
        rounded_intercept = js_round(intercept * 100) / 100
        formula = f"y = {js_number_str(rounded_slope)}x + {js_number_str(rounded_intercept)}"
        return {"supply_temperature": rounded_supply, "formula": formula}
    except (ValueError, TypeError) as err:
        raise ValueError(f"Custom heating curve failed: {err}") from err


def calculate_curve_value(input_value: object, curve: object) -> CurveValueResult:
    """Evaluate a curve string for a number or numeric string."""
    try:
        value = _parse_number(input_value, "Input value must be a number or numeric string")
        if not math.isfinite(value):
            raise ValueError(
                f'Input value must be a valid number (received: "{_raw_str(input_value)}")'
            )
        if not curve or not isinstance(curve, str) or curve.strip() == "":
            raise ValueError("Curve definition cannot be empty")
        return {"result_value": curve_calculator.evaluate(value, curve)}
    except ValueError as err:
        raise ValueError(f"Curve calculation failed: {err}") from err


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)
