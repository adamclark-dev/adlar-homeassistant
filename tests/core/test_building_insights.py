"""Ports of test/unit/building-insights-*.test.js (pure parts; timers/flow cards are HA glue now)."""

from __future__ import annotations

import re
from typing import Any

from custom_components.adlar_heatpump.core.building.blocking import (
    TRANSIENT_BLOCK_CYCLES,
    is_transient_blocking_key,
    should_show_blocked,
)
from custom_components.adlar_heatpump.core.building.insights import BuildingInsights, InsightContext
from custom_components.adlar_heatpump.core.building.model_history import ModelParameters
from custom_components.adlar_heatpump.core.building.preheat import (
    PreHeatConditions,
    estimate_pre_heat_duration,
)
from custom_components.adlar_heatpump.core.util.jscompat import js_round

NOW = 1_768_942_800_000
CONDITIONS = PreHeatConditions(UA=0.3, p_int=0.3, outdoor_temp=5, max_heating_power_kw=8)


def ctx(model: ModelParameters, diagnostics: dict[str, Any], **kwargs: Any) -> InsightContext:
    return InsightContext(diagnostics=diagnostics, model=model, pre_heat_model=model, **kwargs)


def diag(key: str | None, streak: int, reason: str | None = "blocked") -> dict[str, Any]:
    return {
        "confidence": 90,
        "sampleCount": 500,
        "blockingReason": reason,
        "blockingReasonKey": key,
        "blockingStreak": streak,
    }


# ------------------------------------------------------------------ no amounts (v3.4.2)
def test_insulation_verdict_without_amount() -> None:
    model = ModelParameters(C=21.6, UA=0.8, p_int=0.3)
    diagnostics = {"confidence": 90, "blockingReason": None, "sampleCount": 500}
    engine = BuildingInsights()
    for lang in ("nl", "en"):
        insight = engine.detect_insulation_insights(ctx(model, diagnostics, language=lang), NOW)
        assert insight is not None
        assert "€" not in insight.recommendation
    nl = engine.detect_insulation_insights(ctx(model, diagnostics, language="nl"), NOW)
    assert nl is not None and nl.recommendation == "🔴 Hoog verlies • Dak/muren/ramen"


def test_thermal_storage_verdict_with_dynamic_prices() -> None:
    model = ModelParameters(C=40, UA=0.1, p_int=0.3)
    diagnostics = {"confidence": 90, "blockingReason": None, "sampleCount": 500}
    insight = BuildingInsights().detect_thermal_storage_insights(
        ctx(model, diagnostics, language="nl", has_dynamic_pricing=True), NOW
    )
    assert insight is not None
    assert "Grote buffer • Weinig verlies" in insight.recommendation
    assert "€" not in insight.recommendation
    assert insight.priority == 90


def test_insight_event_has_zero_savings_token() -> None:
    model = ModelParameters(C=21.6, UA=0.8, p_int=0.3)
    diagnostics = {"confidence": 90, "blockingReason": None, "sampleCount": 500}
    events = BuildingInsights().evaluate(ctx(model, diagnostics, building_profile="average"), NOW)
    fired = [e for e in events if e["type"] == "building_insight_detected"]
    assert fired
    assert all(e["estimated_savings_eur_month"] == 0 for e in fired)


# ------------------------------------------------------------------ pre-heat (A1, G14)
def _preheat_ctx(conditions: PreHeatConditions | None) -> InsightContext:
    model = ModelParameters(C=15, UA=0.3, p_int=0.3)
    return ctx(
        model,
        {"confidence": 80},
        pre_heat_conditions=conditions,
        indoor_temp=19,
        target_indoor_temp=21,
    )


def test_pre_heat_recommendation_uses_indoor_target() -> None:
    event = BuildingInsights().check_pre_heat_threshold(_preheat_ctx(None), NOW)
    assert event is not None
    assert event["type"] == "pre_heat_recommendation"
    assert event["target_temp"] == 21


def test_pre_heat_recommendation_uses_measured_power() -> None:
    event = BuildingInsights().check_pre_heat_threshold(_preheat_ctx(CONDITIONS), NOW)
    expected = js_round(estimate_pre_heat_duration(50, 19, 21, CONDITIONS) * 10) / 10
    assert event is not None and event["duration_hours"] == expected
    assert expected < 24


def test_pre_heat_recommendation_without_history_keeps_classes() -> None:
    event = BuildingInsights().check_pre_heat_threshold(_preheat_ctx(None), NOW)
    assert event is not None and event["duration_hours"] == 24


