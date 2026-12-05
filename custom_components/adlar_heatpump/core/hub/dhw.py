"""Heating hub hot water schedule for Fjord water heaters (new in 0.13.0, no TypeScript original).

With ``dhw_schedule = "cheap"`` the hub heats every Fjord water heater in cheap periods (the
hub's :class:`~.price.PriceTimeline` with the Octopus dispatch overlay) and keeps its heat pump
off in between. Each Fjord has a :class:`DhwRuntime` with a phase:

* ``cheap``: heat pump enabled, target (DPS 116, the compressor setpoint) = ``dhw_target_c``,
  electric heater enabled only when ``dhw_allow_heater`` (its setpoint, DPS 118, then also
  ``dhw_target_c``), otherwise disabled.
  On the *legionella night* (``dhw_legionella``: the first cheap period that starts on local
  weekday ``dhw_legionella_day``, at most once in 6 days) the target is ``dhw_legionella_c``
  (capped at the unit's highest compressor setpoint, 63 °C) and the electric heater is enabled
  with its setpoint at ``dhw_legionella_c``, so the heater finishes what the heat pump cannot
  reach. The legionella heat-up counts as done once the tank reaches ``dhw_legionella_c`` - 1 °C.
* ``topup``: outside cheap periods, when ``dhw_topup_below_c`` > 0 and the tank is below it: heat
  pump only, target ``dhw_topup_below_c`` + 5 °C, until the tank reaches that (hysteresis).
* ``idle``: heat pump and electric heater disabled (the target is left as it is).

Writes (:attr:`DhwPlan.writes`, profile keys of the Fjord) happen only when a phase starts, and
only for the values that differ from what the unit reports (idempotent). After that the phase is
never written again: a change the user makes mid-phase is respected until the next transition
(:attr:`DhwRuntime.user_override`, logged once). A write that fails, or a unit that is
unavailable at the transition, is retried at most once a minute until it succeeds.

Disinfection: the hub never writes the Fjord's disinfection switch (DPS 129): the unit's own
disinfection program has its temperature and hold time on the controller, which the local
protocol does not expose, and switching it off would abort a running cycle. Legionella
protection is the legionella night above. While the unit reports its disinfection as running
(DPS 128 ``active``) the end-of-period writes wait until it has finished, so a running cycle is
never cut short.

The Fjord's own hysteresis still applies: its heat pump only starts when the tank is below the
target by the compressor differential (DPS 117, 2-20 °C, set on the unit). A tank within that
differential of the target at the start of a cheap period is not heated in that period; this is
accepted (the tank is warm enough), the schedule does not lower the target to force a start.

Schedule ``off`` (or the hub disabled / unloaded) leaves the Fjord as it is: the runtime is
cleared and nothing is written. Time is injected (epoch ms, time zone as ``tzinfo``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
import math
from typing import Any, Final

from ..util.jscompat import js_round
from .model import HubSettings
from .price import CHEAP, PriceTimeline
from .schedule import DAYS

# profile keys of the Fjord (profiles/fjord.py)
KEY_HEAT_PUMP: Final = "heat_pump_enabled"
KEY_HEATER: Final = "electric_heater_enabled"
KEY_SETPOINT: Final = "compressor_setpoint"
KEY_HEATER_SETPOINT: Final = "heater_setpoint"

PHASE_IDLE: Final = "idle"
PHASE_CHEAP: Final = "cheap"
PHASE_TOPUP: Final = "topup"
PHASES: Final = (PHASE_IDLE, PHASE_CHEAP, PHASE_TOPUP)

STATE_OFF: Final = "off"
STATE_WAITING: Final = "waiting"
STATE_CHEAP: Final = "cheap_heating"
STATE_TOPUP: Final = "topup"
STATE_LEGIONELLA: Final = "legionella"

TOPUP_HYSTERESIS_C: Final = 5.0
LEGIONELLA_DONE_MARGIN_C: Final = 1.0
LEGIONELLA_INTERVAL_MS: Final = 6 * 24 * 3_600_000  # at most one legionella night per 6 days
RETRY_MS: Final = 60_000
SETPOINT_TOLERANCE_C: Final = 0.5
MAX_COMPRESSOR_SETPOINT: Final = 63.0


@dataclass(slots=True, frozen=True)
class DhwSettings:
    """The hub's hot water schedule settings."""

    mode: str = "off"
    target_c: float = 50.0
    allow_heater: bool = False
    topup_below_c: float = 0.0
    legionella: bool = True
    legionella_day: str = "sun"
    legionella_c: float = 60.0

    @classmethod
    def from_settings(cls, settings: HubSettings) -> DhwSettings:
        """From :class:`~.model.HubSettings` (its ``dhw_*`` fields)."""
        return cls(
            mode=settings.dhw_schedule,
            target_c=settings.dhw_target_c,
            allow_heater=settings.dhw_allow_heater,
            topup_below_c=settings.dhw_topup_below_c,
            legionella=settings.dhw_legionella,
            legionella_day=settings.dhw_legionella_day,
            legionella_c=settings.dhw_legionella_c,
        )


