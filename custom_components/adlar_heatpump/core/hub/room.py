"""Heating hub room state: target, calling for heat, window delay (new in 0.6.0, no TypeScript original).

Pure functions over one room; time is injected as epoch milliseconds.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ..util.jscompat import js_round_to
from .model import Room

# calling-for-heat hysteresis around the target (°C)
CALL_START_BELOW: Final = 0.2
CALL_STOP_ABOVE: Final = 0.1


def effective_mode(mode: str, *, window_open: bool, boost_active: bool) -> str:
    """``off`` / ``window`` / ``boost`` / ``comfort`` / ``eco`` (in that precedence)."""
    if mode == "off":
        return "off"
    if window_open:
        return "window"
    if boost_active:
        return "boost"
    return mode


def room_target(room: Room, mode: str, boost_delta_c: float) -> float | None:
    """Target temperature for an effective mode (None = no heating)."""
    if mode == "comfort":
        return room.comfort_temp
    if mode == "eco":
        return room.eco_temp
    if mode == "boost":
        return js_round_to(room.comfort_temp + boost_delta_c, 2)
    return None


def calling_for_heat(temperature: float | None, target: float | None, was_calling: bool) -> bool:
    """Hysteresis: start below target - 0.2 °C, stop at target + 0.1 °C or above."""
    if temperature is None or target is None:
        return False
    if was_calling:
        return temperature < target + CALL_STOP_ABOVE
    return temperature < target - CALL_START_BELOW


def room_deficit(temperature: float | None, target: float | None) -> float | None:
    """How far the room is below its target (°C, >= 0); None when unknown or not heated."""
    if temperature is None or target is None:
        return None
    return js_round_to(max(0.0, target - temperature), 2)


def room_temperature(sensor: float | None, trv_temperatures: Sequence[float]) -> float | None:
    """Room sensor, else the average of the TRVs' own temperatures."""
    if sensor is not None:
        return sensor
    if not trv_temperatures:
        return None
    return js_round_to(sum(trv_temperatures) / len(trv_temperatures), 2)


@dataclass(slots=True)
class WindowState:
    """Debounced window state of a room.

    ``raw`` is the sensors' current state (any open), ``raw_since_ms`` when it last changed
    and ``effective`` the state used for control: it follows ``raw`` once the open / close
    delay has passed.
    """

    raw: bool = False
    raw_since_ms: float = 0
    effective: bool = False

    def observe(self, raw: bool, now_ms: float) -> None:
        """Record the current sensor state."""
        if raw != self.raw:
            self.raw = raw
            self.raw_since_ms = now_ms

    def evaluate(self, now_ms: float, open_delay_s: float, close_delay_s: float) -> float | None:
        """Update ``effective``; return when to evaluate again (epoch ms) or None."""
        if self.raw == self.effective:
            return None
        delay_ms = (open_delay_s if self.raw else close_delay_s) * 1000
        due = self.raw_since_ms + delay_ms
        if now_ms >= due:
            self.effective = self.raw
            return None
        return due


@dataclass(slots=True, frozen=True)
class RoomState:
    """Evaluated state of a room."""

    room_id: str
    temperature: float | None
    target: float | None
    effective_mode: str
    calling: bool
    deficit: float | None
    valve_pct: float | None
    weight: float

    @property
    def heated(self) -> bool:
        """The room has a target (not off, no open window)."""
        return self.target is not None


def evaluate_room(
    room: Room,
    *,
    temperature: float | None,
    window_open: bool,
    boost_active: bool,
    was_calling: bool,
    valve_pct: float | None,
    boost_delta_c: float,
) -> RoomState:
    """Evaluate the effective mode, target and calling state of a room."""
    mode = effective_mode(room.mode, window_open=window_open, boost_active=boost_active)
    target = room_target(room, mode, boost_delta_c)
    return RoomState(
        room_id=room.id,
        temperature=temperature,
        target=target,
        effective_mode=mode,
        calling=calling_for_heat(temperature, target, was_calling),
        deficit=room_deficit(temperature, target),
        valve_pct=valve_pct,
        weight=room.weight,
    )
