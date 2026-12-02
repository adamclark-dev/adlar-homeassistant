"""Port of lib/tuya/adaptive/weighted-decision-maker.ts (5-way weighted combination of actions).

Action objects keep the TS JSON shape (TypedDicts with camelCase keys), because they flow
unchanged into the ``adaptive_control_diagnostics`` payload and event tokens.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NotRequired, TypedDict, cast

from ..util.jscompat import js_or_zero, js_round, js_to_fixed


class ThermalAction(TypedDict):
    """Thermal-model action."""

    adjustment: float
    reason: str
    priority: str


class CoastAction(TypedDict):
    """Coast (overshoot) action."""

    adjustment: float
    reason: str
    priority: str
    strength: float


class ConfidenceMetrics(TypedDict):
    """Confidence of the inputs of a decision."""

    copConfidence: float
    buildingModelConfidence: float
    priceDataAvailable: bool
    thermalExcluded: NotRequired[bool]


class CombinedAction(TypedDict):
    """Weighted combination of all actions."""

    finalAdjustment: float
    breakdown: dict[str, float]
    reasoning: list[str]
    priority: str
    effectiveWeights: NotRequired[dict[str, float]]


DEFAULT_PRIORITIES: dict[str, float] = {
    "comfort": 0.60,
    "efficiency": 0.25,
    "cost": 0.15,
    "thermal": 0.20,
}


def _normalize(priorities: Mapping[str, Any]) -> dict[str, float | None]:
    thermal = priorities.get("thermal")
    total = (
        priorities["comfort"]
        + priorities["efficiency"]
        + priorities["cost"]
        + (thermal if thermal is not None else 0)
    )
    return {
        "comfort": priorities["comfort"] / total,
        "efficiency": priorities["efficiency"] / total,
        "cost": priorities["cost"] / total,
        "thermal": thermal / total if thermal else None,
    }


class WeightedDecisionMaker:
    """Combines heating (comfort), COP, price, thermal and coast actions into one adjustment."""

    def __init__(self, priorities: Mapping[str, Any]) -> None:
        """Create the decision maker with normalized priorities."""
        self._priorities = _normalize(priorities)

    def combine_actions_with_thermal(
        self,
        heating_action: Mapping[str, Any] | None,
        cop_action: Mapping[str, Any] | None,
        price_action: Mapping[str, Any] | None,
        thermal_action: Mapping[str, Any] | None,
        confidence_metrics: Mapping[str, Any],
        coast_action: Mapping[str, Any] | None = None,
    ) -> CombinedAction:
        """Combine heating, COP, price, thermal and coast actions into one adjustment."""
        reasoning: list[str] = []

        comfort_adjust = js_or_zero(
            heating_action["temperatureAdjustment"] if heating_action else None
        )
        efficiency_adjust = self._extract_cop_adjustment(cop_action)
        cost_adjust = self._extract_price_adjustment(price_action)
        thermal_adjust = js_or_zero(thermal_action["adjustment"] if thermal_action else None)

        p = self._priorities
        base_thermal = p["thermal"] if p["thermal"] is not None else 0.20

        cost_multiplier = 1.0
        if price_action:
            if price_action["action"] == "reduce":
                cost_multiplier = 3.0 if price_action["priority"] == "high" else 2.0
            elif price_action["action"] == "preheat":
                cost_multiplier = 1.5 if price_action["priority"] == "high" else 1.2

        coast_adjust = coast_action["adjustment"] if coast_action else 0
        if coast_adjust is None:
            coast_adjust = 0
        effective_coast_weight = (
            (coast_action.get("strength", 0) if coast_action else 0) if coast_adjust < 0 else 0
        )
        if effective_coast_weight is None:
            effective_coast_weight = 0
        existing_scale = 1 - effective_coast_weight

        comfort_anchor = self.get_comfort_anchor()

        # comfort/efficiency/cost are always numbers after _normalize (only thermal may be None)
        raw_efficiency = cast("float", p["efficiency"]) * confidence_metrics["copConfidence"]
        raw_cost = (
            cast("float", p["cost"])
            * cost_multiplier
            * (1.0 if confidence_metrics["priceDataAvailable"] else 0.0)
        )
        raw_thermal = (
            0
            if confidence_metrics.get("thermalExcluded")
            else base_thermal
            * (1.0 if confidence_metrics["buildingModelConfidence"] >= 0.5 else 0.0)
        )
        raw_sum = raw_efficiency + raw_cost + raw_thermal
        optimizer_budget = (1 - comfort_anchor) * existing_scale

        weights = {
            "comfort": comfort_anchor * existing_scale,
            "efficiency": (raw_efficiency / raw_sum) * optimizer_budget if raw_sum > 0 else 0,
            "cost": (raw_cost / raw_sum) * optimizer_budget if raw_sum > 0 else 0,
            "thermal": (raw_thermal / raw_sum) * optimizer_budget if raw_sum > 0 else 0,
            "coast": effective_coast_weight,
        }

        comfort_pct = _pct(weights["comfort"])
        efficiency_pct = _pct(weights["efficiency"])
        cost_pct = _pct(weights["cost"])
        thermal_pct = _pct(weights["thermal"])
        coast_pct = _pct(weights["coast"])
        cost_multiplier_str = f"×{js_to_fixed(cost_multiplier, 0)}" if cost_multiplier > 1 else ""

        if heating_action:
            reasoning.append(f"Comfort ({comfort_pct}%): {heating_action['reason']}")
        if cop_action and cop_action["action"] != "maintain":
            reasoning.append(f"Efficiency ({efficiency_pct}%): {cop_action['reason']}")
        if price_action and price_action["action"] != "maintain":
            reasoning.append(f"Cost ({cost_pct}%{cost_multiplier_str}): {price_action['reason']}")
        if confidence_metrics.get("thermalExcluded"):
            reasoning.append("Thermal (0%): not used in the positional mode")
        elif thermal_action and thermal_action["adjustment"] != 0:
            reasoning.append(f"Thermal ({thermal_pct}%): {thermal_action['reason']}")
        elif confidence_metrics["buildingModelConfidence"] < 0.5:
            reasoning.append("⚠️ Thermal (0%): conf <50%, disabled")
        if coast_action:
            reasoning.append(f"Coast ({coast_pct}%): {coast_action['reason']}")

        final_adjustment = (
            comfort_adjust * weights["comfort"]
            + efficiency_adjust * weights["efficiency"]
            + cost_adjust * weights["cost"]
            + thermal_adjust * weights["thermal"]
            + coast_adjust * weights["coast"]
        )

        all_priorities = [
            action.get("priority")
            for action in (heating_action, cop_action, price_action, thermal_action, coast_action)
            if action
        ]
        priority = "low"
        if "high" in all_priorities:
            priority = "high"
        elif "medium" in all_priorities:
            priority = "medium"

        return {
            "finalAdjustment": final_adjustment,
            "breakdown": {
                "comfort": comfort_adjust * weights["comfort"],
                "efficiency": efficiency_adjust * weights["efficiency"],
                "cost": cost_adjust * weights["cost"],
                "thermal": thermal_adjust * weights["thermal"],
                "coast": coast_adjust * weights["coast"],
            },
            "reasoning": reasoning,
            "priority": priority,
            "effectiveWeights": weights,
        }

    @staticmethod
    def _extract_cop_adjustment(action: Mapping[str, Any] | None) -> float:
        if not action or action["action"] == "maintain":
            return 0
        magnitude = float(action["magnitude"])
        return -magnitude if action["action"] == "decrease" else magnitude

    @staticmethod
    def _extract_price_adjustment(action: Mapping[str, Any] | None) -> float:
        if not action or action["action"] == "maintain":
            return 0
        return float(action["magnitude"])

    def set_priorities(self, priorities: Mapping[str, Any]) -> None:
        """Update priorities (normalized so they sum to 1)."""
        self._priorities = _normalize(priorities)

    def get_comfort_anchor(self) -> float:
        """Comfort / (comfort + efficiency + cost), 0.6 when that total is 0 (ADR-059 W2/ADR-060)."""
        p = self._priorities
        trio_total = p["comfort"] + p["efficiency"] + p["cost"]  # type: ignore[operator]
        return p["comfort"] / trio_total if trio_total > 0 else 0.6  # type: ignore[operator]

    def get_priorities(self) -> dict[str, float]:
        """Return normalized priorities; ``thermal`` is omitted when unset (like TS ``undefined``)."""
        return {key: value for key, value in self._priorities.items() if value is not None}

    def destroy(self) -> None:
        """Release resources (kept for parity with the TypeScript API)."""
        self._priorities = {"comfort": 0.6, "efficiency": 0.25, "cost": 0.15, "thermal": None}


def _pct(weight: float) -> str:
    return str(int(js_round(weight * 100)))
