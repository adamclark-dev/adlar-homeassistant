"""Parity: lib/tuya/adaptive/heating-controller.ts -> core/adaptive/heating_controller.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.heating_controller import HeatingController

from ._ahelpers import assert_matches, load_fixture, run_steps

CASES = load_fixture("heating_controller")["cases"]


def _call(ctl: HeatingController, name: str, args: list[Any], _now: Any) -> Any:
    if name == "setThermalInertia":
        return ctl.set_thermal_inertia(args[0])
    if name == "setDynamicDeadbandUA":
        return ctl.set_dynamic_deadband_ua(args[0])
    if name == "calculateAction":
        return ctl.calculate_action(args[0]["indoorTemp"], args[0]["targetTemp"])
    if name == "getStatus":
        return ctl.get_status()
    if name == "getErrorHistory":
        return ctl.get_error_history()
    if name == "restoreHistory":
        return ctl.restore_history(args[0])
    if name == "updateParameters":
        return ctl.update_parameters(*args)
    if name == "resetHistory":
        return ctl.reset_history()
    raise AssertionError(f"unknown call {name}")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_heating_controller(case: dict[str, Any]) -> None:
    cfg = case["input"]["construct"]
    ctl = HeatingController(cfg.get("Kp"), cfg.get("Ki"), cfg.get("deadband"))
    steps = run_steps(ctl, case["input"]["steps"], _call)
    assert_matches(steps, case["output"]["steps"])
