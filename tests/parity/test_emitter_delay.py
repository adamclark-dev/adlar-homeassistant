"""Parity: lib/shared/adaptive/emitter-delay.ts -> core/building/emitter_delay.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.building import emitter_delay as ed

from ._bhelpers import assert_matches, load_fixture

FIXTURE = load_fixture("emitter_delay")
FUNCTIONS = [c for c in FIXTURE["cases"] if "fn" in c["input"]]
ESTIMATORS = [c for c in FIXTURE["cases"] if "construct" in c["input"]]


@pytest.mark.parametrize("case", FUNCTIONS, ids=lambda c: c["name"])
def test_functions(case: dict[str, Any]) -> None:
    fn, args = case["input"]["fn"], case["input"]["args"]
    if fn == "resolveEmitterType":
        result: Any = ed.resolve_emitter_type(*args)
    elif fn == "emitterDelayStartMinutes":
        result = ed.emitter_delay_start_minutes(*args)
    else:
        raise AssertionError(fn)
    assert_matches(result, case["output"])


def _call(est: ed.EmitterDelayEstimator, call: str, args: list[Any]) -> Any:
    if call == "addSample":
        return est.add_sample(ed.EmitterDelaySample.from_dict(args[0]))
    method = {
        "interrupt": est.interrupt,
        "setStartMinutes": est.set_start_minutes,
        "getDiagnostics": est.get_diagnostics,
        "getState": est.get_state,
        "getDelayMinutes": est.get_delay_minutes,
        "getSource": est.get_source,
        "restoreState": est.restore_state,
    }[call]
    return method(*args)


@pytest.mark.parametrize("case", ESTIMATORS, ids=lambda c: c["name"])
def test_estimator(case: dict[str, Any]) -> None:
    start = case["input"]["construct"]["startMinutes"]
    est = ed.EmitterDelayEstimator(start)
    for i, (step, expected) in enumerate(
        zip(case["input"]["steps"], case["output"]["steps"], strict=True)
    ):
        assert_matches(
            {"call": step["call"], "result": _call(est, step["call"], step["args"])},
            expected,
            f"step[{i}]",
        )
    restored = ed.EmitterDelayEstimator(start)
    pairs = zip(case["input"]["restore_steps"], case["output"]["restore_steps"], strict=True)
    for i, (step, expected) in enumerate(pairs):
        result = _call(restored, step["call"], step["args"])
        assert_matches({"call": step["call"], "result": result}, expected, f"restore[{i}]")


def test_exports() -> None:
    exports = FIXTURE["exports"]
    assert_matches(ed.EMITTER_DELAY, exports["EMITTER_DELAY"])
    cls = ed.EmitterDelayEstimator
    assert_matches(list(cls.CANDIDATES), exports["CANDIDATES"])
    for key in (
        "MAX_ROWS",
        "MIN_ROWS",
        "MIN_SAMPLES_PER_HOUR",
        "MAX_GAP_MINUTES",
        "FILTER_RESET_GAP_MINUTES",
        "EVALUATE_EVERY_HOURS",
        "MIN_MEAN_POWER_KW",
        "TOLERANCE",
    ):
        assert_matches(getattr(cls, key), exports[key])
