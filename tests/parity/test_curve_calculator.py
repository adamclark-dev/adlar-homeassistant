"""Parity: lib/shared/curve-calculator.ts -> core/calculators/curve.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.calculators import curve

from ._bhelpers import assert_matches, cases

CASES = cases("curve_calculator")
FUNCS = {
    "parseCurve": curve.parse_curve,
    "validateCurve": curve.validate_curve,
    "evaluate": curve.evaluate,
    "evaluateWithFallback": curve.evaluate_with_fallback,
}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_curve_calculator(case: dict[str, Any]) -> None:
    fn = FUNCS[case["input"]["fn"]]
    try:
        result: Any = fn(*case["input"]["args"])
    except ValueError as err:
        result = {"error": str(err)}
    assert_matches(result, case["output"])
