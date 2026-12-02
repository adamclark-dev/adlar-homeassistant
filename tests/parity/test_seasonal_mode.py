"""Parity: lib/shared/seasonal-mode-calculator.ts -> core/calculators/seasonal_mode.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.calculators import seasonal_mode as sm

from ._bhelpers import assert_matches, cases, iso

CASES = cases("seasonal_mode")


def _run(fn: str, args: list[Any]) -> Any:
    date = iso(args[0])
    if fn == "isHeatingSeason":
        return sm.is_heating_season(date)
    if fn == "getDaysUntilSeasonChange":
        return sm.get_days_until_season_change(date)
    if fn == "getCurrentSeason":
        return sm.get_current_season(date)
    if fn == "isNearSeasonBoundary":
        return sm.is_near_season_boundary(date, args[1])
    if fn == "formatSeasonInfo":
        return sm.format_season_info(sm.get_current_season(date), args[1])
    raise AssertionError(fn)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_seasonal_mode(case: dict[str, Any]) -> None:
    assert_matches(_run(case["input"]["fn"], case["input"]["args"]), case["output"])
