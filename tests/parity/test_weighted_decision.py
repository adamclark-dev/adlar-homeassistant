"""Parity: lib/tuya/adaptive/weighted-decision-maker.ts -> core/adaptive/weighted_decision.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.weighted_decision import WeightedDecisionMaker

from ._ahelpers import assert_matches, load_fixture

CASES = load_fixture("weighted_decision")["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_weighted_decision(case: dict[str, Any]) -> None:
    inp = case["input"]
    if inp["fn"] == "combineActionsWithThermal":
        wdm = WeightedDecisionMaker(inp["priorities"])
        result = wdm.combine_actions_with_thermal(*inp["args"])
        assert_matches(result, case["output"])
        return
    if inp["fn"] == "setPriorities":
        wdm = WeightedDecisionMaker(
            {"comfort": 0.6, "efficiency": 0.25, "cost": 0.15, "thermal": 0.2}
        )
        wdm.set_priorities(inp["priorities"])
    else:
        wdm = WeightedDecisionMaker(inp["priorities"])
    assert_matches(
        {"priorities": wdm.get_priorities(), "anchor": wdm.get_comfort_anchor()},
        case["output"],
    )
