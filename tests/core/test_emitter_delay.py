"""Port of test/unit/emitter-delay.test.js (ADR-066)."""

from __future__ import annotations

from collections.abc import Callable
import json
import math
from typing import Any

from custom_components.adlar_heatpump.core.building import model_learner as ml
from custom_components.adlar_heatpump.core.building.emitter_delay import (
    EmitterDelayEstimator,
    EmitterDelaySample,
    emitter_delay_start_minutes,
    resolve_emitter_type,
)

T0 = 1_793_577_600_000  # Date.UTC(2026, 10, 2)
FIVE_MIN = 5 * 60000
M32 = 0xFFFFFFFF


def learner(delay: float) -> ml.BuildingModelLearner:
    return ml.BuildingModelLearner(
        ml.BuildingModelConfig(
            forgetting_factor=0.999,
            initial_covariance=100,
            min_samples_for_confidence=288,
            building_profile="average",
            enable_dynamic_p_int=False,
            time_zone="UTC",
            emitter_delay_minutes=delay,
        )
    )


def sample(k: int, p: float) -> ml.Measurement:
    return ml.Measurement(
        timestamp=T0 + k * FIVE_MIN, t_indoor=21, t_outdoor=5, p_heating=p, solar_radiation=0
    )


def test_without_delay_learner_keeps_measured_power() -> None:
    lrn = learner(0)
    lrn.add_measurement(sample(0, 0))
    lrn.add_measurement(sample(1, 4))
    assert lrn.get_state()["lastMeasurement"]["pHeating"] == 4


def test_step_reaches_63_percent_after_one_delay() -> None:
    lrn = learner(60)
    lrn.add_measurement(sample(0, 0))
    for k in range(1, 13):
        lrn.add_measurement(sample(k, 4))
    p = lrn.get_state()["lastMeasurement"]["pHeating"]
    assert abs(p - 4 * (1 - math.exp(-1))) < 1e-9


def test_filter_restarts_after_gap() -> None:
    lrn = learner(120)
    lrn.add_measurement(sample(0, 0))
    lrn.add_measurement(sample(1, 0))
    lrn.add_measurement(sample(20, 3))
    assert lrn.get_state()["lastMeasurement"]["pHeating"] == 3


def test_filter_continues_after_restore() -> None:
    lrn = learner(60)
    lrn.add_measurement(sample(0, 0))
    lrn.add_measurement(sample(1, 4))
    restored = learner(60)
    restored.restore_state(json.loads(json.dumps(lrn.get_state())))
    restored.add_measurement(sample(2, 4))
    lrn.add_measurement(sample(2, 4))
    assert (
        restored.get_state()["lastMeasurement"]["pHeating"]
        == lrn.get_state()["lastMeasurement"]["pHeating"]
    )


def test_set_emitter_delay_clamps_and_keeps_theta() -> None:
    lrn = learner(0)
    theta = list(lrn.get_state()["theta"])
    lrn.set_emitter_delay(500)
    assert lrn.get_emitter_delay() == 360
    lrn.set_emitter_delay(-5)
    assert lrn.get_emitter_delay() == 0
    assert lrn.get_state()["theta"] == theta


def test_resolve_emitter_type() -> None:
    assert resolve_emitter_type("floor", "positional_radiator", "1") == "floor"
    assert resolve_emitter_type("auto", "positional_floor", "1") == "floor"
    assert resolve_emitter_type("auto", "classic", "7") == "floor"
    assert resolve_emitter_type("auto", "classic", "5") == "radiator"
    assert resolve_emitter_type("auto", "classic", "floor_heatign_and_hot_water") == "floor"
    assert resolve_emitter_type("auto", "classic", "floor_heating_and_hot_water") == "floor"
    assert resolve_emitter_type("auto", "classic", "heating") == "radiator"
    assert resolve_emitter_type("auto", "classic", None) == "unknown"
    assert resolve_emitter_type(None, None, "2") == "unknown"


def test_start_minutes() -> None:
    assert emitter_delay_start_minutes("radiator", 0) == 30
    assert emitter_delay_start_minutes("radiator", 120) == 150
    assert emitter_delay_start_minutes("floor", 0) == 180
    assert emitter_delay_start_minutes("unknown", None) == 60
    assert emitter_delay_start_minutes("floor", 500) == 360
    assert emitter_delay_start_minutes("radiator", -10) == 30


def _imul(a: int, b: int) -> int:
    return (a * b) & M32


