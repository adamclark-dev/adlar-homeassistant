"""Port of lib/shared/utils/preheat-calculator.ts (empirical + physical pre-heat duration, G14)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any


@dataclass(frozen=True, slots=True)
class PreHeatCategory:
    """Pre-heat class by building time constant."""

    category: str
    hours_for_2_deg_c: float
    priority: int

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "category": self.category,
            "hoursFor2DegC": self.hours_for_2_deg_c,
            "priority": self.priority,
        }


@dataclass(frozen=True, slots=True)
class PreHeatConditions:
    """Current conditions for the physical estimate."""

    UA: float
    p_int: float
    outdoor_temp: float
    max_heating_power_kw: float

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PreHeatConditions:
        """Build from a TS-shaped dict ``{UA, pInt, outdoorTemp, maxHeatingPowerKw}``."""
        return cls(
            UA=data.get("UA", math.nan),
            p_int=data.get("pInt", math.nan),
            outdoor_temp=data.get("outdoorTemp", math.nan),
            max_heating_power_kw=data.get("maxHeatingPowerKw", math.nan),
        )


PREHEAT_GOAL_MARGIN = 0.3
PREHEAT_BLEND_START = 0.5
PREHEAT_BLEND_WIDTH = 1.0
PREHEAT_MONOTONE_STEP = 0.05


def _finite(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def get_pre_heat_category(tau: float) -> PreHeatCategory:
    """Empirical class by τ (hours)."""
    if tau < 5:
        return PreHeatCategory("very_fast_response", 2, 80)
    if tau < 10:
        return PreHeatCategory("fast_response", 4, 75)
    if tau < 20:
        return PreHeatCategory("medium_response", 8, 60)
    if tau < 40:
        return PreHeatCategory("slow_response", 16, 50)
    if tau < 80:
        return PreHeatCategory("very_slow_response", 24, 40)
    return PreHeatCategory("extremely_slow_response", 32, 30)


def calculate_pre_heat_duration(tau: float, temp_delta: float, max_hours: float = 48) -> float:
    """Empirical hours to rise ``temp_delta`` °C (scales linearly, capped at ``max_hours``)."""
    if not _finite(temp_delta) or temp_delta <= 0:
        return 0
    if not _finite(tau) or tau <= 0:
        tau = 20
    hours = get_pre_heat_category(tau).hours_for_2_deg_c
    return min(max_hours, (hours * temp_delta) / 2.0)


def _physical_pre_heat_hours(
    tau: float, indoor: float, target: float, c: PreHeatConditions
) -> float:
    goal = target - PREHEAT_GOAL_MARGIN
    if indoor >= goal:
        return 0
    t_eq = c.outdoor_temp + (c.max_heating_power_kw + c.p_int) / c.UA
    if t_eq <= goal:
        return math.inf
    return tau * math.log((t_eq - indoor) / (t_eq - goal))


def _blended_pre_heat_hours(
    tau: float, indoor: float, target: float, c: PreHeatConditions, max_hours: float
) -> float:
    delta = target - indoor
    classes = calculate_pre_heat_duration(tau, delta, max_hours)
    w = max(0, min(1, (delta - PREHEAT_BLEND_START) / PREHEAT_BLEND_WIDTH))
    if w == 0:
        return classes
    physical = _physical_pre_heat_hours(tau, indoor, target, c)
    if not math.isfinite(physical):
        return math.inf
    return (1 - w) * classes + w * physical


def _is_valid_conditions(c: PreHeatConditions | None) -> bool:
    return (
        c is not None
        and _finite(c.UA)
        and c.UA > 0
        and _finite(c.p_int)
        and _finite(c.outdoor_temp)
        and _finite(c.max_heating_power_kw)
        and c.max_heating_power_kw > 0
    )


def estimate_pre_heat_duration(
    tau: float,
    indoor_temp: float,
    target_temp: float,
    conditions: PreHeatConditions | None,
    max_hours: float = 48,
) -> float:
    """Pre-heat hours from the model, outdoor temperature and measured power (ADR-062 B7).

    Without valid conditions it falls back to the empirical classes. The result never gets
    shorter for a larger rise; unreachable goals give ``max_hours``.
    """
    delta = target_temp - indoor_temp
    if conditions is None or not _is_valid_conditions(conditions):
        return calculate_pre_heat_duration(tau, delta, max_hours)
    if not math.isfinite(delta) or delta <= 0:
        return 0
    effective_tau = tau if _finite(tau) and tau > 0 else 20
    hours = _blended_pre_heat_hours(effective_tau, indoor_temp, target_temp, conditions, max_hours)
    d = PREHEAT_BLEND_START
    while d < delta and hours < max_hours:
        hours = max(
            hours,
            _blended_pre_heat_hours(
                effective_tau, target_temp - d, target_temp, conditions, max_hours
            ),
        )
        d += PREHEAT_MONOTONE_STEP
    return min(max_hours, hours)
