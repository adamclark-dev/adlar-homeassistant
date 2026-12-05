"""Unit tests for core/adaptive/positional_pi.py (ported from test/unit/positional-pi-controller,
fixed-curve and diy-app-curve tests)."""

from __future__ import annotations

import math

import pytest

from custom_components.adlar_heatpump.core.adaptive import positional_pi as ppi


def _step(
    pi: ppi.PositionalPIController, error: float, **overrides: object
) -> ppi.PositionalPIStep:
    args: dict[str, object] = {
        "error": error,
        "current_setpoint": 35,
        "last_recommendation": 35,
        "last_raw_recommendation": 35,
        "setpoint_range": {"min": 20, "max": 60},
    }
    args.update(overrides)
    return pi.step(**args)  # type: ignore[arg-type]


def test_ki_is_kp_over_ti_in_cycles() -> None:
    assert ppi.PositionalPIController(3, 3).ki == pytest.approx(3 / 36)
    assert ppi.PositionalPIController(3, 6).ki == pytest.approx(3 / 72)
    assert ppi.PositionalPIController(3, 0).ki == 0


def test_output_is_p_plus_updated_integral() -> None:
    pi = ppi.PositionalPIController(3, 3)
    step = _step(pi, 0.5)
    assert step["p"] == pytest.approx(1.5)
    assert step["i"] == pytest.approx(1.5 / 36)
    assert step["u"] == pytest.approx(1.5 + 1.5 / 36)
    assert step["integrated"] is True
    assert step["holdReason"] is None


def test_integral_and_output_are_clamped() -> None:
    pi = ppi.PositionalPIController(3, 0.1)
    for _ in range(200):
        step = _step(pi, 2)
    assert step["i"] == pytest.approx(6)
    assert step["u"] == pytest.approx(8)
    for _ in range(400):
        step = _step(pi, -2)
    assert step["i"] == pytest.approx(-6)
    assert step["u"] == pytest.approx(-8)


def test_only_dead_zone_is_integration_threshold() -> None:
    pi = ppi.PositionalPIController(3, 3)
    small = _step(pi, 0.1)
    assert small["holdReason"] == "small_error"
    assert small["u"] == pytest.approx(0.3)
    assert _step(pi, 0.2)["integrated"] is True


def test_anti_windup_flow_behind_and_at_limit() -> None:
    pi = ppi.PositionalPIController(3, 3)
    step = _step(pi, 1, current_setpoint=40, last_recommendation=38)
    assert step["holdReason"] == "flow_behind"
    assert step["i"] == 0
    assert _step(pi, 1, current_setpoint=39, last_recommendation=38)["integrated"] is True

    pi = ppi.PositionalPIController(3, 3)
    assert _step(pi, 1, last_raw_recommendation=61)["holdReason"] == "at_limit"
    assert _step(pi, -1, last_raw_recommendation=19)["holdReason"] == "at_limit"
    assert _step(pi, -1, last_raw_recommendation=61)["integrated"] is True


@pytest.mark.parametrize("pause", ["coast", "defrost", "dhw"])
def test_pause_freezes_integral(pause: str) -> None:
    pi = ppi.PositionalPIController(3, 3)
    step = _step(pi, 1, pause=pause)
    assert step["holdReason"] == pause
    assert step["i"] == 0


def test_restore_integral_and_output() -> None:
    pi = ppi.PositionalPIController(3, 3)
    pi.restore_integral(10)
    assert pi.get_integral() == 6
    pi.restore_integral(math.nan)
    assert pi.get_integral() == 0
    pi.restore_integral(1)
    assert pi.output(0.5) == pytest.approx(2.5)
    assert pi.get_integral() == 1


