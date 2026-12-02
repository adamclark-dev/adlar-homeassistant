"""Unit tests for core/adaptive/weighted_decision.py (from test/unit/weighted-decision-maker.test.js)."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.weighted_decision import WeightedDecisionMaker

PRIORITIES = {"comfort": 0.6, "efficiency": 0.25, "cost": 0.15}
FULL = {"copConfidence": 1.0, "buildingModelConfidence": 1.0, "priceDataAvailable": True}
NONE = {"copConfidence": 0.0, "buildingModelConfidence": 0.0, "priceDataAvailable": False}


def heating(adjustment: float) -> dict[str, Any]:
    return {
        "temperatureAdjustment": adjustment,
        "reason": "test PI",
        "priority": "medium",
        "controller": "heating",
    }


def cop(action: str, magnitude: float) -> dict[str, Any]:
    return {"action": action, "magnitude": magnitude, "reason": "test COP", "priority": "low"}


def price(action: str, magnitude: float, priority: str = "medium") -> dict[str, Any]:
    return {"action": action, "magnitude": magnitude, "reason": "test price", "priority": priority}


def test_comfort_is_invariant_under_confidence() -> None:
    dm = WeightedDecisionMaker(PRIORITIES)
    full = dm.combine_actions_with_thermal(heating(2.0), None, None, None, FULL, None)
    none = dm.combine_actions_with_thermal(heating(2.0), None, None, None, NONE, None)
    assert full["breakdown"]["comfort"] == none["breakdown"]["comfort"]
    assert full["breakdown"]["comfort"] == pytest.approx(1.2)


def test_unavailable_optimizers_do_not_feed_comfort() -> None:
    result = WeightedDecisionMaker(PRIORITIES).combine_actions_with_thermal(
        heating(1.0), None, None, None, NONE
    )
    weights = result["effectiveWeights"]
    assert weights["comfort"] == pytest.approx(0.6)
    assert (weights["efficiency"], weights["cost"], weights["thermal"]) == (0, 0, 0)
    assert result["finalAdjustment"] == pytest.approx(0.6)


def test_optimizers_share_their_own_budget() -> None:
    result = WeightedDecisionMaker(PRIORITIES).combine_actions_with_thermal(
        heating(0),
        cop("decrease", 1.0),
        price("maintain", 0),
        {"adjustment": 0.5, "reason": "t", "priority": "low"},
        FULL,
    )
    w = result["effectiveWeights"]
    assert w["efficiency"] + w["cost"] + w["thermal"] == pytest.approx(0.4)
    assert w["comfort"] + w["efficiency"] + w["cost"] + w["thermal"] == pytest.approx(1.0)


def test_cost_multiplier_stays_within_budget() -> None:
    dm = WeightedDecisionMaker(PRIORITIES)
    normal = dm.combine_actions_with_thermal(
        heating(1), cop("decrease", 0.5), price("maintain", 0), None, FULL
    )
    boosted = dm.combine_actions_with_thermal(
        heating(1), cop("decrease", 0.5), price("reduce", -1.0, "high"), None, FULL
    )
    assert normal["effectiveWeights"]["comfort"] == boosted["effectiveWeights"]["comfort"]
    assert boosted["effectiveWeights"]["cost"] > normal["effectiveWeights"]["cost"]
    assert any("×3" in line for line in boosted["reasoning"])


def test_coast_displaces_only_when_negative() -> None:
    dm = WeightedDecisionMaker(PRIORITIES)
    coast = {"adjustment": -1.2, "reason": "coast", "priority": "high", "strength": 0.8}
    active = dm.combine_actions_with_thermal(heating(1), None, None, None, FULL, coast)
    assert active["effectiveWeights"]["coast"] == pytest.approx(0.8)
    assert active["effectiveWeights"]["comfort"] == pytest.approx(0.6 * 0.2)
    idle = dm.combine_actions_with_thermal(
        heating(1), None, None, None, FULL, {**coast, "adjustment": 0}
    )
    assert idle["effectiveWeights"]["coast"] == 0
    assert idle["effectiveWeights"]["comfort"] == pytest.approx(0.6)
    assert idle["priority"] == "high"


def test_anchor_excludes_thermal_priority() -> None:
    dm = WeightedDecisionMaker({**PRIORITIES, "thermal": 0.2})
    result = dm.combine_actions_with_thermal(heating(1), None, None, None, NONE)
    assert result["effectiveWeights"]["comfort"] == pytest.approx(0.6)
    assert dm.get_comfort_anchor() == pytest.approx(0.6)


def test_thermal_gated_and_excluded() -> None:
    dm = WeightedDecisionMaker({**PRIORITIES, "thermal": 0.2})
    thermal = {"adjustment": 0.5, "reason": "thermal boost", "priority": "medium"}
    low = dm.combine_actions_with_thermal(
        heating(0),
        None,
        None,
        thermal,
        {"copConfidence": 0, "buildingModelConfidence": 0.4, "priceDataAvailable": False},
    )
    assert low["effectiveWeights"]["thermal"] == 0
    assert low["finalAdjustment"] == 0
    metrics = {"copConfidence": 0, "buildingModelConfidence": 1, "priceDataAvailable": True}
    included = dm.combine_actions_with_thermal(
        heating(0), None, price("reduce", -1), thermal, metrics
    )
    excluded = dm.combine_actions_with_thermal(
        heating(0), None, price("reduce", -1), thermal, {**metrics, "thermalExcluded": True}
    )
    assert included["effectiveWeights"]["thermal"] > 0
    assert excluded["effectiveWeights"]["thermal"] == 0
    assert excluded["breakdown"]["thermal"] == 0
    assert excluded["effectiveWeights"]["cost"] == pytest.approx(0.4)
    assert "Thermal (0%): not used in the positional mode" in excluded["reasoning"]


def test_priorities_are_normalised_and_thermal_omitted_when_unset() -> None:
    dm = WeightedDecisionMaker({"comfort": 2, "efficiency": 1, "cost": 1})
    assert dm.get_priorities() == {"comfort": 0.5, "efficiency": 0.25, "cost": 0.25}
    assert dm.get_comfort_anchor() == pytest.approx(0.5)
