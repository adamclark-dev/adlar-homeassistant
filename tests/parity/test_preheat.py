"""Parity: lib/shared/utils/preheat-calculator.ts -> core/building/preheat.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.building import preheat

from ._bhelpers import assert_matches, load_fixture

FIXTURE = load_fixture("preheat")


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_preheat(case: dict[str, Any]) -> None:
    fn, args = case["input"]["fn"], list(case["input"]["args"])
    if fn == "getPreHeatCategory":
        result: Any = preheat.get_pre_heat_category(*args)
    elif fn == "calculatePreHeatDuration":
        result = preheat.calculate_pre_heat_duration(*args)
    elif fn == "estimatePreHeatDuration":
        conditions = args[3]
        args[3] = (
            preheat.PreHeatConditions.from_dict(conditions) if conditions is not None else None
        )
        result = preheat.estimate_pre_heat_duration(*args)
    else:
        raise AssertionError(fn)
    assert_matches(result, case["output"])


def test_exports() -> None:
    exports = FIXTURE["exports"]
    assert exports["PREHEAT_GOAL_MARGIN"] == preheat.PREHEAT_GOAL_MARGIN
    assert exports["PREHEAT_BLEND_START"] == preheat.PREHEAT_BLEND_START
    assert exports["PREHEAT_BLEND_WIDTH"] == preheat.PREHEAT_BLEND_WIDTH
