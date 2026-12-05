"""Tests of the self-tuning heating curve (core/adaptive/curve_autotune.py, 0.10.0)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.adaptive.adaptive_cycle import (
    AdaptiveController,
    CycleInputs,
)
from custom_components.adlar_heatpump.core.adaptive.curve_autotune import (
    HOUR_MS,
    MIN_SAMPLES_PER_HOUR,
    CurveAutotune,
)
from custom_components.adlar_heatpump.core.adaptive.positional_pi import AppCurve

AMS = ZoneInfo("Europe/Amsterdam")
# 2026-01-20 00:30 local (UTC+1)
NOW = datetime(2026, 1, 19, 23, 30, tzinfo=UTC).timestamp() * 1000
CURVE: AppCurve = {"atMinus15": 39, "atPlus15": 36}


def fill(
    tune: CurveAutotune, hours: int, integral: Any, outdoor: Any = 5.0, end: float = NOW
) -> None:
    """Record ``hours`` full hours ending at ``end`` (6 samples per hour).

    ``integral`` / ``outdoor`` may be callables of the hour index.
    """
    for h in range(hours):
        hour_start = end - (hours - h) * HOUR_MS
        i = integral(h) if callable(integral) else integral
        t = outdoor(h) if callable(outdoor) else outdoor
        for k in range(MIN_SAMPLES_PER_HOUR):
            tune.record(hour_start + k * 300_000, i, t)


def test_offset_learning_moves_both_points_by_half_the_mean_integral() -> None:
    tune = CurveAutotune()
    fill(tune, 30, 1.2)
    result = tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0)
    assert result is not None
    assert result.curve == {"atMinus15": 39.6, "atPlus15": 36.6}
    assert result.integral_shift == pytest.approx(0.6)
    # bumpless: the recorded deviation is absorbed, the next day does not count it again
    assert tune.offset_estimate(NOW)[0] == pytest.approx(0.6)
    assert tune.log[-1]["from"] == {"atMinus15": 39, "atPlus15": 36}
    assert tune.log[-1]["to"] == {"atMinus15": 39.6, "atPlus15": 36.6}


def test_small_integral_or_too_few_hours_keep_the_curve() -> None:
    tune = CurveAutotune()
    fill(tune, 30, 0.4)
    assert tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0) is None
    tune = CurveAutotune()
    fill(tune, 23, 2.0)
    assert tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0) is None


def test_hours_with_few_samples_do_not_count() -> None:
    tune = CurveAutotune()
    for h in range(40):
        tune.record(NOW - (h + 1) * HOUR_MS, 2.0, 5.0)  # one sample per hour
    assert tune.offset_estimate(NOW) == (0.0, 0)


def test_offset_is_limited_to_one_degree_per_day() -> None:
    tune = CurveAutotune()
    fill(tune, 30, 5.0)
    result = tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0)
    assert result is not None
    assert result.curve == {"atMinus15": 40, "atPlus15": 37}
    assert result.integral_shift == pytest.approx(1.0)


def test_comfort_guard_never_lowers_the_curve() -> None:
    tune = CurveAutotune()
    fill(tune, 30, -1.6)
    assert tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0, allow_lower=False) is None
    lowered = tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0, allow_lower=True)
    assert lowered is not None
    assert lowered.curve == {"atMinus15": 38.2, "atPlus15": 35.2}


def test_slope_fit_rotates_around_the_mean_outdoor_temperature() -> None:
    tune = CurveAutotune()
    # 8 days, outdoor alternating 0 / 10 °C, integral = -0.1 * (T - 5): colder needs more
    fill(tune, 8 * 24, lambda h: -0.1 * ((0 if h % 2 else 10) - 5), lambda h: 0 if h % 2 else 10)
    b, mean_t = tune.slope_estimate(AMS) or (0, 0)
    assert b == pytest.approx(-0.1)
    assert mean_t == pytest.approx(5)
    result = tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0)
    assert result is not None
    # 0.5 * b * (-15 - 5) = +1.0 and 0.5 * b * (15 - 5) = -0.5
    assert result.curve == {"atMinus15": 40, "atPlus15": 35.5}
    assert result.integral_shift == pytest.approx(0.0)  # at the mean outdoor temperature


def test_slope_needs_seven_days_and_outdoor_spread() -> None:
    tune = CurveAutotune()
    fill(tune, 6 * 24, lambda h: -0.1 * ((0 if h % 2 else 10) - 5), lambda h: 0 if h % 2 else 10)
    assert tune.slope_estimate(AMS) is None
    tune = CurveAutotune()
    fill(tune, 8 * 24, 0.0, lambda h: 5 + (h % 2))  # spread 1 K
    assert tune.slope_estimate(AMS) is None


def test_curve_limits_and_order() -> None:
    tune = CurveAutotune()
    fill(tune, 30, 3.0)
    assert tune.evaluate(NOW, AMS, {"atMinus15": 65, "atPlus15": 50}, outdoor_now=5.0) is None
    tune = CurveAutotune()
    fill(tune, 30, 3.0)
    result = tune.evaluate(NOW, AMS, {"atMinus15": 64.5, "atPlus15": 49.8}, outdoor_now=0)
    assert result is not None
    assert result.curve == {"atMinus15": 65, "atPlus15": 50}
    tune = CurveAutotune()
    fill(tune, 30, -3.0)
    result = tune.evaluate(NOW, AMS, {"atMinus15": 20.5, "atPlus15": 20.5}, outdoor_now=0)
    assert result is not None
    assert result.curve["atMinus15"] == 20
    assert result.curve["atPlus15"] <= result.curve["atMinus15"]


def test_buffer_keeps_fourteen_days() -> None:
    tune = CurveAutotune()
    fill(tune, 20 * 24, 0.0)
    oldest = min(tune.bins)
    assert NOW - oldest <= 14 * 24 * HOUR_MS + HOUR_MS  # relative to the last record


def test_new_day_once_per_local_date_including_dst() -> None:
    tune = CurveAutotune()

    def ms(local: datetime) -> float:
        return local.timestamp() * 1000

    assert not tune.new_day(ms(datetime(2026, 3, 28, 12, 0, tzinfo=AMS)), AMS)  # first call
    assert not tune.new_day(ms(datetime(2026, 3, 28, 23, 55, tzinfo=AMS)), AMS)
    assert tune.new_day(ms(datetime(2026, 3, 29, 0, 5, tzinfo=AMS)), AMS)  # DST day (23 h)
    assert not tune.new_day(ms(datetime(2026, 3, 29, 23, 55, tzinfo=AMS)), AMS)
    assert tune.new_day(ms(datetime(2026, 3, 30, 0, 0, tzinfo=AMS)), AMS)
    assert tune.new_day(ms(datetime(2026, 10, 25, 2, 30, tzinfo=AMS, fold=1)), AMS)  # 25 h day
    assert not tune.new_day(ms(datetime(2026, 10, 25, 23, 59, tzinfo=AMS)), AMS)


def test_round_trip() -> None:
    tune = CurveAutotune()
    fill(tune, 30, 1.2)
    tune.evaluate(NOW, AMS, CURVE, outdoor_now=5.0)
    tune.last_day = "2026-01-20"
    copy = CurveAutotune.from_dict(tune.to_dict())
    assert copy.to_dict() == tune.to_dict()
    assert CurveAutotune.from_dict({"bins": [["x"]], "log": "bad"}).to_dict()["bins"] == []


# ------------------------------------------------------------------ adaptive cycle integration

SETTINGS: dict[str, Any] = {
    "adaptive_min_setpoint": 18,
    "price_optimizer_enabled": False,
    "cop_optimizer_enabled": False,
    "wind_correction_enabled": False,
    "adaptive_control_mode": "positional_radiator",
    "adaptive_curve_source": "app",
    "adaptive_curve_at_minus15": 39,
    "adaptive_curve_at_plus15": 36,
    "adaptive_curve_autotune": True,
}


def _inputs(**extra: Any) -> CycleInputs:
    values: dict[str, Any] = {
        "indoor_temp": 20.0,
        "current_setpoint": 37,
        "desired_indoor": 20.5,
        "outdoor_temp": 5.0,
        "autotune_eligible": True,
    }
    values.update(extra)
    return CycleInputs(**values)


def test_cycle_records_only_eligible_cycles() -> None:
    ctl = AdaptiveController(SETTINGS, now_ms=NOW, tz=AMS)
    ctl.run_cycle(_inputs(autotune_eligible=False), NOW)
    assert not ctl.autotune.bins
    ctl.run_cycle(_inputs(), NOW + 300_000)
    assert sum(b.count for b in ctl.autotune.bins.values()) == 1
    ctl.run_cycle(_inputs(hub_offset=1.0), NOW + 600_000)
    assert sum(b.count for b in ctl.autotune.bins.values()) == 1


def test_daily_tuning_writes_options_and_is_bumpless() -> None:
    ctl = AdaptiveController(SETTINGS, now_ms=NOW, tz=AMS)
    fill(ctl.autotune, 30, 1.2, end=NOW)
    ctl.autotune.last_day = "2026-01-19"
    ctl.positional_pi.restore_integral(1.2)
    result = ctl.run_cycle(_inputs(indoor_temp=20.5), NOW)  # first cycle of 2026-01-20
    assert result.settings_updates == {
        "adaptive_curve_at_minus15": 39.6,
        "adaptive_curve_at_plus15": 36.6,
    }
    assert ctl.settings["adaptive_curve_at_minus15"] == 39.6
    assert [e.type for e in result.events if e.type == "heating_curve_tuned"]
    # the integral took over the curve change: the raw recommendation stays the same
    raw_before = ctl.state.last_raw_recommendation
    assert ctl.positional_pi.get_integral() == pytest.approx(0.6)
    ctl.run_cycle(_inputs(indoor_temp=20.5, autotune_eligible=False), NOW + 300_000)
    assert ctl.state.last_raw_recommendation == pytest.approx(raw_before)
    assert ctl.autotune_status(NOW)["last_change"]["to"]["atMinus15"] == 39.6


def test_daily_tuning_off_or_comfort_guard() -> None:
    ctl = AdaptiveController({**SETTINGS, "adaptive_curve_autotune": False}, now_ms=NOW, tz=AMS)
    fill(ctl.autotune, 30, 1.2, end=NOW)
    ctl.autotune.last_day = "2026-01-19"
    assert ctl.run_cycle(_inputs(), NOW).settings_updates == {}

    ctl = AdaptiveController(SETTINGS, now_ms=NOW, tz=AMS)
    fill(ctl.autotune, 30, -1.2, end=NOW)
    ctl.autotune.last_day = "2026-01-19"
    result = ctl.run_cycle(_inputs(cold_minutes_last_day=90), NOW)
    assert result.settings_updates == {}


def test_manual_curve_change_clears_the_samples() -> None:
    ctl = AdaptiveController(SETTINGS, now_ms=NOW, tz=AMS)
    fill(ctl.autotune, 30, 1.2, end=NOW)
    ctl.apply_settings({**SETTINGS, "adaptive_curve_at_minus15": 41}, ["adaptive_curve_at_minus15"])
    assert not ctl.autotune.bins
    restored = AdaptiveController(SETTINGS, now_ms=NOW, tz=AMS)
    restored.restore(ctl.to_dict(), now_ms=NOW)
    assert restored.autotune.to_dict() == ctl.autotune.to_dict()
