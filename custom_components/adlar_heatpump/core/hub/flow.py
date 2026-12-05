"""Heating hub flow optimiser and heat on/off requests (new in 0.6.0, no TypeScript original).

Valve-led flow temperature (``flow_control = "valve_led"``), one step per control interval:

* a calling room's valve is >= 95 % open and that room is still below target -> the water is
  not warm enough: ``+flow_step``;
* every calling valve is below ``valve_target − 20 %`` and no calling room is more than
  0.3 °C below target -> the valves are throttling: ``−flow_step``;
* otherwise hold. Without valve data in any calling room the adjustment decays towards 0
  (reason ``hold``; the weighted room deficit still drives the adaptive control's PI);
* no calling room -> hold.

The cumulative adjustment is clamped to ±3 °C. ``"deficit"`` mode keeps it at 0 (the
weighted room temperature / target drive the existing adaptive PI) and ``"off"`` disables it.

Heat on/off (:func:`heat_request`): space heating is switched off when no heated room calls
for heat (all room temperatures known) and it has run ``min_run``; it is switched on again
only when the hub switched it off and it has been off for ``min_off``. A heat pump that is
cooling is never touched.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

from ..util.jscompat import js_round_to
from .model import HubSettings
from .room import RoomState

FLOW_ADJUSTMENT_LIMIT: Final = 3.0
VALVE_FULLY_OPEN_PCT: Final = 95.0
VALVE_THROTTLE_MARGIN_PCT: Final = 20.0
LOWER_MAX_DEFICIT_C: Final = 0.3
# a step may run this much early (timer jitter)
STEP_TOLERANCE_MS: Final = 5_000

# ``flow.reason`` keys (shared with the panel): ``disabled`` = hub switched off, ``off`` =
# flow control off, ``min_run`` / ``min_off`` = a heat on/off request waits for the minimum
# run / off time (set by :func:`heat_wait_reason`), ``cycle_guard`` = the cycle guard holds
# heating off (0.10.0, :mod:`.cycling`)
REASONS: Final = (
    "hold",
    "disabled",
    "off",
    "deficit",
    "no_demand",
    "valve_open",
    "valves_throttled",
    "min_run",
    "min_off",
    "cycle_guard",
)

type HeatRequest = Literal["on", "off"]


def _num(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


@dataclass(slots=True)
class FlowState:
    """Flow optimiser and heat on/off state (persisted)."""

    adjustment_c: float = 0.0
    reason: str = "hold"
    last_step_ms: float = 0
    heat_running: bool | None = None
    heat_changed_ms: float = 0
    heat_off_by_hub: bool = False
    space_before_off: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "adjustment_c": self.adjustment_c,
            "reason": self.reason,
            "last_step_ms": self.last_step_ms,
            "heat_running": self.heat_running,
            "heat_changed_ms": self.heat_changed_ms,
            "heat_off_by_hub": self.heat_off_by_hub,
            "space_before_off": self.space_before_off,
        }

    @classmethod
    def from_dict(cls, data: Any) -> FlowState:
        """Lenient restore."""
        state = cls()
        if not isinstance(data, Mapping):
            return state
        adjustment = _num(data.get("adjustment_c"))
        state.adjustment_c = max(-FLOW_ADJUSTMENT_LIMIT, min(FLOW_ADJUSTMENT_LIMIT, adjustment))
        reason = data.get("reason")
        state.reason = reason if reason in REASONS else "hold"
        state.last_step_ms = _num(data.get("last_step_ms"))
        running = data.get("heat_running")
        state.heat_running = running if isinstance(running, bool) else None
        state.heat_changed_ms = _num(data.get("heat_changed_ms"))
        state.heat_off_by_hub = data.get("heat_off_by_hub") is True
        space = data.get("space_before_off")
        state.space_before_off = space if isinstance(space, str) else None
        return state

    def next_step_at(self, settings: HubSettings) -> float | None:
        """When the next flow step is due (epoch ms); None before the first step."""
        if self.last_step_ms <= 0 or settings.flow_control == "off":
            return None
        return self.last_step_ms + settings.control_interval_min * 60_000

    def observe_heat(self, running: bool, space: str | None, now_ms: float) -> None:
        """Record whether the heat pump currently heats (``space`` = its space component)."""
        if space == "cool":
            self.heat_off_by_hub = False
        if self.heat_running is None:
            self.heat_running = running
            if self.heat_changed_ms <= 0:
                self.heat_changed_ms = now_ms
            return
        if running != self.heat_running:
            self.heat_running = running
            self.heat_changed_ms = now_ms
            if running:
                self.heat_off_by_hub = False


def _clamp(value: float) -> float:
    return js_round_to(max(-FLOW_ADJUSTMENT_LIMIT, min(FLOW_ADJUSTMENT_LIMIT, value)), 2)


def flow_step(
    state: FlowState, rooms: Sequence[RoomState], settings: HubSettings, now_ms: float
) -> float:
    """Run one control step (if due); returns the step applied (°C, 0 when held)."""
    if settings.flow_control == "off":
        state.adjustment_c = 0.0
        state.reason = "off"
        return 0.0
    if settings.flow_control == "deficit":
        previous = state.adjustment_c
        state.adjustment_c = 0.0
        state.reason = "deficit"
        state.last_step_ms = now_ms
        return -previous
    interval_ms = settings.control_interval_min * 60_000
    if state.last_step_ms > 0 and now_ms - state.last_step_ms < interval_ms - STEP_TOLERANCE_MS:
        return 0.0
    state.last_step_ms = now_ms
    step = settings.flow_step_c
    calling = [room for room in rooms if room.calling]
    previous = state.adjustment_c
    if not calling:
        state.reason = "no_demand"
        return 0.0
    with_valve = [room for room in calling if room.valve_pct is not None]
    if not with_valve:
        state.reason = "hold"
        if previous > 0:
            state.adjustment_c = _clamp(max(0.0, previous - step))
        elif previous < 0:
            state.adjustment_c = _clamp(min(0.0, previous + step))
        return js_round_to(state.adjustment_c - previous, 2)
    starved = any(
        (room.valve_pct or 0.0) >= VALVE_FULLY_OPEN_PCT and (room.deficit or 0.0) > 0
        for room in with_valve
    )
    throttled = all(
        (room.valve_pct or 0.0) < settings.valve_target_pct - VALVE_THROTTLE_MARGIN_PCT
        for room in with_valve
    ) and all((room.deficit or 0.0) <= LOWER_MAX_DEFICIT_C for room in calling)
    if starved:
        state.reason = "valve_open"
        state.adjustment_c = _clamp(previous + step)
    elif throttled:
        state.reason = "valves_throttled"
        state.adjustment_c = _clamp(previous - step)
    else:
        state.reason = "hold"
    return js_round_to(state.adjustment_c - previous, 2)


def all_temperatures_known(rooms: Sequence[RoomState]) -> bool:
    """Every heated room has a temperature (needed before switching heat off)."""
    return all(room.temperature is not None for room in rooms if room.heated)


def heat_wait_reason(
    state: FlowState,
    rooms: Sequence[RoomState],
    settings: HubSettings,
    now_ms: float,
    *,
    space: str | None,
) -> str | None:
    """``min_run`` / ``min_off`` while a heat off / on request waits for its minimum time."""
    if settings.flow_control == "off" or space == "cool" or state.heat_running is None:
        return None
    elapsed_min = (now_ms - state.heat_changed_ms) / 60_000
    calling = any(room.calling for room in rooms)
    if state.heat_running:
        if rooms and not calling and all_temperatures_known(rooms):
            return "min_run" if elapsed_min < settings.min_run_min else None
        return None
    if calling and state.heat_off_by_hub and elapsed_min < settings.min_off_min:
        return "min_off"
    return None


def heat_request(
    state: FlowState,
    rooms: Sequence[RoomState],
    settings: HubSettings,
    now_ms: float,
    *,
    space: str | None,
) -> HeatRequest | None:
    """Switch space heating on / off? (``space`` = current space component, None = off)."""
    if settings.flow_control == "off" or space == "cool" or state.heat_running is None:
        return None
    elapsed_min = (now_ms - state.heat_changed_ms) / 60_000
    calling = any(room.calling for room in rooms)
    if state.heat_running:
        if (
            rooms
            and not calling
            and all_temperatures_known(rooms)
            and elapsed_min >= settings.min_run_min
        ):
            return "off"
        return None
    if calling and state.heat_off_by_hub and elapsed_min >= settings.min_off_min:
        return "on"
    return None
