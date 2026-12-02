"""Unit tests for core/adaptive/settings.py (from test/unit/setpoint-range, pi-controller-settings and
optimizer-settings tests)."""

from __future__ import annotations

import math

import pytest

from custom_components.adlar_heatpump.core.adaptive import settings as st
from custom_components.adlar_heatpump.core.adaptive.heating_controller import HeatingController


def test_setpoint_range_gap() -> None:
    assert st.is_setpoint_range_valid(20, 22) is True
    assert st.is_setpoint_range_valid(20, 21.9) is False
    assert st.is_setpoint_range_valid(30, 25) is False


def test_resolve_max_setpoint() -> None:
    assert st.resolve_max_setpoint(40, 55) == 40
    assert st.resolve_max_setpoint(70, 55) == 55
    assert st.resolve_max_setpoint(None, 55) == 55


def test_plausible_heating_limits() -> None:
    assert st.plausible_heating_limits(20, 50) == {"min": 20, "max": 50}
    assert st.plausible_heating_limits(20.04, 49.96) == {"min": 20.0, "max": 50.0}
    for low, high in ((None, 50), (50, 20), (9, 50), (20, 86), (math.nan, 50), (25, 25)):
        assert st.plausible_heating_limits(low, high) is None


def test_resolve_effective_range_names_the_binding_layer() -> None:
    register = {"min": 20, "max": 60}
    assert st.resolve_effective_range(register, None, {"min": 18, "max": 55}) == {  # type: ignore[arg-type]
        "min": 20,
        "max": 55,
        "minSource": "register",
        "maxSource": "setting",
    }
    assert st.resolve_effective_range(register, {"min": 25, "max": 50}, {"min": 18, "max": 55}) == {  # type: ignore[arg-type]
        "min": 25,
        "max": 50,
        "minSource": "heat_pump",
        "maxSource": "heat_pump",
    }
    # equal values: the innermost layer (setting) is reported
    result = st.resolve_effective_range(register, {"min": 25, "max": 45}, {"min": 25, "max": 45})  # type: ignore[arg-type]
    assert (result["minSource"], result["maxSource"]) == ("setting", "setting")


@pytest.mark.parametrize(
    ("value", "kp", "ki"),
    [
        (None, 5.0, 1.5),
        (0.05, 5.0, 1.5),
        (0.1, 0.1, 0.1),
        (10, 10, 10),
        (10.1, 5.0, 1.5),
        ("3", 5.0, 1.5),
        (math.nan, 5.0, 1.5),
    ],
)
def test_pi_settings_fall_back_to_defaults(value: object, kp: float, ki: float) -> None:
    assert st.resolve_pi_kp(value) == kp
    assert st.resolve_pi_ki(value) == ki


def test_pi_deadband_range() -> None:
    assert st.resolve_pi_deadband(None) == 0.3
    assert st.resolve_pi_deadband(0.05) == 0.3
    assert st.resolve_pi_deadband(2) == 2
    assert st.resolve_pi_deadband(2.1) == 0.3
    assert st.resolve_pi_deadband("0.5") == 0.3


def test_pi_dead_zone_only_without_ua() -> None:
    ctl = HeatingController(deadband=1.0)
    assert ctl.calculate_action(20.5, 21) is None  # inside the 1.0 setting
    ctl.set_dynamic_deadband_ua(0.1)  # dynamic dead band max(0.3, min(0.8, 0.3)) = 0.3
    assert ctl.calculate_action(20.5, 21) is not None


def test_optimizer_settings() -> None:
    assert st.resolve_cop_min_acceptable(None) == 2.5
    assert st.resolve_cop_min_acceptable(0) == 0
    assert st.resolve_cop_min_acceptable(math.nan) == 2.5
    assert st.resolve_cop_target("3") == 3.5
    assert st.resolve_cop_target(4) == 4
    assert st.resolve_cop_strategy("aggressive") == "aggressive"
    assert st.resolve_cop_strategy("x") == "balanced"
    assert st.resolve_max_pre_heat_offset(-1) == 0
    assert st.resolve_max_pre_heat_offset(None) == 1.5
    assert st.resolve_max_pre_heat_offset(0.5) == 0.5
