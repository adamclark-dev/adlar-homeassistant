"""Parity: lib/shared/adaptive/positional-pi-controller.ts -> core/adaptive/positional_pi.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive import positional_pi as ppi

from ._ahelpers import assert_matches, load_fixture, run_steps

FIXTURE = load_fixture("positional_pi")
FN_CASES = [c for c in FIXTURE["cases"] if "fn" in c["input"]]
SEQ_CASES = [c for c in FIXTURE["cases"] if "construct" in c["input"]]


def _resolve_basis(inputs: dict[str, Any]) -> Any:
    return ppi.resolve_basis(
        curve_source=inputs["curveSource"],
        heat_pump_curve=inputs.get("heatPumpCurve"),
        app_curve=inputs["appCurve"],
        outdoor_temp=inputs.get("outdoorTemp"),
        flat_basis=inputs.get("flatBasis"),
    )


FUNCS: dict[str, Any] = {
    "resolveControlParams": ppi.resolve_control_params,
    "curvePresetFor": ppi.curve_preset_for,
    "fixedCurveFor": ppi.fixed_curve_for,
    "diyCurveToAppCurve": ppi.diy_curve_to_app_curve,
    "plausibleCurveValue": ppi.plausible_curve_value,
    "appCurveValue": ppi.app_curve_value,
    "resolveBasis": _resolve_basis,
    "roundRecommendation": ppi.round_recommendation,
    "roomTargetShift": ppi.room_target_shift,
    "limitTargetShift": ppi.limit_target_shift,
    "appCurveSlope": ppi.app_curve_slope,
    "basisFeedforward": ppi.basis_feedforward,
}


def test_exports() -> None:
    exports = FIXTURE["exports"]
    assert_matches(ppi.EMITTER_PRESETS, exports["EMITTER_PRESETS"])
    assert_matches(ppi.POSITIONAL_DEFAULTS, exports["POSITIONAL_DEFAULTS"])
    assert_matches(ppi.APP_CURVE_DEFAULTS, exports["APP_CURVE_DEFAULTS"])
    assert_matches(ppi.CURVE_PRESETS, exports["CURVE_PRESETS"])
    assert_matches(ppi.FIXED_CURVES, exports["FIXED_CURVES"])
    assert exports["RECOMMENDATION_HYSTERESIS_C"] == ppi.RECOMMENDATION_HYSTERESIS_C
    assert exports["ROOM_TARGET_SHIFT_LIMIT_C"] == ppi.ROOM_TARGET_SHIFT_LIMIT_C
    assert exports["ROOM_TARGET_SHIFT_RATE_C_PER_HOUR"] == ppi.ROOM_TARGET_SHIFT_RATE_C_PER_HOUR


@pytest.mark.parametrize("case", FN_CASES, ids=lambda c: c["name"])
def test_function(case: dict[str, Any]) -> None:
    fn = FUNCS[case["input"]["fn"]]
    args = case["input"]["args"]
    if case["input"]["fn"] == "resolveControlParams":
        args = [args[0] if args else {}]
    result = fn(*args)
    assert_matches(result, case["output"])


def _call(ctl: ppi.PositionalPIController, name: str, args: list[Any], _now: Any) -> Any:
    if name == "step":
        a = args[0]
        return ctl.step(
            error=a["error"],
            current_setpoint=a.get("currentSetpoint"),
            last_recommendation=a.get("lastRecommendation"),
            last_raw_recommendation=a.get("lastRawRecommendation"),
            setpoint_range=a.get("range"),
            pause=a.get("pause"),
        )
    if name == "output":
        return ctl.output(args[0])
    if name == "getIntegral":
        return ctl.get_integral()
    if name == "setParams":
        return ctl.set_params(args[0]["kp"], args[0]["tiHours"])
    if name == "restoreIntegral":
        return ctl.restore_integral(args[0])
    if name == "reset":
        return ctl.reset()
    if name == "getParams":
        return ctl.get_params()
    raise AssertionError(f"unknown call {name}")


_OPTION_KEYS = {
    "cycleMinutes": "cycle_minutes",
    "iMax": "i_max",
    "uMax": "u_max",
    "integrationThreshold": "integration_threshold",
    "flowLagThreshold": "flow_lag_threshold",
}


@pytest.mark.parametrize("case", SEQ_CASES, ids=lambda c: c["name"])
def test_controller_sequence(case: dict[str, Any]) -> None:
    construct = case["input"]["construct"]
    options = ppi.PositionalPIOptions(
        **{_OPTION_KEYS[k]: v for k, v in construct["options"].items()}
    )
    params = construct["params"]
    ctl = ppi.PositionalPIController(params["kp"], params["tiHours"], options)
    steps = run_steps(ctl, case["input"]["steps"], _call)
    assert_matches(ctl.ki, case["output"]["ki"])
    assert_matches(steps, case["output"]["steps"])
