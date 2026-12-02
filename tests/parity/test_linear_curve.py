"""Parity: app.ts calculate_linear_heating_curve / calculate_curve_value -> core/calculators/linear_curve.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.calculators import linear_curve

from ._bhelpers import assert_matches, cases

CASES = cases("linear_curve")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_linear_curve(case: dict[str, Any]) -> None:
    args = case["input"]["args"]
    try:
        if case["input"]["card"] == "calculate_linear_heating_curve":
            result: Any = linear_curve.calculate_linear_heating_curve(
                args["outdoor_temp"], args["reference_temp"], args["slope_grade"]
            )
        else:
            result = linear_curve.calculate_curve_value(args["input_value"], args["curve"])
    except ValueError as err:
        result = {"error": str(err)}
    assert_matches(result, case["output"])
