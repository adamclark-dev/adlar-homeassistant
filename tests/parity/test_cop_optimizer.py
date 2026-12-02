"""Parity: lib/tuya/adaptive/cop-optimizer.ts -> core/cop/cop_optimizer.py."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.cop.cop_optimizer import COPOptimizer

from ._ahelpers import assert_matches, load_fixture, run_steps

CASES = load_fixture("cop_optimizer")["cases"]

# FIX #4: an optimal supply temperature of 0 degC is a learned value (TS treated it as missing).
DEVIATIONS = {
    "restore_and_stale_buckets": "FIX #4: optimal supply 0 degC in bucket 4 is used (TS: heuristic)",
}


def _call(opt: COPOptimizer, name: str, args: list[Any], _now: Any) -> Any:
    if name == "calculateAction":
        return opt.calculate_action(*args)
    if name == "getEstimatedCopAtTemp":
        return opt.get_estimated_cop_at_temp(args[0])
    if name == "addMeasurement":
        return opt.add_measurement(args[0])
    if name == "getState":
        return opt.get_state()
    if name == "getDiagnostics":
        return opt.get_diagnostics()
    if name == "updateMinAcceptableCOP":
        return opt.update_min_acceptable_cop(args[0])
    if name == "updateTargetCOP":
        return opt.update_target_cop(args[0])
    if name == "restoreState":
        return opt.restore_state(args[0])
    raise AssertionError(f"unknown call {name}")


def _fixed_expectation(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Expected steps with the FIX #4 corrections applied."""
    expected = copy.deepcopy(case["output"]["steps"])
    for step_in, step_out in zip(case["input"]["steps"], expected, strict=True):
        if step_in["call"] == "calculateAction" and step_in["args"] == [2, 2, 4, 40]:
            # Bucket 4 learned 0 degC: |40 - 0| > 2, balanced strategy -> decrease by 2.
            step_out["result"] = {
                "action": "decrease",
                "magnitude": 2,
                "priority": "high",
                "reason": "COP 2.0 below minimum 2.5. Historical optimal at 4°C is 0°C supply",
                "currentCOP": 2,
                "targetCOP": 3.5,
            }
    return expected


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_cop_optimizer(case: dict[str, Any]) -> None:
    opt = COPOptimizer(case["input"]["construct"])
    steps = run_steps(opt, case["input"]["steps"], _call)
    expected = _fixed_expectation(case) if case["name"] in DEVIATIONS else case["output"]["steps"]
    assert_matches(steps, expected)


def test_ts_quirk_is_documented_in_fixture() -> None:
    """The TS output for the 0 degC bucket uses the heuristic (the bug FIX #4 corrects)."""
    case = next(c for c in CASES if c["name"] == "restore_and_stale_buckets")
    first = next(
        out
        for inp, out in zip(case["input"]["steps"], case["output"]["steps"], strict=True)
        if inp["call"] == "calculateAction" and inp["args"] == [2, 2, 4, 40]
    )
    assert first["result"]["reason"].endswith("Reducing supply temp to improve efficiency")


def test_diagnostics_callback_every_ten_samples() -> None:
    payloads: list[str] = []
    opt = COPOptimizer(
        {
            "minAcceptableCOP": 2.5,
            "targetCOP": 3.5,
            "strategy": "balanced",
            "minSupplyTemp": 25,
            "maxSupplyTemp": 55,
            "historySize": 100,
        },
        on_diagnostics_update=payloads.append,
    )
    for i in range(20):
        opt.add_measurement(
            {"timestamp": i, "outdoorTemp": 3, "supplyTemp": 35, "cop": 3.5, "compressorFreq": 50},
            now_ms=1_768_456_800_000,
        )
    assert len(payloads) == 2
    assert '"samples":10' in payloads[0]
    assert '"timestamp":"2026-01-15T06:00:00.000Z"' in payloads[0]