def test_control_params_presets_and_manual() -> None:
    assert ppi.resolve_control_params(
        {"adaptive_control_mode": "positional_radiator", "adaptive_pos_kp": 5}
    ) == {
        "mode": "positional",
        "emitter": "radiator",
        "source": "preset",
        "kp": 3,
        "tiHours": 3,
        "coastEnabled": False,
    }
    floor = ppi.resolve_control_params({"adaptive_control_mode": "positional_floor"})
    assert (floor["tiHours"], floor["coastEnabled"]) == (6, False)
    manual = ppi.resolve_control_params(
        {
            "adaptive_control_mode": "positional_manual",
            "adaptive_pos_kp": 4,
            "adaptive_pos_ti": 1.5,
            "adaptive_coast_enabled": False,
        }
    )
    assert (manual["mode"], manual["kp"], manual["tiHours"], manual["coastEnabled"]) == (
        "positional",
        4,
        1.5,
        False,
    )
    assert ppi.resolve_control_params({}) == {
        "mode": "classic",
        "emitter": "manual",
        "source": "manual",
        "kp": 3,
        "tiHours": 3,
        "coastEnabled": True,
    }
    assert ppi.resolve_control_params({"adaptive_control_mode": "positional"})["mode"] == "classic"
    assert (
        ppi.resolve_control_params({"adaptive_pos_kp": True})["kp"] == 3
    )  # booleans are not numbers


def test_app_curve_and_basis() -> None:
    assert ppi.app_curve_value(40, 25, -15) == pytest.approx(40)
    assert ppi.app_curve_value(40, 25, 15) == pytest.approx(25)
    assert ppi.app_curve_value(40, 25, 0) == pytest.approx(32.5)
    base = {
        "curve_source": "auto",
        "heat_pump_curve": 36,
        "app_curve": {"atMinus15": 40, "atPlus15": 25},
        "outdoor_temp": 0,
        "flat_basis": 38,
    }
    assert ppi.resolve_basis(**base) == {"value": 36, "source": "heat_pump_curve"}  # type: ignore[arg-type]
    assert ppi.resolve_basis(**{**base, "heat_pump_curve": 3.6}) == {
        "value": 32.5,
        "source": "app_curve",
    }  # type: ignore[arg-type]
    assert ppi.resolve_basis(**{**base, "curve_source": "app", "outdoor_temp": None}) == {
        "value": 38,
        "source": "flat",
    }  # type: ignore[arg-type]
    assert (
        ppi.resolve_basis(
            **{**base, "heat_pump_curve": None, "outdoor_temp": None, "flat_basis": None}
        )
        is None
    )  # type: ignore[arg-type]
    assert ppi.plausible_curve_value(80) is None


def test_limit_target_shift_rate() -> None:
    five_min = 5 * 60 * 1000
    assert ppi.limit_target_shift(-0.28, 0.45, five_min) == pytest.approx(0.43)
    assert ppi.limit_target_shift(0.45, 0, five_min) == pytest.approx(0.02)
    assert ppi.limit_target_shift(0.01, 0, five_min) == pytest.approx(0.01)
    assert ppi.limit_target_shift(-0.28, 0.45, 2 * five_min) == pytest.approx(0.41)
    shift = 0.45
    for _ in range(12):
        shift = ppi.limit_target_shift(-0.28, shift, five_min)
    assert shift == pytest.approx(0.21)
    for _ in range(36):
        shift = ppi.limit_target_shift(-0.28, shift, five_min)
    assert shift == pytest.approx(-0.28)
    assert ppi.limit_target_shift(math.nan, 0.3, five_min) == 0
    assert ppi.limit_target_shift(0.4, math.nan, five_min) == 0.4
    assert ppi.limit_target_shift(0.4, 0, 0) == 0.4


