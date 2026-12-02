"""Parity: lib/shared/adaptive/heating-power-history.ts -> core/building/heating_power_history.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.building.heating_power_history import HeatingPowerHistory

from ._bhelpers import assert_matches, load_fixture

FIXTURE = load_fixture("heating_power_history")
FUNCTIONS = [c for c in FIXTURE["cases"] if "fn" in c["input"]]
SEQUENCES = [c for c in FIXTURE["cases"] if "steps" in c["input"]]


@pytest.mark.parametrize("case", FUNCTIONS, ids=lambda c: c["name"])
def test_thermal_power_kw(case: dict[str, Any]) -> None:
    assert_matches(HeatingPowerHistory.thermal_power_kw(*case["input"]["args"]), case["output"])


def _call(history: HeatingPowerHistory, call: str, args: list[Any]) -> Any:
    return {
        "addSample": history.add_sample,
        "getMaxHourlyMeanKw": history.get_max_hourly_mean_kw,
        "getHourCount": history.get_hour_count,
        "getState": history.get_state,
        "restoreState": history.restore_state,
    }[call](*args)


@pytest.mark.parametrize("case", SEQUENCES, ids=lambda c: c["name"])
def test_power_history(case: dict[str, Any]) -> None:
    history = HeatingPowerHistory()
    for i, (step, expected) in enumerate(
        zip(case["input"]["steps"], case["output"]["steps"], strict=True)
    ):
        assert_matches(
            {"call": step["call"], "result": _call(history, step["call"], step["args"])},
            expected,
            f"step[{i}]",
        )
    restored = HeatingPowerHistory()
    pairs = zip(case["input"]["restore_steps"], case["output"]["restore_steps"], strict=True)
    for i, (step, expected) in enumerate(pairs):
        result = _call(restored, step["call"], step["args"])
        assert_matches({"call": step["call"], "result": result}, expected, f"restore[{i}]")


def test_exports() -> None:
    for key, value in FIXTURE["exports"].items():
        assert getattr(HeatingPowerHistory, key) == value
