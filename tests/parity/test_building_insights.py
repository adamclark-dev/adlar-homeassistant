"""Parity: lib/tuya/services/building-insights-service.ts -> core/building/insights.py.

The Homey flow triggers are returned as events ``{"type": <card id>, **tokens}``; fixture events
``{"id", "tokens"}`` are converted to that shape before comparing.
"""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.building.insights import (
    CATEGORY_CAPABILITY_MAP,
    BuildingInsights,
    InsightContext,
    find_closest_profile,
)
from custom_components.adlar_heatpump.core.building.model_history import ModelParameters
from custom_components.adlar_heatpump.core.building.preheat import PreHeatConditions

from ._bhelpers import assert_matches, cases

CASES = cases("building_insights")
DETECT = [c for c in CASES if c["name"].startswith("detect_")]
THRESHOLD = [c for c in CASES if c["name"].startswith("preheat_threshold_")]
SEQUENCE = next(c for c in CASES if c["name"] == "evaluate_sequence")

DEVIATIONS = {
    "evaluate_sequence.store.lastEvaluation": (
        "The TS persisted the state before setting lastEvaluation, so the store held the previous "
        "evaluation time; the port's to_dict() reports the latest evaluation."
    ),
}


def _model(raw: dict[str, Any]) -> ModelParameters:
    return ModelParameters(C=raw["C"], UA=raw["UA"], p_int=raw.get("pInt", 0.3))


def _conditions(raw: dict[str, Any] | None) -> PreHeatConditions | None:
    return PreHeatConditions.from_dict(raw) if raw is not None else None


def _events(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": e["id"], **e["tokens"]} for e in raw]


@pytest.mark.parametrize("case", DETECT, ids=lambda c: c["name"])
def test_detect(case: dict[str, Any]) -> None:
    inp = case["input"]
    engine = BuildingInsights(enabled=True, min_confidence=inp["min_confidence"])
    model = _model(inp["model"])
    ctx = InsightContext(
        diagnostics=inp["diagnostics"],
        model=model,
        pre_heat_model=model,
        pre_heat_conditions=_conditions(inp["pre_heat_conditions"]),
        building_profile=inp["building_profile"],
        language=inp["language"],
        has_dynamic_pricing=inp["has_dynamic_pricing"],
        target_indoor_temp=inp["target_indoor"],
    )
    now = inp["now"]
    result = {
        "insulation": engine.detect_insulation_insights(ctx, now),
        "pre_heating": engine.detect_pre_heating_insights(ctx, now),
        "thermal_storage": engine.detect_thermal_storage_insights(ctx, now),
        "profile_mismatch": engine.detect_profile_mismatch(ctx, now),
        "closest_profile": find_closest_profile(model),
    }
    assert_matches(result, case["output"])


@pytest.mark.parametrize("case", THRESHOLD, ids=lambda c: c["name"])
def test_pre_heat_threshold(case: dict[str, Any]) -> None:
    inp = case["input"]
    engine = BuildingInsights()
    model = _model(inp["model"])
    ctx = InsightContext(
        diagnostics=inp["diagnostics"],
        model=model,
        pre_heat_model=model,
        pre_heat_conditions=_conditions(inp["pre_heat_conditions"]),
        indoor_temp=inp["indoor"],
        target_indoor_temp=inp["target"],
    )
    event = engine.check_pre_heat_threshold(ctx, inp["now"])
    assert_matches([event] if event else [], _events(case["output"]["events"]))


def test_evaluate_sequence() -> None:
    inp = SEQUENCE["input"]
    engine = BuildingInsights()
    for i, (step, expected) in enumerate(
        zip(inp["script"], SEQUENCE["output"]["steps"], strict=True)
    ):
        model = ModelParameters(C=inp["model_C"], UA=step["ua"], p_int=0.3)
        diagnostics = {
            "confidence": step["conf"],
            "blockingReason": None,
            "blockingReasonKey": None,
            "blockingStreak": 0,
            "sampleCount": 400,
        }
        ctx = InsightContext(
            diagnostics=diagnostics,
            model=model,
            pre_heat_model=model,
            pre_heat_conditions=_conditions(inp["pre_heat_conditions"]),
            building_profile=inp["building_profile"],
            language=inp["language"],
            has_dynamic_pricing=inp["has_dynamic_pricing"],
            indoor_temp=inp["indoor"],
            target_indoor_temp=inp["target_indoor"],
        )
        result = engine.force_insight_analysis(ctx, step["t"])
        assert_matches(result.to_dict(), expected["result"], f"step[{i}].result")
        assert_matches(result.events, _events(expected["events"]), f"step[{i}].events")
        texts = engine.get_category_texts()
        capabilities = {CATEGORY_CAPABILITY_MAP[cat]: text for cat, text in texts.items()}
        assert_matches(capabilities, expected["capabilities"], f"step[{i}].capabilities")
        active = {cat: engine.is_insight_active(cat, step["t"]) for cat in CATEGORY_CAPABILITY_MAP}
        assert_matches(active, expected["isInsightActive"], f"step[{i}].isInsightActive")

    store = engine.to_dict()
    expected_store = dict(SEQUENCE["output"]["store"])
    # DEVIATIONS["evaluate_sequence.store.lastEvaluation"]
    assert store["lastEvaluation"] == inp["script"][-1]["t"]
    expected_store.pop("lastEvaluation")
    store.pop("lastEvaluation")
    assert_matches(store, expected_store, "store")

    restored = BuildingInsights.from_dict(engine.to_dict())
    assert_matches(restored.to_dict(), engine.to_dict())