@dataclass(slots=True, frozen=True)
class DhwDevice:
    """What a Fjord reports (None = unknown / not reported)."""

    available: bool
    water_temp: float | None = None
    heat_pump_enabled: bool | None = None
    heater_enabled: bool | None = None
    setpoint: float | None = None
    heater_setpoint: float | None = None
    disinfection_active: bool = False
    has_heater: bool = True  # electric heater switch present
    has_heater_setpoint: bool = True
    max_setpoint: float = MAX_COMPRESSOR_SETPOINT


@dataclass(slots=True)
class DhwRuntime:
    """Schedule state of one Fjord (persisted with the hub)."""

    phase: str | None = None  # None = not started (the first evaluation is a transition)
    period_start_ms: float | None = None
    period_end_ms: float | None = None
    legionella: bool = False
    applied: bool = False  # the phase's writes went out (or nothing needed writing)
    confirmed: bool = False  # the unit reported the phase's values since
    user_override: bool = False
    last_attempt_ms: float | None = None
    legionella_done_ms: float | None = None

    def reset(self) -> None:
        """Forget the phase (schedule off); the last legionella heat-up is kept."""
        done = self.legionella_done_ms
        self.phase = None
        self.period_start_ms = self.period_end_ms = None
        self.legionella = self.applied = self.confirmed = self.user_override = False
        self.last_attempt_ms = None
        self.legionella_done_ms = done

    def write_failed(self, now_ms: float) -> None:
        """Record that the phase's writes failed: retry after :data:`RETRY_MS`."""
        self.applied = False
        self.confirmed = False
        self.last_attempt_ms = now_ms

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "phase": self.phase,
            "period_start_ms": self.period_start_ms,
            "period_end_ms": self.period_end_ms,
            "legionella": self.legionella,
            "applied": self.applied,
            "confirmed": self.confirmed,
            "user_override": self.user_override,
            "legionella_done_ms": self.legionella_done_ms,
        }

    @classmethod
    def from_dict(cls, data: Any) -> DhwRuntime:
        """Lenient restore."""
        rt = cls()
        if not isinstance(data, Mapping):
            return rt
        phase = data.get("phase")
        rt.phase = phase if phase in PHASES else None
        rt.period_start_ms = _ms(data.get("period_start_ms"))
        rt.period_end_ms = _ms(data.get("period_end_ms"))
        rt.legionella_done_ms = _ms(data.get("legionella_done_ms"))
        if rt.phase is not None:
            rt.legionella = data.get("legionella") is True
            rt.applied = data.get("applied") is True
            rt.confirmed = data.get("confirmed") is True
            rt.user_override = data.get("user_override") is True
        return rt


