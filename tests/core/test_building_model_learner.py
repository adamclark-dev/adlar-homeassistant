"""Ports of test/unit/building-model-learner.test.js and building-model-fase3.test.js."""

from __future__ import annotations

import math

import pytest

from custom_components.adlar_heatpump.core.building import model_learner as ml
from custom_components.adlar_heatpump.core.building.sampler import MilestoneTracker
from custom_components.adlar_heatpump.core.util.time_format import get_solar_hour, get_zoned_hour

from ._util import iso_dt

FIVE_MIN_MS = 5 * 60 * 1000
T0 = 1_700_000_000_000


def create_learner(**overrides: object) -> ml.BuildingModelLearner:
    config = ml.BuildingModelConfig(
        forgetting_factor=0.999,
        initial_covariance=100,
        min_samples_for_confidence=288,
        building_profile="average",
        enable_dynamic_p_int=False,
    )
    for key, value in overrides.items():
        setattr(config, key, value)
    return ml.BuildingModelLearner(config)


def measurement(ts: float, t_in: float, t_out: float, p: float, solar: float = 0) -> ml.Measurement:
    return ml.Measurement(
        timestamp=ts, t_indoor=t_in, t_outdoor=t_out, p_heating=p, solar_radiation=solar
    )


def simulate(
    learner: ml.BuildingModelLearner, c: float, ua: float, p_int: float, samples: int
) -> float:
    t_in = 20.0
    for i in range(samples):
        p = max(0.0, 2.0 + 1.5 * math.sin(i / 20) + 0.8 * math.sin(i / 7))
        t_out = 5 + 5 * math.sin(i / 60)
        learner.add_measurement(measurement(T0 + i * FIVE_MIN_MS, t_in, t_out, p))
        t_in += ((p - ua * (t_in - t_out) + p_int) / c) * (5 / 60)
    return t_in


def test_converges_towards_true_parameters() -> None:
    learner = create_learner(building_profile="light")
    simulate(learner, 15, 0.3, 0.3, 8000)
    model = learner.get_model()
    assert abs(model.C - 15) / 15 < 0.05
    assert abs(model.UA - 0.3) / 0.3 < 0.05
    assert 1.25 <= model.tau <= 800
    assert learner.get_excitation_diagnostics()["totalReverts"] >= 0


def test_gap_refreshes_baseline_without_learning() -> None:
    learner = create_learner()
    learner.add_measurement(measurement(T0, 20, 5, 2))
    learner.add_measurement(measurement(T0 + FIVE_MIN_MS, 20.05, 5, 2))
    before = learner.get_state()["sampleCount"]
    t_gap = T0 + FIVE_MIN_MS + 3 * 3600 * 1000
    learner.add_measurement(measurement(t_gap, 21, 5, 2))
    assert learner.get_state()["sampleCount"] == before
    learner.add_measurement(measurement(t_gap + FIVE_MIN_MS, 21.02, 5, 2))
    assert learner.get_state()["sampleCount"] == before + 1


def test_outdoor_bound_is_minus_25() -> None:
    learner = create_learner()
    learner.add_measurement(measurement(T0, 20, -20, 2))
    learner.add_measurement(measurement(T0 + FIVE_MIN_MS, 19.98, -20, 2))
    assert learner.get_state()["sampleCount"] == 2
    learner.add_measurement(measurement(T0 + 2 * FIVE_MIN_MS, 19.96, -30, 2))
    assert learner.get_state()["sampleCount"] == 2


def test_covariance_trace_within_bounds() -> None:
    learner = create_learner()
    simulate(learner, 15, 0.3, 0.3, 50)
    p = learner.get_state()["P"]
    trace = sum(p[i][i] for i in range(4))
    assert 0 < trace <= ml.RLS_COVARIANCE["TRACE_MAX"]


def test_confidence_grows_with_data() -> None:
    learner = create_learner()
    assert learner.get_model().confidence == 0
    simulate(learner, 15, 0.3, 0.3, 300)
    assert 20 < learner.get_model().confidence <= 100


def test_restore_rejects_theta_outside_bounds() -> None:
    learner = create_learner()
    valid = learner.get_state()
    corrupt = {
        **valid,
        "theta": [1 / 50, 0.3 / 50, 0.5 / 50, 0.3 / 50],
        "sampleCount": 500,
        "lastMeasurement": None,
    }
    result = learner.restore_state(corrupt)
    assert not result.restored
    assert learner.get_state()["sampleCount"] == 0


def test_restore_accepts_valid_state() -> None:
    source = create_learner()
    simulate(source, 15, 0.3, 0.3, 100)
    saved = source.get_state()
    target = create_learner()
    assert target.restore_state(saved).restored
    assert target.get_state()["sampleCount"] == saved["sampleCount"]
    assert target.get_state()["theta"] == saved["theta"]
    assert isinstance(target.get_excitation_diagnostics()["totalReverts"], int)


def test_soft_reset_halves_samples_and_uses_profile() -> None:
    learner = create_learner()
    simulate(learner, 15, 0.3, 0.3, 200)
    before = learner.get_state()["sampleCount"]
    learner.soft_reset("passive")
    assert learner.get_state()["sampleCount"] == before // 2
    assert abs(learner.get_model().C - ml.BUILDING_PROFILES["passive"].C) < 0.01


