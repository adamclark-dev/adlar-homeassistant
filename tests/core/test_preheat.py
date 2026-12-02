"""Port of test/unit/preheat-estimate.test.js (G14, ADR-062 B7)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import json
import math

import pytest

from custom_components.adlar_heatpump.core.building.heating_power_history import HeatingPowerHistory
from custom_components.adlar_heatpump.core.building.preheat import (
    PREHEAT_GOAL_MARGIN,
    PreHeatConditions,
    calculate_pre_heat_duration,
    estimate_pre_heat_duration,
)
from custom_components.adlar_heatpump.core.building.sampler import BuildingModelSampler

HOUR = 3600 * 1000
TAU = 50
CONDITIONS = PreHeatConditions(UA=0.3, p_int=0.3, outdoor_temp=5, max_heating_power_kw=8)


def physical_hours(t_in: float, target: float, c: PreHeatConditions = CONDITIONS) -> float:
    t_eq = c.outdoor_temp + (c.max_heating_power_kw + c.p_int) / c.UA
    goal = target - PREHEAT_GOAL_MARGIN
    return TAU * math.log((t_eq - t_in) / (t_eq - goal))


def test_without_conditions_classes_apply() -> None:
    assert estimate_pre_heat_duration(TAU, 19, 21, None) == calculate_pre_heat_duration(TAU, 2)
    assert estimate_pre_heat_duration(15, 20, 21, None) == 4


def test_invalid_conditions_fall_back() -> None:
    for bad in (
        replace(CONDITIONS, UA=0),
        replace(CONDITIONS, max_heating_power_kw=0),
        replace(CONDITIONS, outdoor_temp=math.nan),
    ):
        assert estimate_pre_heat_duration(TAU, 19, 21, bad) == calculate_pre_heat_duration(TAU, 2)


def test_no_rise_gives_zero() -> None:
    assert estimate_pre_heat_duration(TAU, 21, 21, CONDITIONS) == 0
    assert estimate_pre_heat_duration(TAU, 22, 21, CONDITIONS) == 0


def test_small_rise_uses_classes() -> None:
    assert estimate_pre_heat_duration(TAU, 20.75, 21, CONDITIONS) == calculate_pre_heat_duration(
        TAU, 0.25
    )
    assert estimate_pre_heat_duration(TAU, 20.5, 21, CONDITIONS) == calculate_pre_heat_duration(
        TAU, 0.5
    )


def test_large_rise_uses_physics() -> None:
    hours = estimate_pre_heat_duration(TAU, 17, 21, CONDITIONS)
    assert abs(hours - physical_hours(17, 21)) < 1e-9
    assert 13 < hours < 14


def test_blend_between() -> None:
    blend = 0.5 * calculate_pre_heat_duration(TAU, 1) + 0.5 * physical_hours(20, 21)
    hours = estimate_pre_heat_duration(TAU, 20, 21, CONDITIONS)
    assert hours >= blend - 1e-9
    assert hours < calculate_pre_heat_duration(TAU, 1)


def test_larger_rise_never_shorter() -> None:
    for ua in (0.15, 0.3, 0.6):
        for outdoor in (-5, 5, 12):
            for power in (3, 6, 10):
                c = replace(CONDITIONS, UA=ua, outdoor_temp=outdoor, max_heating_power_kw=power)
                for tau in (5, 25, 60):
                    previous = 0.0
                    delta = 0.1
                    while delta <= 4.001:
                        hours = estimate_pre_heat_duration(tau, 21 - delta, 21, c)
                        assert hours >= previous - 1e-9, (ua, outdoor, power, tau, delta)
                        previous = hours
                        delta += 0.1


def test_unreachable_goal_gives_maximum() -> None:
    weak = replace(CONDITIONS, max_heating_power_kw=1)
    assert estimate_pre_heat_duration(TAU, 18, 21, weak) == 48
    assert estimate_pre_heat_duration(TAU, 18, 21, weak, 24) == 24


def fill_hours(
    history: HeatingPowerHistory,
    start: int,
    hours: int,
    kw_at: Callable[[int, int], float] = lambda _h, _i: 4,
) -> None:
    for h in range(hours):
        for i in range(12):
            history.add_sample(start + h * HOUR + i * 5 * 60 * 1000, kw_at(h, i))


def test_history_hourly_mean_includes_off_samples() -> None:
    history = HeatingPowerHistory()
    start = 1000 * HOUR
    fill_hours(history, start, 25, lambda _h, i: 6 if i < 6 else 0)
    history.add_sample(start + 25 * HOUR, 0)
    assert history.get_hour_count() == 25
    assert history.get_max_hourly_mean_kw(start + 25 * HOUR) == 3


def test_history_none_below_one_day() -> None:
    history = HeatingPowerHistory()
    start = 1000 * HOUR
    fill_hours(history, start, 23)
    history.add_sample(start + 23 * HOUR, 4)
    assert history.get_hour_count() == 23
    assert history.get_max_hourly_mean_kw(start + 23 * HOUR) is None


def test_history_hour_with_few_samples() -> None:
    history = HeatingPowerHistory()
    start = 1000 * HOUR
    for i in range(5):
        history.add_sample(start + i * 5 * 60 * 1000, 9)
    assert history.add_sample(start + HOUR, 1) is False
    assert history.get_hour_count() == 0


def test_history_reports_completed_hour() -> None:
    history = HeatingPowerHistory()
    start = 1000 * HOUR
    fill_hours(history, start, 1)
    assert history.add_sample(start + HOUR, 4) is True
    assert history.add_sample(start + HOUR + 5 * 60 * 1000, 4) is False


def test_history_drops_hours_older_than_a_week() -> None:
    history = HeatingPowerHistory()
    start = 1000 * HOUR
    fill_hours(history, start, 200, lambda h, _i: 9 if h < 24 else 4)
    now = start + 200 * HOUR
    history.add_sample(now, 4)
    assert history.get_max_hourly_mean_kw(now) == 4
    assert history.get_hour_count() <= HeatingPowerHistory.MAX_HOURS


def test_thermal_power_capped() -> None:
    assert HeatingPowerHistory.thermal_power_kw(1000, 3.5) == 3.5
    assert HeatingPowerHistory.thermal_power_kw(1000, 25) == 8
    assert HeatingPowerHistory.thermal_power_kw(4000, 7) == 20
    assert HeatingPowerHistory.thermal_power_kw(1000, None) == 0
    assert HeatingPowerHistory.thermal_power_kw(1000, 0) == 0


def test_history_round_trip_and_invalid() -> None:
    history = HeatingPowerHistory()
    start = 1000 * HOUR
    fill_hours(history, start, 30)
    restored = HeatingPowerHistory()
    assert restored.restore_state(json.loads(json.dumps(history.get_state()))) is True
    assert restored.get_state() == history.get_state()
    empty = HeatingPowerHistory()
    assert empty.restore_state(None) is False
    assert (
        empty.restore_state({"hours": [{"hour": "x", "meanKw": 3}, {"hour": 5, "meanKw": -1}]})
        is False
    )
    assert empty.get_hour_count() == 0


def test_pre_heat_conditions_combine_model_outdoor_and_history() -> None:
    sampler = BuildingModelSampler({"building_profile": "average"})
    now = 500_000 * HOUR
    fill_hours(sampler.power_history, now - 30 * HOUR, 30, lambda h, _i: 7 if h == 10 else 3)
    for h in range(20):
        for i in range(12):
            sampler.model_history.add_sample(
                now - 20 * HOUR + h * HOUR + i * 300000, {"C": 15, "UA": 0.25, "pInt": 0.4}
            )
    sampler.model_history.add_sample(now, {"C": 15, "UA": 0.25, "pInt": 0.4})
    conditions = sampler.get_pre_heat_conditions(now, -2)
    assert conditions is not None
    assert pytest.approx(0.25) == conditions.UA
    assert conditions.p_int == pytest.approx(0.4)
    assert conditions.outdoor_temp == -2
    assert conditions.max_heating_power_kw == pytest.approx(7)
    assert sampler.get_pre_heat_conditions(now, None) is None
