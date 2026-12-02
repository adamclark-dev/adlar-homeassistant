"""Parity: lib/shared/adaptive/model-history.ts -> core/building/model_history.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.building.model_history import ModelHistory

from ._bhelpers import assert_matches, cases

CASES = cases("model_history")


def _call(history: ModelHistory, call: str, args: list[Any]) -> Any:
    return {
        "addSample": history.add_sample,
        "getMean": history.get_mean,
        "getHourCount": history.get_hour_count,
        "getState": history.get_state,
        "restoreState": history.restore_state,
        "clear": history.clear,
    }[call](*args)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_model_history(case: dict[str, Any]) -> None:
    history = ModelHistory()
    for i, (step, expected) in enumerate(
        zip(case["input"]["steps"], case["output"]["steps"], strict=True)
    ):
        assert_matches(
            {"call": step["call"], "result": _call(history, step["call"], step["args"])},
            expected,
            f"step[{i}]",
        )
    restored = ModelHistory()
    pairs = zip(case["input"]["restore_steps"], case["output"]["restore_steps"], strict=True)
    for i, (step, expected) in enumerate(pairs):
        result = _call(restored, step["call"], step["args"])
        assert_matches({"call": step["call"], "result": result}, expected, f"restore[{i}]")