def mulberry32(seed: int) -> Callable[[], float]:
    state = seed & M32

    def rnd() -> float:
        nonlocal state
        state = (state + 0x6D2B79F5) & M32
        t = state
        t = _imul(t ^ (t >> 15), t | 1)
        t ^= (t + _imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    return rnd


def house(days: int, lag_min: float, seed: int = 7) -> list[EmitterDelaySample]:
    """1R1C house (C 20, UA 0.14) with a modulating heat pump and a first-order emitter."""
    rnd = mulberry32(seed)
    samples: list[EmitterDelaySample] = []
    t_in, integ, emitter, drift, cloud = 21.6, 0.8, 0.8, 0.0, 0.5
    for m in range(days * 1440 + 1):
        h = (m / 60) % 24
        if m % 60 == 0:
            drift = 0.97 * drift + (rnd() - 0.5) * 0.5
        if m % 1440 == 0:
            cloud = 0.1 + 0.9 * rnd()
        t_out = 10 + drift * 2 + 3 * math.sin((2 * math.pi * (h - 9)) / 24)
        solar = 450 * cloud * math.sin((math.pi * (h - 8)) / 9) if 8 < h < 17 else 0
        err = 21.6 - t_in
        integ = max(0, min(6, integ + (err * 1.5) / 120))
        p = max(0, min(6, 3 * err + integ))
        emitter += (p - emitter) / max(1, lag_min)
        if m % 5 == 0:
            samples.append(
                EmitterDelaySample(
                    timestamp=T0 + m * 60000,
                    t_indoor=math.floor(t_in * 10 + 0.5) / 10,
                    t_outdoor=t_out,
                    p_heating=p,
                    solar_radiation=solar,
                )
            )
        t_in += ((emitter + 0.14 * (t_out - t_in) + solar / 1000 + 0.35) / 20) / 60
    return samples


def _feed(est: EmitterDelayEstimator, samples: list[EmitterDelaySample]) -> None:
    for s in samples:
        est.add_sample(s)


def test_learns_long_delay() -> None:
    est = EmitterDelayEstimator(60)
    _feed(est, house(7, 150))
    d = est.get_diagnostics()
    assert d["source"] == "learned"
    assert 120 <= d["delayMinutes"] <= 180


def test_learns_short_delay() -> None:
    est = EmitterDelayEstimator(180)
    _feed(est, house(7, 30))
    d = est.get_diagnostics()
    assert d["source"] == "learned"
    assert d["delayMinutes"] <= 90


def test_start_value_stays_below_72_hours() -> None:
    est = EmitterDelayEstimator(150)
    _feed(est, house(2, 30))
    assert est.get_source() == "start"
    assert est.get_delay_minutes() == 150


def test_nothing_learned_without_heating() -> None:
    est = EmitterDelayEstimator(60)
    for s in house(5, 150):
        s.p_heating = 0.1
        est.add_sample(s)
    assert est.get_source() == "start"
    assert est.get_diagnostics()["lastEvaluation"]["reason"] == "low_power"


def test_interrupted_hour_not_stored() -> None:
    est = EmitterDelayEstimator(60)
    samples = house(1, 30)
    _feed(est, samples[:13])
    assert est.get_diagnostics()["usableHours"] == 1
    est.interrupt()
    _feed(est, samples[13:25])
    assert est.get_diagnostics()["usableHours"] == 1


def test_new_start_value_drops_learned_delay() -> None:
    est = EmitterDelayEstimator(60)
    _feed(est, house(7, 150))
    hours = est.get_diagnostics()["usableHours"]
    assert est.get_source() == "learned"
    est.set_start_minutes(240)
    assert est.get_source() == "start"
    assert est.get_delay_minutes() == 240
    assert est.get_diagnostics()["usableHours"] == hours


def test_state_round_trip_and_corrupt_state() -> None:
    est = EmitterDelayEstimator(60)
    _feed(est, house(4, 150))
    copy = EmitterDelayEstimator(60)
    assert copy.restore_state(json.loads(json.dumps(est.get_state()))) is True
    assert copy.get_delay_minutes() == est.get_delay_minutes()
    assert copy.get_diagnostics()["usableHours"] == est.get_diagnostics()["usableHours"]
    fresh = EmitterDelayEstimator(60)
    assert (
        fresh.restore_state(
            {"version": 1, "rows": [{"hour": 1, "p": [1], "d": 0, "s": 0, "dT": 0}]}
        )
        is False
    )
    assert fresh.restore_state(None) is False
    assert fresh.get_diagnostics()["usableHours"] == 0


PROFILE_THETA0 = 1 / 15
IDENTITY = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
PINNED = [1 / 39.9, 0.2 / 39.9, 4.8 / 39.9, 1.4 / 39.9]
HEALTHY = [1 / 18, 0.14 / 18, 1 / 18, 0.35 / 18]


def restored(theta: list[float], **extra: Any) -> ml.BuildingModelLearner:
    lrn = learner(0)
    result = lrn.restore_state(
        {"theta": theta, "P": IDENTITY, "sampleCount": 1000, "lastMeasurement": None, **extra}
    )
    assert result.restored
    return lrn


def test_legacy_pinned_model_restarts() -> None:
    lrn = restored(PINNED)
    assert lrn.apply_emitter_delay(30, "average") == "legacy_suspect"
    assert abs(lrn.get_state()["theta"][0] - PROFILE_THETA0) < 1e-12
    assert lrn.get_state()["sampleCount"] == 500
    assert lrn.get_state()["emitterDelayMinutes"] == 30


def test_legacy_healthy_model_keeps_theta() -> None:
    lrn = restored(HEALTHY)
    assert lrn.apply_emitter_delay(30, "average") is None
    assert lrn.get_state()["theta"] == HEALTHY


def test_jump_restarts_small_step_does_not() -> None:
    lrn = restored(HEALTHY, emitterDelayMinutes=120)
    assert lrn.apply_emitter_delay(150, "average") is None
    assert lrn.get_state()["theta"] == HEALTHY
    assert lrn.apply_emitter_delay(240, "average") == "jump"
    assert abs(lrn.get_state()["theta"][0] - PROFILE_THETA0) < 1e-12


def test_old_model_with_buffer_gets_jump() -> None:
    assert restored(HEALTHY).apply_emitter_delay(150, "average") == "jump"


def test_pinned_check_only_once() -> None:
    lrn = restored(PINNED, emitterDelayMinutes=150)
    assert lrn.apply_emitter_delay(150, "average") is None
    assert lrn.get_state()["theta"] == PINNED