def _ms(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


@dataclass(slots=True, frozen=True)
class DhwPlan:
    """Result of one evaluation of a Fjord's schedule."""

    state: str
    target: float | None = None
    next_start_ms: float | None = None
    writes: dict[str, Any] = field(default_factory=dict)
    due_ms: float | None = None
    log: tuple[str, ...] = ()


def next_cheap_start(timeline: PriceTimeline, now_ms: float) -> float | None:
    """Start of the next cheap run after ``now_ms`` (after the running one when cheap now)."""
    after = now_ms
    if timeline.level_at(now_ms) == CHEAP and (end := timeline.run_end(now_ms)) is not None:
        after = end
    for segment in timeline.segments:
        if segment.start_ms >= after and segment.level == CHEAP:
            return segment.start_ms
    return None


def is_legionella_period(
    settings: DhwSettings, start_ms: float, done_ms: float | None, tz: tzinfo
) -> bool:
    """Return whether a cheap period starting at ``start_ms`` is the legionella night."""
    if not settings.legionella or settings.legionella_day not in DAYS:
        return False
    if done_ms is not None and start_ms - done_ms < LEGIONELLA_INTERVAL_MS:
        return False
    local = datetime.fromtimestamp(start_ms / 1000, tz=UTC).astimezone(tz)
    return DAYS[local.weekday()] == settings.legionella_day


def _desired(settings: DhwSettings, rt: DhwRuntime, device: DhwDevice) -> dict[str, Any]:
    """Values the current phase wants (profile keys)."""
    values: dict[str, Any] = {}
    if rt.phase == PHASE_CHEAP:
        values[KEY_HEAT_PUMP] = True
        heater: bool
        heater_setpoint: int | None
        if rt.legionella:
            values[KEY_SETPOINT] = _int(min(settings.legionella_c, device.max_setpoint))
            heater, heater_setpoint = True, _int(settings.legionella_c)
        else:
            values[KEY_SETPOINT] = _int(min(settings.target_c, device.max_setpoint))
            heater = settings.allow_heater
            heater_setpoint = _int(settings.target_c) if heater else None
        if device.has_heater:
            values[KEY_HEATER] = heater
            if heater_setpoint is not None and device.has_heater_setpoint:
                values[KEY_HEATER_SETPOINT] = heater_setpoint
    elif rt.phase == PHASE_TOPUP:
        values[KEY_HEAT_PUMP] = True
        values[KEY_SETPOINT] = _int(
            min(settings.topup_below_c + TOPUP_HYSTERESIS_C, device.max_setpoint)
        )
        if device.has_heater:
            values[KEY_HEATER] = False
    elif rt.phase == PHASE_IDLE:
        values[KEY_HEAT_PUMP] = False
        if device.has_heater:
            values[KEY_HEATER] = False
    return values


def _int(value: float) -> int:
    return int(js_round(value))


def _reported(device: DhwDevice, key: str) -> Any:
    return {
        KEY_HEAT_PUMP: device.heat_pump_enabled,
        KEY_HEATER: device.heater_enabled,
        KEY_SETPOINT: device.setpoint,
        KEY_HEATER_SETPOINT: device.heater_setpoint,
    }.get(key)


def _matches(key: str, wanted: Any, reported: Any) -> bool:
    if reported is None:
        return False
    if key in (KEY_SETPOINT, KEY_HEATER_SETPOINT):
        return abs(float(reported) - float(wanted)) < SETPOINT_TOLERANCE_C
    return bool(reported) == bool(wanted)


def _phase_target(settings: DhwSettings, rt: DhwRuntime) -> float | None:
    """Return the tank temperature the phase heats to (legionella: with the electric heater)."""
    if rt.phase == PHASE_CHEAP:
        return settings.legionella_c if rt.legionella else settings.target_c
    if rt.phase == PHASE_TOPUP:
        return settings.topup_below_c + TOPUP_HYSTERESIS_C
    return None


def plan_dhw(
    settings: DhwSettings,
    rt: DhwRuntime,
    device: DhwDevice,
    *,
    cheap_now: bool,
    timeline: PriceTimeline,
    now_ms: float,
    tz: tzinfo,
) -> DhwPlan:
    """Evaluate one Fjord's schedule (updates ``rt``; see the module docstring)."""
    if settings.mode != "cheap":
        rt.reset()
        return DhwPlan(STATE_OFF)
    log: list[str] = []
    temp = device.water_temp
    topup_on = settings.topup_below_c > 0

    # ---- which phase now
    if rt.phase == PHASE_TOPUP:  # keep topping up until the hysteresis band is reached
        topup = topup_on and (temp is None or temp < settings.topup_below_c + TOPUP_HYSTERESIS_C)
    else:
        topup = topup_on and temp is not None and temp < settings.topup_below_c
    if cheap_now:
        wanted = PHASE_CHEAP
    elif topup:
        wanted = PHASE_TOPUP
    else:
        wanted = PHASE_IDLE

    if wanted != rt.phase:
        previous = rt.phase
        if (
            previous == PHASE_CHEAP
            and rt.legionella
            and (rt.legionella_done_ms or 0) < (rt.period_start_ms or 0)
        ):
            log.append("legionella temperature was not reached in the cheap period")
        rt.phase = wanted
        rt.applied = rt.confirmed = rt.user_override = False
        rt.last_attempt_ms = None
        rt.legionella = False
        rt.period_start_ms = rt.period_end_ms = None
        if wanted == PHASE_CHEAP:
            bounds = timeline.run_bounds(now_ms) if timeline.level_at(now_ms) == CHEAP else None
            rt.period_start_ms = bounds[0] if bounds is not None else now_ms
            rt.period_end_ms = bounds[1] if bounds is not None else None
            rt.legionella = is_legionella_period(
                settings, rt.period_start_ms, rt.legionella_done_ms, tz
            )
            log.append(
                "cheap period starts: legionella heat-up"
                if rt.legionella
                else "cheap period starts: heating"
            )
        elif wanted == PHASE_TOPUP:
            log.append(f"tank below {settings.topup_below_c:g} °C: top-up with the heat pump")
        elif previous == PHASE_TOPUP:
            log.append("top-up done: heat pump off")
        elif previous is None:
            log.append("schedule started outside a cheap period: heat pump off")
        else:
            log.append("cheap period ended: heat pump and electric heater off")
    elif wanted == PHASE_CHEAP:
        # a dispatch can extend the running period
        bounds = timeline.run_bounds(now_ms) if timeline.level_at(now_ms) == CHEAP else None
        if bounds is not None:
            rt.period_end_ms = bounds[1]

    # ---- legionella done?
    if (
        rt.phase == PHASE_CHEAP
        and rt.legionella
        and temp is not None
        and temp >= settings.legionella_c - LEGIONELLA_DONE_MARGIN_C
        and (rt.legionella_done_ms is None or rt.legionella_done_ms < (rt.period_start_ms or 0))
    ):
        rt.legionella_done_ms = now_ms
        log.append(f"legionella heat-up reached {temp:g} °C")

    # ---- writes
    desired = _desired(settings, rt, device)
    writes: dict[str, Any] = {}
    due: list[float] = []
    if not rt.applied:
        hold = device.disinfection_active and rt.phase != PHASE_CHEAP
        if rt.last_attempt_ms is not None and now_ms - rt.last_attempt_ms < RETRY_MS:
            due.append(rt.last_attempt_ms + RETRY_MS)
        elif not device.available:
            pass  # written when the unit is back (evaluated on its updates / the hub tick)
        elif hold:
            pass  # never cut a running disinfection short: written once it has finished
        else:
            writes = {
                key: value
                for key, value in desired.items()
                if not _matches(key, value, _reported(device, key))
            }
            rt.applied = True
            rt.confirmed = not writes
            rt.last_attempt_ms = now_ms
    elif not rt.user_override and device.available:
        reported_ok = all(
            _matches(key, value, _reported(device, key)) for key, value in desired.items()
        )
        if reported_ok:
            rt.confirmed = True
        elif rt.confirmed:
            rt.user_override = True
            log.append("changed on the unit or by an automation: respected until the next period")

    # ---- status
    next_start = next_cheap_start(timeline, now_ms) if rt.phase != PHASE_CHEAP else None
    if rt.phase == PHASE_CHEAP:
        state = STATE_LEGIONELLA if rt.legionella else STATE_CHEAP
        target = _phase_target(settings, rt)
    elif rt.phase == PHASE_TOPUP:
        state, target = STATE_TOPUP, _phase_target(settings, rt)
    else:
        state = STATE_WAITING
        legionella_next = next_start is not None and is_legionella_period(
            settings, next_start, rt.legionella_done_ms, tz
        )
        target = settings.legionella_c if legionella_next else settings.target_c
    if (change := timeline.next_change(now_ms)) is not None:
        due.append(change)
    return DhwPlan(
        state=state,
        target=target,
        next_start_ms=next_start,
        writes=writes,
        due_ms=min(due) if due else None,
        log=tuple(log),
    )