def test_pre_heat_insight_names_time_at_current_weather() -> None:
    insight = BuildingInsights().detect_pre_heating_insights(_preheat_ctx(CONDITIONS), NOW)
    assert insight is not None
    assert re.fullmatch(
        r"Very slow \(~24 hours for 2°C\) · at 5°C outside now ~\d+ hours", insight.recommendation
    )
    without = BuildingInsights().detect_pre_heating_insights(_preheat_ctx(None), NOW)
    assert without is not None and without.recommendation == "Very slow (~24 hours for 2°C)"


# ------------------------------------------------------------------ transient blocking (v3.4.3)
def test_blocking_classification_and_threshold() -> None:
    assert TRANSIENT_BLOCK_CYCLES == 6
    for key in ("no_cop", "defrost", "dhw_active", "dhw_mode", "aux_heating"):
        assert is_transient_blocking_key(f"building_model.blocked_{key}")
    for key in ("no_indoor_temp", "no_outdoor_temp", "no_power", "disabled"):
        assert not is_transient_blocking_key(f"building_model.blocked_{key}")
    assert not is_transient_blocking_key(None)
    assert should_show_blocked(diag("building_model.blocked_no_cop", 5)) is False
    assert should_show_blocked(diag("building_model.blocked_no_cop", 6)) is True
    assert should_show_blocked(diag("building_model.blocked_no_indoor_temp", 1)) is True
    assert should_show_blocked(diag(None, 0, None)) is False
    assert should_show_blocked(diag(None, 0, "Collecting initial samples (500/10)")) is False


def _insights_ctx(diagnostics: dict[str, Any]) -> InsightContext:
    model = ModelParameters(C=21.6, UA=0.3, p_int=0.3)
    return ctx(model, diagnostics, language="nl", building_profile="average")


def test_insights_hide_short_transient_block_and_show_persistent() -> None:
    engine = BuildingInsights()
    short = engine.detect_insulation_insights(
        _insights_ctx(diag("building_model.blocked_no_cop", 1)), NOW
    )
    assert short is not None and not short.insight.startswith("🚫")
    long = engine.detect_insulation_insights(
        _insights_ctx(diag("building_model.blocked_defrost", 6)), NOW
    )
    assert long is not None and long.insight == "🚫 building_model.blocked_defrost"
    storage = engine.detect_thermal_storage_insights(
        _insights_ctx(diag("building_model.blocked_defrost", 6)), NOW
    )
    assert storage is not None and storage.insight == "🚫 building_model.blocked_defrost"


def test_insights_show_missing_source_immediately() -> None:
    insight = BuildingInsights().detect_insulation_insights(
        _insights_ctx(diag("building_model.blocked_no_indoor_temp", 1)), NOW
    )
    assert insight is not None and insight.insight == "🚫 building_model.blocked_no_indoor_temp"


def test_translate_callable_localises_blocked_reason() -> None:
    engine = BuildingInsights(
        translate=lambda key: {"building_model.blocked_defrost": "Ontdooien"}.get(key, key)
    )
    insight = engine.detect_insulation_insights(
        _insights_ctx(diag("building_model.blocked_defrost", 6)), NOW
    )
    assert insight is not None and insight.insight == "🚫 Ontdooien"


# ------------------------------------------------------------------ lifecycle and persistence
def test_fatigue_and_state_round_trip() -> None:
    engine = BuildingInsights()
    model = ModelParameters(C=15, UA=0.3, p_int=0.3)
    context = ctx(
        model,
        {"confidence": 80, "blockingReason": None, "sampleCount": 400},
        building_profile="average",
    )
    first = engine.evaluate(context, NOW)
    assert len(first) == 4
    assert all(engine.is_insight_active(c, NOW) for c in engine.get_category_texts())
    assert engine.evaluate(context, NOW + 3_600_000) == [], "12-hour advice fatigue"
    restored = BuildingInsights.from_dict(engine.to_dict())
    assert restored.to_dict() == engine.to_dict()
    assert engine.evaluate(context, NOW + 13 * 3_600_000)


def test_disabled_engine_does_nothing() -> None:
    engine = BuildingInsights(enabled=False)
    model = ModelParameters(C=15, UA=0.3, p_int=0.3)
    assert engine.evaluate(ctx(model, {"confidence": 80}), NOW) == []
    assert engine.apply_settings({"building_insights_enabled": True}) is True