def test_predict_temperature_approaches_equilibrium() -> None:
    learner = create_learner()
    model = learner.get_model()
    expected = 5 + (2.0 + model.p_int) / model.UA
    assert abs(learner.predict_temperature(20, 5, 0, 2.0, 1000) - expected) < 0.1


def test_dynamic_p_int_windows() -> None:
    assert ml.get_dynamic_p_int(3, 0.3) == 0.3 * 0.4
    assert ml.get_dynamic_p_int(12, 0.3) == 0.3
    assert ml.get_dynamic_p_int(19, 0.3) == 0.3 * 1.8
    assert ml.get_dynamic_p_int(17, 0.3) == 0.3
    assert ml.get_dynamic_p_int(23, 0.3) == 0.3 * 0.4


def test_excitation_counters_start_at_zero() -> None:
    learner = create_learner()
    assert learner.get_excitation_diagnostics() == {
        "consecutiveReverts": 0,
        "totalReverts": 0,
        "rateLimitActivations": 0,
        "boundedSteps": 0,
    }
    state = learner.get_state()
    assert state["consecutiveReverts"] == state["totalReverts"] == state["boundedSteps"] == 0


# ----------------------------------------------------------------- ADR-062 fase 3
def _diag(v: float) -> list[list[float]]:
    return [[v if i == j else 0.0 for j in range(4)] for i in range(4)]


def _classic_p(p: list[list[float]], x: list[float], lam: float) -> list[list[float]]:
    px = [sum(v * x[j] for j, v in enumerate(row)) for row in p]
    den = lam + sum(v * px[i] for i, v in enumerate(x))
    k = [v / den for v in px]
    xtp = [sum(x[i] * p[i][j] for i in range(4)) for j in range(4)]
    out = [[(p[i][j] - k[i] * xtp[j]) / lam for j in range(4)] for i in range(4)]
    return ml.project_covariance(out)


def _rls_step(p: list[list[float]], dy: float) -> tuple[ml.BuildingModelLearner, list[list[float]]]:
    learner = create_learner()
    learner._p = [list(row) for row in p]
    x = [2.0, -15.0, 0.0, 1.0]
    y = sum(t * x[i] for i, t in enumerate(learner._theta)) + dy
    learner._update_rls(x, y)
    return learner, _classic_p(p, x, learner._lambda)


def test_joseph_form_equals_former_update_without_shortened_step() -> None:
    learner, expected = _rls_step(_diag(1e-3), 0.001)
    assert learner._rate_limit_activations == 0
    for i in range(4):
        for j in range(4):
            assert abs(learner._p[i][j] - expected[i][j]) < 1e-12


def test_rate_limited_component_keeps_more_uncertainty() -> None:
    learner, expected = _rls_step(_diag(1e-3), 0.5)
    assert learner._rate_limit_activations == 1
    assert learner._p[1][1] > expected[1][1] + 1e-6


def test_set_forgetting_factor_clamps() -> None:
    learner = create_learner()
    learner.set_forgetting_factor(0.9992)
    assert learner._lambda == 0.9992
    learner.set_forgetting_factor(0.9)
    assert learner._lambda == 0.9985


def test_dynamic_p_int_switch_soft_resets_unless_caller_resets() -> None:
    learner = create_learner()
    learner._sample_count = 100
    assert learner.set_dynamic_p_int(False, "average") is False
    assert learner.sample_count == 100
    assert learner.set_dynamic_p_int(True, "average") is True
    assert learner.sample_count == 50
    assert learner.set_dynamic_p_int(False, "average", False) is True
    assert learner.sample_count == 50
    assert learner.get_state()["enableDynamicPInt"] is False


def test_p_int_windows_use_configured_timezone() -> None:
    at = 1_792_863_000_000  # 2026-10-24T17:30:00Z: 19:30 in Amsterdam (evening), 17:30 UTC (day)
    ams = create_learner(enable_dynamic_p_int=True, time_zone="Europe/Amsterdam")
    utc = create_learner(enable_dynamic_p_int=True, time_zone="UTC")
    assert ams.p_int_multiplier_at(at) == pytest.approx(1.8, abs=1e-9)
    assert utc.p_int_multiplier_at(at) == pytest.approx(1.0, abs=1e-9)


def test_zoned_hour_and_solar_time() -> None:
    assert get_zoned_hour(iso_dt("2026-10-24T18:30:00Z"), "Europe/Amsterdam") == 20.5
    assert get_zoned_hour(iso_dt("2026-12-24T18:30:00Z"), "Europe/Amsterdam") == 19.5
    assert abs(get_solar_hour(iso_dt("2026-10-24T11:40:00Z"), 5) - 12) < 1e-9
    assert abs(get_solar_hour(iso_dt("2026-10-24T23:30:00Z"), 15) - 0.5) < 1e-9


def test_milestone_fires_once() -> None:
    tracker = MilestoneTracker(last_confidence=60)
    assert tracker.update(72) is True
    assert tracker.update(73) is False
    tracker.last_confidence = 60
    assert tracker.update(73) is False, "the flag holds"


def test_milestone_restored_above_70_does_not_fire_and_clear_resets() -> None:
    tracker = MilestoneTracker(last_confidence=95, fired=True)
    assert tracker.update(95) is False
    tracker.clear(30)
    assert tracker.fired is False
    assert tracker.update(75) is True
