"""Parity: lib/shared/adaptive/building-model-learner.ts -> core/building/model_learner.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.building import model_learner as ml

from ._bhelpers import assert_matches, load_fixture

FIXTURE = load_fixture("building_model_learner")
SEQUENCES = [c for c in FIXTURE["cases"] if "construct" in c["input"]]
FUNCTIONS = [c for c in FIXTURE["cases"] if "fn" in c["input"]]


def _config(raw: dict[str, Any]) -> ml.BuildingModelConfig:
    return ml.BuildingModelConfig(
        forgetting_factor=raw.get("forgettingFactor"),
        initial_covariance=raw["initialCovariance"],
        min_samples_for_confidence=raw["minSamplesForConfidence"],
        building_profile=raw.get("buildingProfile"),
        enable_dynamic_p_int=raw.get("enableDynamicPInt") or False,
        time_zone=raw.get("timeZone"),
        emitter_delay_minutes=raw.get("emitterDelayMinutes") or 0,
    )


def _call(learner: ml.BuildingModelLearner, call: str, args: list[Any]) -> Any:
    if call == "addMeasurement":
        return learner.add_measurement(ml.Measurement.from_dict(args[0]))
    if call == "restoreState":
        return learner.restore_state(args[0])
    method = {
        "getModel": learner.get_model,
        "getState": learner.get_state,
        "getExcitationDiagnostics": learner.get_excitation_diagnostics,
        "getPredictionRmse24h": learner.get_prediction_rmse_24h,
        "predictTemperature": learner.predict_temperature,
        "interruptWindow": learner.interrupt_window,
        "setForgettingFactor": learner.set_forgetting_factor,
        "setDynamicPInt": learner.set_dynamic_p_int,
        "applyEmitterDelay": learner.apply_emitter_delay,
        "getEmitterDelay": learner.get_emitter_delay,
        "setEmitterDelay": learner.set_emitter_delay,
        "pIntMultiplierAt": learner.p_int_multiplier_at,
        "softReset": learner.soft_reset,
    }[call]
    return method(*args)


@pytest.mark.parametrize("case", SEQUENCES, ids=lambda c: c["name"])
def test_learner_sequence(case: dict[str, Any]) -> None:
    learner = ml.BuildingModelLearner(_config(case["input"]["construct"]))
    for i, (step, expected) in enumerate(
        zip(case["input"]["steps"], case["output"]["steps"], strict=True)
    ):
        result = _call(learner, step["call"], step.get("args", []))
        assert_matches({"call": step["call"], "result": result}, expected, f"step[{i}]")


@pytest.mark.parametrize("case", FUNCTIONS, ids=lambda c: c["name"])
def test_learner_functions(case: dict[str, Any]) -> None:
    fn, args = case["input"]["fn"], case["input"]["args"]
    if fn == "getPIntMultiplier":
        result: Any = ml.get_p_int_multiplier(*args)
    elif fn == "getDynamicPInt":
        result = ml.get_dynamic_p_int(*args)
    elif fn == "BuildingModelLearner.forgettingFactorMigration":
        result = ml.forgetting_factor_migration(*args)
    else:
        raise AssertionError(fn)
    assert_matches(result, case["output"])


def test_exports() -> None:
    exports = FIXTURE["exports"]
    assert_matches(
        {k: v.to_dict() for k, v in ml.BUILDING_PROFILES.items()}, exports["BUILDING_PROFILES"]
    )
    statics = exports["statics"]
    assert_matches(ml.WINDOW, statics["WINDOW"])
    assert_matches(ml.LAMBDA, statics["LAMBDA"])
    assert_matches(ml.EMITTER_FILTER, statics["EMITTER_FILTER"])
    assert_matches(ml.EMITTER_RESTART, statics["EMITTER_RESTART"])
    assert_matches(ml.BOUNDED_STEP, statics["BOUNDED_STEP"])
    assert_matches(ml.PREDICTION_ERROR, statics["PREDICTION_ERROR"])
    assert_matches(ml.RLS_COVARIANCE, statics["RLS_COVARIANCE"])
    assert_matches(ml.MEASUREMENT_BOUNDS, statics["MEASUREMENT_BOUNDS"])
