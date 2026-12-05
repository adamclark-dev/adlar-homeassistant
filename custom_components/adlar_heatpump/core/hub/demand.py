"""Heating hub house demand and the weighted indoor input (new in 0.6.0, no TypeScript original).

Demand per heated room: the valve opening when known, else its deficit scaled so that
1.5 °C below target counts as 100 %. Rooms not calling for heat count as 0 %. House demand
is the weighted average over all heated rooms; the demand room is the calling room with the
highest weighted need (ties: the larger deficit).

0.12.0: :func:`weighted_indoor` also returns ``price_shift_c``, the weighted mean of the rooms'
price adjustments (same rooms and weights as the target), so adaptive control can treat the
price part of the target as a target shift.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ..util.jscompat import js_round, js_round_to
from .room import RoomState

DEFICIT_FULL_DEMAND_C: Final = 1.5


@dataclass(slots=True, frozen=True)
class DemandResult:
    """House demand (0-100 %) and the room with the highest need."""

    demand_pct: int
    demand_room_id: str | None


def room_need(state: RoomState) -> float:
    """0..1 need of one room."""
    if not state.calling:
        return 0.0
    if state.valve_pct is not None:
        return max(0.0, min(1.0, state.valve_pct / 100))
    deficit = state.deficit or 0.0
    return max(0.0, min(1.0, deficit / DEFICIT_FULL_DEMAND_C))


def house_demand(states: Sequence[RoomState]) -> DemandResult:
    """Weighted house demand over the heated rooms."""
    heated = [state for state in states if state.heated]
    total_weight = sum(state.weight for state in heated)
    if not heated or total_weight <= 0:
        return DemandResult(0, None)
    demand = sum(state.weight * room_need(state) for state in heated) / total_weight
    best: RoomState | None = None
    best_key = (0.0, 0.0)
    for state in heated:
        if not state.calling:
            continue
        key = (state.weight * room_need(state), state.deficit or 0.0)
        if best is None or key > best_key:
            best, best_key = state, key
    return DemandResult(int(js_round(demand * 100)), best.room_id if best else None)


@dataclass(slots=True, frozen=True)
class WeightedIndoor:
    """Weighted room temperature and target for the adaptive control."""

    temperature: float
    target: float
    price_shift_c: float = 0.0


def weighted_price_shift(states: Sequence[RoomState]) -> float:
    """Weighted mean ``price_adjust_c`` of the rooms :func:`weighted_indoor` uses (0 without)."""
    rooms = [s for s in states if s.heated and s.temperature is not None and s.weight > 0]
    weight = sum(s.weight for s in rooms)
    if not rooms or weight <= 0:
        return 0.0
    return js_round_to(sum(s.weight * s.price_adjust_c for s in rooms) / weight, 2)


def weighted_indoor(states: Sequence[RoomState]) -> WeightedIndoor | None:
    """Weighted average temperature and target of heated rooms with a temperature."""
    rooms = [s for s in states if s.heated and s.temperature is not None and s.weight > 0]
    if not rooms:
        return None
    weight = sum(s.weight for s in rooms)
    temperature = sum(s.weight * (s.temperature or 0.0) for s in rooms) / weight
    target = sum(s.weight * (s.target or 0.0) for s in rooms) / weight
    return WeightedIndoor(
        js_round_to(temperature, 2), js_round_to(target, 2), weighted_price_shift(rooms)
    )
