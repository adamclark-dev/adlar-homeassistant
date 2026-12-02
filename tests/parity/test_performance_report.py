"""Parity: lib/tuya/services/performance-report-service.ts -> core/report/performance_report.py."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.report.performance_report import generate_report

from ._bhelpers import assert_matches, cases

CASES = cases("performance_report")


def _profile_defaulted(case: dict[str, Any]) -> bool:
    building = case["output"]["scores"]["building"]
    return building["status"] == "scored" and building["detail"].endswith(", medium profiel")


DEVIATIONS = {
    c["name"]: "FIX #8: default building profile is 'average' instead of 'medium'"
    for c in CASES
    if _profile_defaulted(c)
}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_performance_report(case: dict[str, Any]) -> None:
    inp = case["input"]
    report = generate_report(
        inp["capabilities"],
        inp["settings"],
        language=inp["language"],
        has_dynamic_pricing=bool(inp["has_dynamic_pricing"]),
        now=datetime.fromtimestamp(inp["now"] / 1000, tz=UTC),
    )
    expected = case["output"]
    if case["name"] in DEVIATIONS:
        building = dict(expected["scores"]["building"])
        building["detail"] = building["detail"].removesuffix(", medium profiel") + (
            ", average profiel"
        )
        expected = {**expected, "scores": {**expected["scores"], "building": building}}
    assert_matches(report, expected)
