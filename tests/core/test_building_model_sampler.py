"""Ports of the building-model-service checks in building-insights-transient-blocking.test.js,
plus gate-order checks of ``collectAndLearn`` (core/building/sampler.py)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from custom_components.adlar_heatpump.core.building.sampler import (
    BuildingModelSampler,
    SampleInputs,
    SolarInputs,
    compute_sunrise_sunset,
    gate_sample,
    get_solar_radiation_with_priority,
    outdoor_temperature_with_fallback,
)

START = 1_793_577_600_000
SETTINGS = {
    "building_model_enabled": True,
    "building_model_forgetting_factor": 0.999,
    "building_profile": "average",
}
BASE = SampleInputs(
    enabled=True,
    indoor_temp=20.1,
    outdoor_temp=5.0,
    power_w=1200,
    cop=3.5,
    compressor_on=True,
    heating_mode="heating",
    defrost_active=False,
)


def _status(sampler: BuildingModelSampler, inputs: SampleInputs = BASE) -> dict[str, object]:
    return sampler.get_diagnostic_status(inputs.enabled, inputs.indoor_temp, inputs.outdoor_temp)


def test_blocking_streak_counts_and_resets() -> None:
    sampler = BuildingModelSampler(SETTINGS)
    no_cop = replace(BASE, cop=0)
    sampler.collect(no_cop, START, SETTINGS)
    status = _status(sampler)
    assert status["blockingReasonKey"] == "building_model.blocked_no_cop"
    assert status["blockingStreak"] == 1
    assert status["blockingTransient"] is True
    for i in range(5):
        sampler.collect(no_cop, START + (i + 1) * 300000, SETTINGS)
    assert _status(sampler)["blockingStreak"] == 6
    sampler.collect(BASE, START + 6 * 300000, SETTINGS)
    status = _status(sampler)
    assert status["blockingStreak"] == 0
    assert status["blockingReasonKey"] is None


def test_changing_transient_reasons_stay_one_streak() -> None:
    sampler = BuildingModelSampler(SETTINGS)
    sampler.collect(replace(BASE, cop=0), START, SETTINGS)
    sampler.collect(replace(BASE, cop=0, defrost_active=True), START + 300000, SETTINGS)
    status = _status(sampler)
    assert status["blockingReasonKey"] == "building_model.blocked_defrost"
    assert status["blockingStreak"] == 2
    assert status["blockingTransient"] is True


def test_missing_source_is_not_transient() -> None:
    sampler = BuildingModelSampler(SETTINGS)
    inputs = replace(BASE, indoor_temp=None)
    sampler.collect(inputs, START, SETTINGS)
    status = _status(sampler, inputs)
    assert status["blockingReasonKey"] == "building_model.blocked_no_indoor_temp"
    assert status["blockingTransient"] is False


def test_diagnostics_json_contains_streak() -> None:
    sampler = BuildingModelSampler(SETTINGS)
    sampler.collect(replace(BASE, cop=0), START, SETTINGS)
    json_ = sampler.get_diagnostics(_status(sampler), 70, START)
    assert json_["learning"]["blockingStreak"] == 1
    assert json_["learning"]["blockingTransient"] is True


def _learned(confidence: float) -> BuildingModelSampler:
    sampler = BuildingModelSampler(SETTINGS)
    sampler.learner._sample_count = 300
    sampler.learner._calculate_confidence = lambda: confidence  # type: ignore[method-assign]
    return sampler


def test_diagnostics_status_learning_and_converged() -> None:
    assert _learned(40).get_diagnostics(_status(_learned(40)), 70, START)["status"] == "learning"
    sampler = _learned(85)
    assert sampler.get_diagnostics(_status(sampler), 70, START)["status"] == "converged"


def test_single_transient_block_is_not_insufficient_data() -> None:
    sampler = _learned(85)
    no_cop = replace(BASE, cop=0)
    sampler.collect(no_cop, START, SETTINGS)
    assert sampler.get_diagnostics(_status(sampler), 70, START)["status"] == "converged"
    for i in range(5):
        sampler.collect(no_cop, START + (i + 1) * 300000, SETTINGS)
    assert sampler.get_diagnostics(_status(sampler), 70, START)["status"] == "insufficient_data"


def test_gate_order_and_compressor_off() -> None:
    assert (
        gate_sample(replace(BASE, enabled=False), START).blocking_reason_key
        == "building_model.blocked_disabled"
    )
    stale = replace(BASE, indoor_staleness="stale")
    assert (
        gate_sample(stale, START).blocking_reason_key
        == "building_model.blocked_indoor_temp_unchanged"
    )
    assert gate_sample(replace(BASE, outdoor_temp=None), START).blocking_reason_key == (
        "building_model.blocked_no_outdoor_temp"
    )
    dhw = gate_sample(replace(BASE, heating_mode="hot_water"), START)
    assert dhw.blocking_reason == "Not in heating mode (current: hot_water)"
    assert (
        gate_sample(replace(BASE, power_w=None), START).blocking_reason_key
        == "building_model.blocked_no_power"
    )
    aux = gate_sample(replace(BASE, compressor_on=False, power_w=850.6), START)
    assert aux.blocking_reason == "Compressor off with 851W power (auxiliary heating)"
    off = gate_sample(replace(BASE, compressor_on=False, power_w=40, cop=None), START)
    assert off.accepted and off.thermal_power_kw == 0 and off.heat_pump_power_kw == 0
    ok = gate_sample(BASE, START)
    assert ok.accepted and ok.thermal_power_kw == 1.2 * 3.5


def test_outdoor_fallback() -> None:
    assert outdoor_temperature_with_fallback(3.0, 7.0) == 3.0
    assert outdoor_temperature_with_fallback(None, 7.0) == 7.0
    assert outdoor_temperature_with_fallback(None, None) is None


def test_solar_cascade() -> None:
    now = datetime(2026, 6, 21, 12, 0, tzinfo=UTC)
    now_ms = int(now.timestamp() * 1000)
    panels = SolarInputs(solar_power_w=2000, solar_power_ts=now_ms - 1000, solar_panel_wp=4000)
    radiation, source = get_solar_radiation_with_priority(panels, now)
    assert source == "solar_panels" and abs(radiation - 2000 / 4 / 0.85) < 1e-9
    stale = SolarInputs(
        solar_power_w=2000,
        solar_power_ts=now_ms - 2 * 3600 * 1000,
        solar_panel_wp=4000,
        radiation_w_m2=300,
        radiation_ts=now_ms,
    )
    assert get_solar_radiation_with_priority(stale, now) == (300, "knmi_radiation")
    assert get_solar_radiation_with_priority(SolarInputs(open_meteo_radiation=120), now) == (
        120,
        "open_meteo",
    )
    estimate, source = get_solar_radiation_with_priority(SolarInputs(), now)
    assert source == "estimation" and estimate > 0
    night = datetime(2026, 12, 21, 23, 0, tzinfo=UTC)
    assert get_solar_radiation_with_priority(SolarInputs(), night) == (0, "estimation")


def test_polar_edges() -> None:
    assert compute_sunrise_sunset(89.9, 355) == (12, 12)
    assert compute_sunrise_sunset(89.9, 172) == (0, 24)


def test_milestone_event_from_collect() -> None:
    sampler = BuildingModelSampler(SETTINGS)
    sampler.milestone.last_confidence = 60
    sampler.learner._calculate_confidence = lambda: 72  # type: ignore[method-assign]
    result = sampler.collect(replace(BASE, cop=0), START, SETTINGS)
    assert [e["type"] for e in result.events] == ["learning_milestone_reached"]
    assert sampler.milestone.fired
