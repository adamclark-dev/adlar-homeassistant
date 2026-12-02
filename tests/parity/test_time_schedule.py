"""Parity: lib/shared/time-schedule-calculator.ts -> core/calculators/time_schedule.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.calculators import time_schedule as ts

from ._bhelpers import assert_matches, cases, iso

CASES = cases("time_schedule")


def _run(fn: str, args: list[Any]) -> Any:
    if fn == "parseSchedule":
        return ts.parse_schedule(args[0])
    if fn == "validateSchedule":
        return ts.validate_schedule(args[0])
    if fn == "evaluate":
        # null timezone = the process timezone of the Homey app, which is UTC
        return ts.evaluate(args[0], iso(args[1]), args[2] if len(args) > 2 else None)
    if fn == "evaluateWithFallback":
        return ts.evaluate_with_fallback(args[0], args[1], iso(args[2]))
    raise AssertionError(fn)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_time_schedule(case: dict[str, Any]) -> None:
    try:
        result = _run(case["input"]["fn"], case["input"]["args"])
    except ValueError as err:
        result = {"error": str(err)}
    assert_matches(result, case["output"])
