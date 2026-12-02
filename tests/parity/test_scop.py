"""Parity: lib/tuya/services/scop-calculator.ts -> core/cop/scop.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.cop.scop import SCOPCalculator

from ._bhelpers import assert_matches, cases

CASES = cases("scop_calculator")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_scop_calculator(case: dict[str, Any]) -> None:
    inp = case["input"]
    calc = SCOPCalculator(inp["construct_at"])
    outputs: list[dict[str, Any]] = []
    for step in inp["steps"]:
        now = step["now"]
        if step["op"] == "add":
            calc.add_cop_measurement(dict(step["m"]), now)
        elif step["op"] == "import":
            calc.import_data(step["data"])
        else:
            outputs.append(
                {"now": now, "scop": calc.calculate_scop(), "summary": calc.get_seasonal_summary()}
            )

    actual: dict[str, Any] = {"steps": outputs}
    exported = calc.export_data()
    if "export" in case["output"]:
        actual["export"] = exported
    else:
        actual["export_days"] = len(exported["dailyData"])
    assert_matches(actual, case["output"])
