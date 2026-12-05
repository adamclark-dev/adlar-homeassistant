"""Heating hub room state: target, calling for heat, window delay (new in 0.6.0, no TypeScript original).

Pure functions over one room; time is injected as epoch milliseconds.

Effective mode precedence (0.7.0, highest first): window open -> ``window`` (off); room mode
``off`` -> ``off``; house holiday -> ``holiday`` (``holiday_temp``); boost -> ``boost``
(comfort + delta); override -> ``override`` (its target / mode); presence away (room follows
presence) -> ``away`` (``min(away_temp, the scheduled / manual target)``, so away never raises a
room's target); mode ``auto`` -> the scheduled ``comfort`` / ``eco``;
mode ``comfort`` / ``eco`` -> that temperature. (0.6.0 ranked ``off`` above ``window``; the
target was None either way.)

0.8.0: ``preheat`` (comfort temperature) replaces the scheduled ``eco`` of an auto room while
pre-heat runs (:mod:`.preheat`), so it ranks below everything else; a price adjustment
(:func:`.price.price_adjustment`) is added to the target last and reported as
``price_adjust_c`` (the effective mode is unchanged).

0.12.0: the opt-in comfort dip (``price_comfort_dip_c``) lowers effective-mode ``comfort`` rooms
in expensive hours, never below the room's eco temperature (also reported as
``price_adjust_c``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ..util.jscompat import js_round_to
from .model import Room
from .override import Override
from .price import price_adjustment

# calling-for-heat hysteresis around the target (°C)
CALL_START_BELOW: Final = 0.2
CALL_STOP_ABOVE: Final = 0.1


def effective_mode(
    mode: str,
    *,
    window_open: bool,
    boost_active: bool,
    holiday: bool = False,
    override: bool = False,
    away: bool = False,
    scheduled: str | None = None,
    preheat: bool = False,
) -> str:
    """Effective mode of a room (see the module docstring for the precedence)."""
    if window_open:
        return "window"
    if mode == "off":
        return "off"
    if holiday:
        return "holiday"
    if boost_active:
        return "boost"
    if override:
        return "override"
    if away:
        return "away"
    if mode == "auto":
        scheduled = scheduled or "eco"
        return "preheat" if preheat and scheduled == "eco" else scheduled
    return mode


def room_target(
    room: Room,
    mode: str,
    boost_delta_c: float,
    *,
    override: Override | None = None,
    away_temp: float | None = None,
    holiday_temp: float | None = None,
    scheduled: str | None = None,
) -> float | None:
    """Target temperature for an effective mode (None = no heating).

    ``away`` never raises the target: it is ``away_temp`` capped at the comfort / eco target the
    room would otherwise have (its schedule for ``auto`` rooms, else its manual mode).
    """
    if mode in ("comfort", "preheat"):
        return room.comfort_temp
    if mode == "eco":
        return room.eco_temp
    if mode == "boost":
        return js_round_to(room.comfort_temp + boost_delta_c, 2)
    if mode == "holiday":
        return holiday_temp
    if mode == "away":
        base_mode = (scheduled or "eco") if room.mode == "auto" else room.mode
        base = room.comfort_temp if base_mode == "comfort" else room.eco_temp
        return base if away_temp is None else min(away_temp, base)
    if mode == "override" and override is not None:
        if override.mode == "off":
            return None
        if override.target is not None:
            return override.target
        return room.eco_temp if override.mode == "eco" else room.comfort_temp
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
    price_adjust_c: float = 0.0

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
    scheduled: str | None = None,
    override: Override | None = None,
    house_away: bool = False,
    away_temp: float | None = None,
    holiday_temp: float | None = None,
    preheat: bool = False,
    price_level: str | None = None,
    price_preheat_c: float = 0.0,
    price_setback_c: float = 0.0,
    price_floor_temp: float = 0.0,
    price_comfort_dip_c: float = 0.0,
) -> RoomState:
    """Evaluate the effective mode, target and calling state of a room.

    ``scheduled`` is the schedule's mode (``auto`` rooms), ``holiday_temp`` is set while the
    house is on holiday, ``house_away`` while presence says nobody is home, ``preheat`` while
    pre-heat runs, ``price_level`` (cheap / normal / expensive) when price-aware heating is on;
    ``price_floor_temp`` is the holiday temperature setting (setback floor),
    ``price_comfort_dip_c`` the opt-in comfort dip in expensive hours (0 = off).
    """
    mode = effective_mode(
        room.mode,
        window_open=window_open,
        boost_active=boost_active,
        holiday=holiday_temp is not None,
        override=override is not None,
        away=house_away and room.use_presence and away_temp is not None,
        scheduled=scheduled,
        preheat=preheat,
    )
    target = room_target(
        room,
        mode,
        boost_delta_c,
        override=override,
        away_temp=away_temp,
        holiday_temp=holiday_temp,
        scheduled=scheduled,
    )
    adjust = price_adjustment(
        mode,
        target,
        level=price_level,
        comfort_temp=room.comfort_temp,
        preheat_c=price_preheat_c,
        setback_c=price_setback_c,
        holiday_temp=price_floor_temp,
        eco_temp=room.eco_temp,
        comfort_dip_c=price_comfort_dip_c,
    )
    if target is not None and adjust:
        target = js_round_to(target + adjust, 2)
    return RoomState(
        room_id=room.id,
        temperature=temperature,
        target=target,
        effective_mode=mode,
        calling=calling_for_heat(temperature, target, was_calling),
        deficit=room_deficit(temperature, target),
        valve_pct=valve_pct,
        weight=room.weight,
        price_adjust_c=adjust,
    )
