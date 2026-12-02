"""Parity: lib/shared/services/cop-calculator.ts -> core/cop/cop_calculator.py."""

from __future__ import annotations

from collections.abc import Callable
import math
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.cop import cop_calculator as cc

from ._bhelpers import assert_matches, cases

CASES = cases("cop_calculator")

DEVIATIONS = {
    "power_module_type0_zero_power_zero_dT_nan": "FIX #5: a NaN COP is flagged as an outlier",
}


def _sequence(values: list[float]) -> tuple[Callable[[], float], list[int]]:
    used = [0]

    def rnd() -> float:
        value = values[used[0] % len(values)]
        used[0] += 1
        return value

    return rnd, used


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_cop_calculator(case: dict[str, Any]) -> None:
    inp = case["input"]
    if "describe" in inp:
        assert cc.get_method_description(inp["describe"]) == case["output"]
        return

    rnd, used = _sequence(inp["random"])
    result = cc.calculate_cop(inp["data"], inp["config"], rand=rnd).to_dict()
    result["random_used"] = used[0]
    expected = dict(case["output"])

    if case["name"] in DEVIATIONS:
        assert math.isnan(result["cop"])
        assert result["isOutlier"] is True
        assert result["outlierReason"]
        result.pop("outlierReason")
        result["isOutlier"] = expected["isOutlier"]

    assert_matches(result, expected)


def test_default_is_deterministic() -> None:
    """Without an injected random source every random term is neutral (r = 0.5)."""
    data = {"inletTemperature": 30, "outletTemperature": 36, "compressorFrequency": 60}
    first = cc.calculate_cop(data).to_dict()
    second = cc.calculate_cop(data).to_dict()
    assert first == second
    expected = next(c for c in CASES if c["name"] == "auto_temperature_difference")["output"]
    expected = {k: v for k, v in expected.items() if k != "random_used"}
    assert_matches(first, expected)