def test_room_target_shift_and_feedforward() -> None:
    assert ppi.room_target_shift({"efficiency": -0.1, "cost": -0.3}) == pytest.approx(-0.4)
    assert ppi.room_target_shift({"efficiency": 2, "cost": 1}) == pytest.approx(1.5)
    assert ppi.room_target_shift({"efficiency": -2, "cost": -1}) == pytest.approx(-1.5)
    assert ppi.room_target_shift({"efficiency": math.nan, "cost": 0}) == 0
    assert ppi.app_curve_slope({"atMinus15": 50, "atPlus15": 35}) == pytest.approx(0.5)
    assert ppi.app_curve_slope({"atMinus15": 30, "atPlus15": 35}) == 0
    assert ppi.app_curve_slope({"atMinus15": 200, "atPlus15": 20}) == 3
    curve: ppi.AppCurve = {"atMinus15": 50, "atPlus15": 35}
    assert ppi.basis_feedforward(
        -0.4, {"value": 40, "source": "app_curve"}, curve
    ) == pytest.approx(-0.6)
    assert ppi.basis_feedforward(
        -0.4, {"value": 40, "source": "heat_pump_curve"}, curve
    ) == pytest.approx(-0.6)
    assert ppi.basis_feedforward(-0.4, {"value": 40, "source": "flat"}, curve) == pytest.approx(
        -0.4
    )


def test_round_recommendation_hysteresis() -> None:
    previous: float = 41
    for raw in (41.4, 41.6, 41.3, 41.7, 41.4, 41.74):
        previous = ppi.round_recommendation(raw, previous)
        assert previous == 41
    assert ppi.round_recommendation(41.75, 41) == 42
    assert ppi.round_recommendation(41.4, 42) == 42
    assert ppi.round_recommendation(41.25, 42) == 41
    assert ppi.round_recommendation(40.26, 41) == 41
    assert ppi.round_recommendation(40.25, 41) == 40
    assert ppi.round_recommendation(44.2, 41) == 44
    assert ppi.round_recommendation(36.6, 41) == 37
    assert ppi.round_recommendation(41.6, None) == 42
    assert ppi.round_recommendation(41.6, math.nan) == 42
    assert ppi.round_recommendation(41.6, 41, 0.5) == 42
    assert ppi.round_recommendation(41.6, 41, 1) == 41
    assert ppi.round_recommendation(-1.5, None) == -1  # JS Math.round half towards +infinity


def test_fixed_curves() -> None:
    assert len(ppi.FIXED_CURVES) == 16
    assert ppi.fixed_curve_for("hh1") == {"atMinus15": 54, "atPlus15": 51}
    assert ppi.fixed_curve_for("hl8") == {"atMinus15": 28, "atPlus15": 25}
    for bad in ("none", "HH1", "toString", 5, None):
        assert ppi.fixed_curve_for(bad) is None
    for curve in ppi.FIXED_CURVES.values():
        assert curve["atMinus15"] >= curve["atPlus15"]


def test_diy_curve_to_app_curve() -> None:
    assert ppi.diy_curve_to_app_curve(-0.5, 45) == {"atMinus15": 45, "atPlus15": 30}
    assert ppi.diy_curve_to_app_curve(-0.33, 44.5) == {"atMinus15": 45, "atPlus15": 35}
    assert ppi.diy_curve_to_app_curve(0, 40) is None
    assert ppi.diy_curve_to_app_curve(0.2, 30) is None
    assert ppi.diy_curve_to_app_curve(-1, 70) is None
    assert ppi.diy_curve_to_app_curve(math.nan, 40) is None


def test_combine_target_shifts_takes_larger_magnitude() -> None:
    """0.12.0: price optimizer and hub price shift are never summed."""
    assert ppi.combine_target_shifts(0.4, 1.0) == 1.0
    assert ppi.combine_target_shifts(0.8, 0.5) == 0.8
    assert ppi.combine_target_shifts(-1.2, 1.0) == -1.2
    assert ppi.combine_target_shifts(0.5, 0.5) == 0.5
    assert ppi.combine_target_shifts(0.3, 0.0) == 0.3
    assert ppi.combine_target_shifts(0.3, math.nan) == 0.3
    assert ppi.combine_target_shifts(math.nan, 0.6) == 0.6


def test_price_shift_pause_holds_integral() -> None:
    """The hub price shift pause holds the integral; P still acts on the full error."""
    pi = ppi.PositionalPIController(3, 3)
    step = _step(pi, 1.0, pause="price_shift")
    assert step["holdReason"] == "price_shift"
    assert step["integrated"] is False
    assert (step["p"], step["i"], step["u"]) == (3.0, 0, 3.0)
