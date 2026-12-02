"""Parity: lib/shared/adaptive/defrost-learner.ts -> core/adaptive/defrost_learner.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive import defrost_learner as dl

from ._ahelpers import assert_matches, load_fixture, run_steps

FIXTURE = load_fixture("defrost_learner")


def test_constants() -> None:
    c = FIXTURE["constants"]["FORECAST_DEFROST"]
    assert c["TEMP_LOW"] == dl.TEMP_LOW
    assert c["TEMP_HIGH"] == dl.TEMP_HIGH
    assert c["HUMIDITY_THRESHOLD"] == dl.HUMIDITY_THRESHOLD
    assert c["FALLBACK_MAX_PENALTY"] == dl.FALLBACK_MAX_PENALTY
    assert c["BUCKET_SIZE"] == dl.BUCKET_SIZE
    assert c["MIN_EVENTS_PER_BUCKET"] == dl.MIN_EVENTS_PER_BUCKET
    assert c["MAX_HISTORY_SIZE"] == dl.MAX_HISTORY_SIZE


class _Clock:
    now: float = 0


def _call(learner: dl.DefrostLearner, name: str, args: list[Any], now: Any) -> Any:
    if now is not None:
        _Clock.now = now
    if name == "getDefrostPenalty":
        return learner.get_defrost_penalty(*args)
    if name == "getQualifiedBucketCount":
        return learner.get_qualified_bucket_count()
    if name == "getEventCount":
        return learner.get_event_count()
    if name == "recordEvent":
        return learner.record_event(*args, now_ms=_Clock.now)
    if name == "getState":
        return learner.get_state()
    if name == "restoreState":
        return learner.restore_state(args[0])
    raise AssertionError(f"unknown call {name}")


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_defrost_learner(case: dict[str, Any]) -> None:
    learner = dl.DefrostLearner()
    steps = run_steps(learner, case["input"]["steps"], _call)
    assert_matches(steps, case["output"]["steps"])
