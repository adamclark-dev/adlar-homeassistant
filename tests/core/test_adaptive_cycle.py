"""Unit tests for core/adaptive/adaptive_cycle.py (from test/unit/adaptive-control-service,
skipped-cycle-diagnostics, outdoor-temp-source and optimizer-settings tests)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.adaptive_cycle import (
    AdaptiveController,
    BuildingInputs,
    CycleInputs,
)

NOW = 1_768_367_100_000
CYCLE = 300_000
BASE_SETTINGS: dict[str, Any] = {
    "adaptive_min_setpoint": 18,
    "adaptive_cooldown_hysteresis": 0.3,
    "adaptive_cooldown_offset": 1.0,
    "adaptive_cooldown_strength": 0.8,
    "price_optimizer_enabled": False,
    "cop_optimizer_enabled": False,
    "wind_correction_enabled": False,
    "enable_weather_forecast": False,
}


class StubDecisionMaker:
    """Decision maker returning scripted adjustments (classic) or passing comfort through."""

    def __init__(self, adjustments: list[float] | None = None, cost: float = 0.0) -> None:
        self.adjustments = adjustments
        self.cost = cost
        self.calls: list[dict[str, Any]] = []
        self.i = 0

    def get_comfort_anchor(self) -> float:
        return 0.6

    def get_priorities(self) -> dict[str, float]:
        return {"comfort": 0.6, "efficiency": 0.25, "cost": 0.15}

    def combine_actions_with_thermal(  # noqa: PLR0917 - mirrors the real signature
        self,
        heating: Mapping[str, Any] | None,
        cop: Any,
        price: Any,
        thermal: Any,
        metrics: Mapping[str, Any],
        coast: Any = None,
    ) -> dict[str, Any]:
        self.calls.append({"heating": heating, "thermal": thermal, "metrics": dict(metrics)})
        if self.adjustments is not None:
            final = self.adjustments[min(self.i, len(self.adjustments) - 1)]
            self.i += 1
            comfort = final
        else:
            comfort = (heating["temperatureAdjustment"] if heating else 0) * 0.6
            final = comfort + self.cost
        return {
            "finalAdjustment": final,
            "priority": "medium",
            "reasoning": ["test decision"],
            "breakdown": {
                "comfort": comfort,
                "efficiency": 0,
                "cost": self.cost,
                "thermal": 0,
                "coast": 0,
            },
            "effectiveWeights": {
                "comfort": 0.6,
                "efficiency": 0,
                "cost": 0,
                "thermal": 0,
                "coast": 0,
            },
        }


def make(settings: dict[str, Any] | None = None, **dm: Any) -> AdaptiveController:
    ctl = AdaptiveController({**BASE_SETTINGS, **(settings or {})}, now_ms=NOW)
    ctl.decision_maker = StubDecisionMaker(**dm)  # type: ignore[assignment]
    return ctl


def inputs(**overrides: Any) -> CycleInputs:
    values: dict[str, Any] = {
        "indoor_temp": 20,
        "current_setpoint": 35,
        "desired_indoor": 20,
        "outdoor_temp": 5,
        "outlet_temp": 43.5,
        "building": BuildingInputs(
            enabled=True, confidence=0, tau=50, sample_count=0, learned_c=15, learned_ua=0.3
        ),
        "thermal_action": {"adjustment": 0, "reason": "test thermal", "priority": "low"},
    }
    values.update(overrides)
    return CycleInputs(**values)


def test_accumulates_fractional_advice_and_settles_applied_recommendations() -> None:
    ctl = make(adjustments=[0.4, 0.4, 0])
    ctl.run_cycle(inputs(), NOW)
    assert ctl.state.accumulated_adjustment == pytest.approx(0.4)
    assert ctl.state.last_recommended_temp == 35
    result = ctl.run_cycle(inputs(), NOW + CYCLE)
    assert ctl.state.accumulated_adjustment == pytest.approx(0.8)
    assert ctl.state.last_recommended_temp == 36
    assert result.simulated_target == 36
    ctl.run_cycle(inputs(current_setpoint=36), NOW + 2 * CYCLE)
    assert ctl.state.accumulated_adjustment == pytest.approx(-0.2)


def test_manual_setpoint_change_leaves_accumulator_alone() -> None:
    ctl = make(adjustments=[0])
    ctl.state.accumulated_adjustment = 1.2
    ctl.state.last_observed_setpoint = 35
    ctl.state.last_recommended_temp = 36
    ctl.run_cycle(inputs(current_setpoint=38), NOW)
    assert ctl.state.accumulated_adjustment == pytest.approx(1.2)


def test_coast_helpers() -> None:
    ctl = make(adjustments=[0])
    ctl._record_indoor_temp(21.35)
    assert ctl._is_cooldown_confirmed(21.35, 21.0) is False
    ctl._record_indoor_temp(21.42)
    assert ctl._is_cooldown_confirmed(21.42, 21.0) is True
    adj, _outlet, _mult, _rate = ctl._compute_coast_adjustment(45, True, 60)
    assert -1.5 <= adj <= 0
    assert ctl._is_cooldown_exit_condition(21.1, 21.0) is True
    ctl.state.indoor_temp_history = [21.6, 21.4, 21.2]
    assert ctl._is_stale_coast(-0.2) is True
    assert ctl._is_stale_coast(-0.8) is False


def test_recommendation_capped_at_max_setpoint() -> None:
    ctl = make({"adaptive_max_setpoint": 36}, adjustments=[2, 0])
    result = ctl.run_cycle(inputs(), NOW)
    assert ctl.state.last_recommended_temp == 36
    assert result.simulated_target == 36
    hard = make(adjustments=[2, 0])
    hard.run_cycle(inputs(current_setpoint=64), NOW)
    assert hard.state.last_recommended_temp == 65


def test_changed_max_setpoint_reaches_cop_optimizer() -> None:
    ctl = make(adjustments=[0])
    ctl.apply_settings({"adaptive_max_setpoint": 32}, ["adaptive_max_setpoint"])
    assert ctl.cop_optimizer.get_diagnostics()["configuration"]["tempRange"].endswith("-32°C")
    ctl.apply_settings({"adaptive_max_setpoint": 65}, ["adaptive_max_setpoint"])
    assert ctl.cop_optimizer.get_diagnostics()["configuration"]["tempRange"].endswith("-55°C")


def test_positional_advice_is_basis_plus_pi_without_accumulator() -> None:
    ctl = make({"adaptive_control_mode": "positional_radiator", "adaptive_curve_at_minus15": 200})
    # implausible app curve and no heat pump curve: the flat basis (setpoint at activation) applies
    result = ctl.run_cycle(inputs(indoor_temp=19.5), NOW)
    assert ctl.state.last_recommended_temp == 37  # 35 + 3*0.5 + 0.5*3/36 -> 36.54 -> 37
    assert result.simulated_target == 37
    assert ctl.state.flat_basis == 35
    assert ctl.positional_pi.get_integral() == pytest.approx(0.5 * 3 / 36)
    assert ctl.state.accumulated_adjustment == 0


def test_switching_classic_to_positional_resets_accumulator() -> None:
    ctl = make(adjustments=[0.4])
    ctl.run_cycle(inputs(), NOW)
    assert ctl.state.accumulated_adjustment > 0.39
    ctl.settings["adaptive_control_mode"] = "positional_manual"
    ctl.decision_maker = StubDecisionMaker()  # type: ignore[assignment]
    ctl.run_cycle(inputs(), NOW + CYCLE)
    assert ctl.state.accumulated_adjustment == 0
    assert ctl.state.last_control_mode == "positional"


@pytest.mark.parametrize(
    ("emitter", "expected"), [("radiator", False), ("floor", False), ("manual", True)]
)
def test_presets_keep_coast_off(emitter: str, expected: bool) -> None:
    ctl = make({"adaptive_control_mode": f"positional_{emitter}"})
    for i in range(3):
        ctl.run_cycle(inputs(indoor_temp=21.5), NOW + i * CYCLE)
    assert ctl.state.coast_active is expected


def test_app_curve_as_basis() -> None:
    ctl = make(
        {
            "adaptive_control_mode": "positional_manual",
            "adaptive_curve_source": "app",
            "adaptive_curve_at_minus15": 40,
            "adaptive_curve_at_plus15": 25,
        }
    )
    ctl.run_cycle(inputs(), NOW)
    assert ctl.state.last_recommended_temp == 30  # outdoor 5: 40 - 0.5*20
    assert ctl.state.last_basis == {"value": 30, "source": "app_curve"}


def test_price_shifts_room_target_and_basis_follows() -> None:
    settings = {
        "adaptive_control_mode": "positional_manual",
        "adaptive_curve_source": "app",
        "adaptive_curve_at_minus15": 40,
        "adaptive_curve_at_plus15": 25,
    }
    ctl = make(settings, cost=-0.4)
    ctl.run_cycle(inputs(), NOW)
    assert ctl.state.last_target_shift == pytest.approx(-0.02)
    assert ctl.state.last_feedforward == pytest.approx(-0.03)
    ctl.state.last_target_shift = -0.4
    ctl.state.last_recommended_temp = None
    ctl.state.last_raw_recommendation = None
    ctl.positional_pi.reset()
    dm = StubDecisionMaker(cost=-0.4)
    ctl.decision_maker = dm  # type: ignore[assignment]
    ctl.run_cycle(inputs(), NOW + CYCLE)
    assert ctl.state.last_recommended_temp == 28
    assert ctl.state.last_target_shift == pytest.approx(-0.4)
    assert ctl.state.last_feedforward == pytest.approx(-0.6)
    assert ctl.positional_pi.get_integral() == pytest.approx(-0.4 * 3 / 36)
    assert len(dm.calls) == 2
    assert dm.calls[0]["heating"] is None
    assert all(
        c["thermal"] is None and c["metrics"].get("thermalExcluded") is True for c in dm.calls
    )
    control = ctl._get_control_diagnostics()
    assert (control["targetShift"], control["feedforward"]) == (-0.4, -0.6)


def test_classic_keeps_thermal_component() -> None:
    ctl = make(cost=-0.4)
    ctl.run_cycle(inputs(), NOW)
    dm = ctl.decision_maker
    assert len(dm.calls) == 1  # type: ignore[attr-defined]
    assert dm.calls[0]["thermal"] is not None  # type: ignore[attr-defined]
    assert "thermalExcluded" not in dm.calls[0]["metrics"]  # type: ignore[attr-defined]
    assert ctl.state.last_target_shift == 0


@pytest.mark.parametrize(("confidence", "expected_c"), [(30, 15), (80, 22)])
def test_model_parameters_only_from_50_percent(confidence: float, expected_c: float) -> None:
    ctl = make(adjustments=[0])
    building = BuildingInputs(
        enabled=True, confidence=confidence, tau=50, sample_count=0, learned_c=22, learned_ua=0.3
    )
    ctl.run_cycle(inputs(building=building), NOW)
    assert ctl.price_optimizer.get_thermal_capacity() == expected_c


def test_preset_prefills_app_curve_until_user_sets_it() -> None:
    ctl = make(adjustments=[0])
    assert ctl.apply_settings(
        {"adaptive_control_mode": "positional_floor"}, ["adaptive_control_mode"]
    ) == {
        "adaptive_curve_at_minus15": 35,
        "adaptive_curve_at_plus15": 27,
    }
    updates = ctl.apply_settings(
        {"adaptive_control_mode": "positional_radiator"}, ["adaptive_control_mode"]
    )
    assert updates["adaptive_curve_at_minus15"] == 50
    ctl.apply_settings({"adaptive_curve_at_minus15": 55}, ["adaptive_curve_at_minus15"])
    assert (
        ctl.apply_settings({"adaptive_control_mode": "positional_floor"}, ["adaptive_control_mode"])
        == {}
    )
    assert ctl.state.curve_user_set is True


def test_fixed_curve_fills_both_fields() -> None:
    ctl = make(adjustments=[0])
    updates = ctl.apply_settings(
        {"adaptive_curve_fixed": "hh7", "adaptive_control_mode": "positional_floor"},
        ["adaptive_curve_fixed", "adaptive_control_mode"],
    )
    assert updates == {
        "adaptive_curve_at_minus15": 44,
        "adaptive_curve_at_plus15": 36,
        "adaptive_curve_fixed": "none",
    }
    assert ctl.apply_settings({"adaptive_curve_fixed": "none"}, ["adaptive_curve_fixed"]) == {}


def test_no_cop_advice_without_valid_measurement() -> None:
    ctl = make({"cop_optimizer_enabled": True}, adjustments=[0, 0, 0])
    calls: list[tuple[Any, ...]] = []

    def record(*args: Any) -> None:
        calls.append(args)

    ctl.cop_optimizer.calculate_action = record  # type: ignore[method-assign, assignment]
    ctl.run_cycle(inputs(cop=None), NOW)
    ctl.run_cycle(inputs(cop=0), NOW + CYCLE)
    assert calls == []
    ctl.run_cycle(inputs(cop=3.1, cop_daily=0), NOW + 2 * CYCLE)
    assert len(calls) == 1
    assert calls[0][:2] == (3.1, 3.1)


def test_skipped_cycles_are_reported_once_per_reason() -> None:
    ctl = make(adjustments=[0])
    first = ctl.run_cycle(inputs(desired_indoor=None), NOW)
    assert first.skipped_reason == "no_desired_indoor_temperature"
    assert (
        first.diagnostics is not None
        and first.diagnostics["cycleSkipped"] == "no_desired_indoor_temperature"
    )
    assert first.diagnostics["timestamp"].endswith("Z")
    again = ctl.run_cycle(inputs(desired_indoor=None), NOW + CYCLE)
    assert again.diagnostics is None
    other = make(adjustments=[0])
    reasons = [
        other.run_cycle(inputs(indoor_temp=None, desired_indoor=None), NOW).diagnostics,
        other.run_cycle(inputs(desired_indoor=None), NOW + CYCLE).diagnostics,
    ]
    assert [r["cycleSkipped"] for r in reasons if r] == [
        "no_indoor_temperature",
        "no_desired_indoor_temperature",
    ]


def test_start_and_stop() -> None:
    ctl = make(adjustments=[0])
    with pytest.raises(ValueError, match="DPS 4"):
        ctl.start(None)
    started = ctl.start(35)
    assert started.simulated_target == 35
    assert started.events[0].tokens["status"] == "simulate"
    ctl.state.coast_active = True
    stopped = ctl.stop()
    assert ctl.state.coast_active is False
    assert stopped.events[0].tokens["status"] == "disabled"


def test_hub_offset_classic_adds_only_its_change() -> None:
    """Classic: the heating hub offset reaches the accumulator once, not every cycle."""
    ctl = make(adjustments=[0])
    ctl.run_cycle(inputs(hub_offset=1.0), NOW)
    assert ctl.state.accumulated_adjustment == pytest.approx(1.0)
    assert ctl.state.last_recommended_temp == 36
    # the recommendation was applied: settled, and the unchanged offset adds nothing
    ctl.run_cycle(inputs(current_setpoint=36, hub_offset=1.0), NOW + CYCLE)
    assert ctl.state.accumulated_adjustment == pytest.approx(0.0)
    # hub releases its offset: one step back
    ctl.run_cycle(inputs(current_setpoint=36, hub_offset=0.0), NOW + 2 * CYCLE)
    assert ctl.state.accumulated_adjustment == pytest.approx(-1.0)
    assert ctl.state.last_recommended_temp == 35


def test_hub_offset_positional_is_absolute_and_persisted() -> None:
    settings = {"adaptive_control_mode": "positional_radiator", "adaptive_curve_at_minus15": 200}
    plain = make(settings)
    with_hub = make(settings)
    base = plain.run_cycle(inputs(indoor_temp=19.5), NOW).recommended_setpoint
    result = with_hub.run_cycle(inputs(indoor_temp=19.5, hub_offset=2.0), NOW)
    assert base is not None and result.recommended_setpoint == base + 2
    restored = make(settings)
    restored.restore(with_hub.to_dict(), now_ms=NOW)
    assert restored.state.last_hub_offset == 2.0


# ---- hub price shift (0.12.0)

PRICE_SHIFT_SETTINGS: dict[str, Any] = {
    "adaptive_control_mode": "positional_manual",
    "adaptive_curve_source": "app",
    "adaptive_curve_at_minus15": 40,
    "adaptive_curve_at_plus15": 25,  # slope 0.5, basis 30 at 5 °C outdoor
}


def test_hub_price_shift_feedforward_and_integral_hold() -> None:
    """The basis follows the shift at once, P acts on the full error, the integral is held."""
    ctl = make(PRICE_SHIFT_SETTINGS)
    # hub target 21 = comfort 20 + 1.0 cheap-rate boost
    result = ctl.run_cycle(inputs(indoor_temp=20.5, desired_indoor=21.0, price_shift_c=1.0), NOW)
    step = ctl.state.last_positional_step
    assert step is not None
    assert step["error"] == pytest.approx(0.5)
    assert step["holdReason"] == "price_shift"
    assert ctl.positional_pi.get_integral() == 0
    assert ctl.state.last_feedforward == pytest.approx(1.5)  # (1 + 0.5) * 1.0
    assert ctl.state.last_target_shift == 0  # the optimizer's own shift is untouched
    assert ctl.state.last_hub_price_shift == 1.0
    assert result.recommended_setpoint == 33  # basis 30 + P 1.5 + feed-forward 1.5
    assert result.diagnostics is not None
    control = result.diagnostics["control"]
    assert (control["hubPriceShift"], control["integralHold"]) == (1.0, "price_shift")
    assert any("hub cheap-rate +1.00°C" in line for line in result.diagnostics["reasoning"])

    # boost over: the integral resumes and the feed-forward is gone
    result = ctl.run_cycle(
        inputs(indoor_temp=19.5, desired_indoor=20.0, current_setpoint=33), NOW + CYCLE
    )
    step = ctl.state.last_positional_step
    assert step is not None and step["holdReason"] is None
    assert ctl.positional_pi.get_integral() == pytest.approx(0.5 * 3 / 36)
    assert ctl.state.last_feedforward == 0
    assert ctl.state.last_hub_price_shift == 0
    assert result.diagnostics is not None
    assert result.diagnostics["control"]["hubPriceShift"] is None


@pytest.mark.parametrize("shift", [0.0, 0.04, -0.04])
def test_no_hub_price_shift_changes_nothing(shift: float) -> None:
    """Zero (or below 0.05 °C) behaves exactly like before 0.12.0."""
    plain = make(PRICE_SHIFT_SETTINGS)
    shifted = make(PRICE_SHIFT_SETTINGS)
    for i in range(3):
        a = plain.run_cycle(inputs(indoor_temp=19.6), NOW + i * CYCLE)
        b = shifted.run_cycle(inputs(indoor_temp=19.6, price_shift_c=shift), NOW + i * CYCLE)
        assert a.recommended_setpoint == b.recommended_setpoint
        assert plain.positional_pi.get_integral() == shifted.positional_pi.get_integral()
        assert plain.state.last_feedforward == shifted.state.last_feedforward
        assert plain.state.last_positional_step == shifted.state.last_positional_step
    assert shifted.positional_pi.get_integral() > 0
    assert shifted.state.last_hub_price_shift == 0


def test_hub_price_shift_classic_unchanged() -> None:
    """Classic mode ignores the shift (it is already part of the desired temperature)."""
    plain = make(adjustments=[0.4])
    shifted = make(adjustments=[0.4])
    a = plain.run_cycle(inputs(desired_indoor=21.0), NOW)
    b = shifted.run_cycle(inputs(desired_indoor=21.0, price_shift_c=1.0), NOW)
    assert a.recommended_setpoint == b.recommended_setpoint
    assert plain.state.accumulated_adjustment == shifted.state.accumulated_adjustment
    assert shifted.state.last_hub_price_shift == 0


@pytest.mark.parametrize(
    ("optimizer", "hub", "expected"),
    [(0.8, 0.5, 0.8), (0.4, 1.0, 1.0), (-0.6, 1.0, 1.0)],
)
def test_hub_price_shift_not_summed_with_price_optimizer(
    optimizer: float, hub: float, expected: float
) -> None:
    """With the price optimizer shifting too, the larger shift by magnitude is used."""
    ctl = make(PRICE_SHIFT_SETTINGS, cost=optimizer)
    ctl.state.last_target_shift = optimizer  # already ramped up (rate limit)
    ctl.run_cycle(inputs(indoor_temp=20.0, desired_indoor=20.0 + hub, price_shift_c=hub), NOW)
    assert ctl.state.last_target_shift == pytest.approx(optimizer)
    step = ctl.state.last_positional_step
    assert step is not None
    assert step["error"] == pytest.approx(expected)  # comfort 20 + combined shift - indoor 20
    assert ctl.state.last_feedforward == pytest.approx(1.5 * expected)
    assert ctl.positional_pi.get_integral() == 0


def test_hub_price_shift_not_recorded_for_autotune() -> None:
    """Cycles with a hub price shift do not feed the self-tuning curve."""
    ctl = make(PRICE_SHIFT_SETTINGS)
    ctl.run_cycle(inputs(desired_indoor=21.0, price_shift_c=1.0, autotune_eligible=True), NOW)
    assert ctl.autotune.bins == {}
    ctl.run_cycle(inputs(autotune_eligible=True), NOW + CYCLE)
    assert ctl.autotune.bins != {}
