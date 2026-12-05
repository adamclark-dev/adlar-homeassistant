"""Heating hub TRV control: setpoint, compensation, write plan, valve % (new in 0.6.0, no TypeScript original).

* Setpoint: room target + clamp(TRV temperature − room temperature, 0, 5) when compensation is
  on and the room has its own sensor (Better Thermostat style "target offset": a TRV on a hot
  radiator reads high and would close too early), rounded to the TRV's step (default 0.5 °C)
  and clamped to its min / max.
* Writes only when the setpoint differs by >= 0.5 °C or the HVAC mode must change; setpoint
  writes to one TRV are at least 60 s apart, mode transitions (window open, room off, back on)
  are never delayed. The same command is not repeated within 60 s either (a TRV that is slow
  to report, or ignores a mode, would otherwise get it at every evaluation).
* Room off / window open: HVAC mode ``off``, or the minimum temperature when the TRV has no
  ``off`` mode.
* Valve %: from the TRV's attributes (``pi_heating_demand``, ``valve_position``, ``position``)
  or a same-device sensor / number ranked by its name (:func:`valve_entity_rank`).
* Failing writes back off (0.9.1, :class:`TrvBackoff`): after the n-th consecutive failure
  a TRV is not written for 1, 2, 4, ... minutes, at most 30; reset on a successful write or
  when the TRV reports a change (see :func:`trv_reported_change`). Since 0.11.0 the failures,
  the back-off end and the start of the outage (``since_ms``) are persisted (``to_dict`` /
  ``from_dict``), so a restart during an outage continues it instead of starting a new one.
* Strategy (0.13.0, :func:`trv_limiter_offset`): ``regulate`` (default, the TRV regulates the
  room on its setpoint as above) or ``limiter``: in a room that is heating (effective mode
  comfort / eco / pre-heat / boost / override with a target) the setpoint is the regulate
  setpoint + ``trv_limiter_offset_c``, rounded to the step and clamped to the TRV's maximum, so
  the valve stays open and only closes when the room is warmer than its target by the offset;
  the heat pump's water temperature keeps the house warm. Off, window open, away and holiday
  rooms are written as in regulate mode.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import math
from typing import Any, Final

from ..util.jscompat import js_round, js_round_to

TRV_MIN_WRITE_INTERVAL_MS: Final = 60_000
BACKOFF_BASE_MS: Final = 60_000
BACKOFF_MAX_MS: Final = 30 * 60_000
TRV_WRITE_THRESHOLD: Final = 0.5
MAX_COMPENSATION: Final = 5.0
DEFAULT_STEP: Final = 0.5
DEFAULT_MIN_TEMP: Final = 5.0
DEFAULT_MAX_TEMP: Final = 30.0
TRV_STRATEGIES: Final = ("regulate", "limiter")
# effective room modes in which the limiter strategy opens the valves (a heating room)
LIMITER_MODES: Final = frozenset({"comfort", "eco", "preheat", "boost", "override"})

VALVE_ATTRIBUTES: Final = ("pi_heating_demand", "valve_position", "position")
# name fragments of same-device valve entities, best first
_VALVE_HINTS: Final = (
    "pi_heating_demand",
    "heating_demand",
    "valve_position",
    "valve_opening",
    "position",
)
# configuration limits (e.g. Sonoff TRVZB "valve opening degree"), not the actual opening
_VALVE_EXCLUDE: Final = ("degree", "calibration", "closing", "limit", "max_", "min_")


def parse_pct(value: Any) -> float | None:
    """Return a 0-100 percentage, or None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    if not math.isfinite(number) or number < 0 or number > 100:
        return None
    return number


def valve_from_attributes(attributes: Mapping[str, Any]) -> float | None:
    """Valve opening reported as a TRV attribute."""
    for name in VALVE_ATTRIBUTES:
        if (value := parse_pct(attributes.get(name))) is not None:
            return value
    return None


def valve_entity_rank(domain: str, names: Sequence[str]) -> int | None:
    """Rank a same-device entity as valve-opening source (lower = better, None = not one).

    ``names`` are the entity id, unique id and original name (any case, spaces allowed).
    Sensors rank before numbers.
    """
    if domain not in ("sensor", "number"):
        return None
    text = " ".join(name.lower().replace(" ", "_") for name in names if name)
    if any(word in text for word in _VALVE_EXCLUDE):
        return None
    for index, hint in enumerate(_VALVE_HINTS):
        if hint in text:
            return index + (0 if domain == "sensor" else len(_VALVE_HINTS))
    return None


@dataclass(slots=True, frozen=True)
class TrvInfo:
    """The relevant state of one TRV climate entity."""

    entity_id: str
    available: bool
    hvac_mode: str | None = None
    hvac_modes: tuple[str, ...] = ()
    current_temperature: float | None = None
    setpoint: float | None = None
    min_temp: float = DEFAULT_MIN_TEMP
    max_temp: float = DEFAULT_MAX_TEMP
    step: float = DEFAULT_STEP

    @property
    def heat_mode(self) -> str | None:
        """The mode to heat in: ``heat``, else ``auto``, else None (mode is left alone)."""
        for mode in ("heat", "auto"):
            if mode in self.hvac_modes:
                return mode
        return None


@dataclass(slots=True, frozen=True)
class TrvCommand:
    """What to write to a TRV (None = leave unchanged)."""

    hvac_mode: str | None = None
    temperature: float | None = None


@dataclass(slots=True, frozen=True)
class TrvPlan:
    """Planned write and, when a write is rate limited, when to retry (epoch ms)."""

    command: TrvCommand | None = None
    retry_at_ms: float | None = None
    setpoint: float | None = None


def round_to_step(value: float, step: float) -> float:
    """Round to the TRV's temperature step."""
    step = step if step > 0 else DEFAULT_STEP
    return js_round_to(js_round(value / step) * step, 2)


def compensation_offset(trv_temperature: float | None, room_temperature: float | None) -> float:
    """clamp(TRV temperature − room temperature, 0, 5)."""
    if trv_temperature is None or room_temperature is None:
        return 0.0
    return max(0.0, min(MAX_COMPENSATION, trv_temperature - room_temperature))


def trv_setpoint(
    trv: TrvInfo, target: float, room_temperature: float | None, offset: float = 0.0
) -> float:
    """Setpoint for a TRV; pass ``room_temperature`` only when compensation applies.

    ``offset`` (limiter strategy) is added to the regulate setpoint (rounded to the step) and the
    result rounded and clamped again.
    """
    value = target + compensation_offset(trv.current_temperature, room_temperature)
    value = round_to_step(value, trv.step)
    if offset > 0:
        value = round_to_step(value + offset, trv.step)
    return max(trv.min_temp, min(trv.max_temp, value))


def trv_limiter_offset(
    strategy: str, effective_mode: str, target: float | None, offset_c: float
) -> float:
    """Setpoint offset of the TRV strategy for a room (0 = regulate as before)."""
    if strategy != "limiter" or target is None or effective_mode not in LIMITER_MODES:
        return 0.0
    return max(0.0, offset_c)


def plan_trv(
    trv: TrvInfo,
    target: float | None,
    *,
    room_temperature: float | None,
    compensate: bool,
    last_write_ms: float | None,
    now_ms: float,
    last_command: TrvCommand | None = None,
    offset: float = 0.0,
) -> TrvPlan:
    """Plan the write that brings a TRV to the room's target (None target = off).

    ``last_command`` is the command written at ``last_write_ms``: repeating it is rate
    limited like a setpoint change, even for a mode transition. ``offset`` is the limiter
    strategy's offset (:func:`trv_limiter_offset`; ignored without a target).
    """
    plan = _plan_trv(
        trv,
        target,
        room_temperature=room_temperature,
        compensate=compensate,
        last_write_ms=last_write_ms,
        now_ms=now_ms,
        offset=offset,
    )
    if (
        plan.command is not None
        and plan.command == last_command
        and last_write_ms is not None
        and now_ms - last_write_ms < TRV_MIN_WRITE_INTERVAL_MS
    ):
        return TrvPlan(
            retry_at_ms=last_write_ms + TRV_MIN_WRITE_INTERVAL_MS, setpoint=plan.setpoint
        )
    return plan


def _plan_trv(
    trv: TrvInfo,
    target: float | None,
    *,
    room_temperature: float | None,
    compensate: bool,
    last_write_ms: float | None,
    now_ms: float,
    offset: float = 0.0,
) -> TrvPlan:
    if not trv.available:
        return TrvPlan()
    if target is None:
        if "off" in trv.hvac_modes:
            if trv.hvac_mode != "off":
                return TrvPlan(TrvCommand(hvac_mode="off"))
            return TrvPlan()
        if trv.setpoint is None or abs(trv.setpoint - trv.min_temp) >= TRV_WRITE_THRESHOLD:
            return TrvPlan(TrvCommand(temperature=trv.min_temp), setpoint=trv.min_temp)
        return TrvPlan(setpoint=trv.min_temp)

    setpoint = trv_setpoint(trv, target, room_temperature if compensate else None, offset)
    heat_mode = trv.heat_mode
    mode_change = heat_mode is not None and trv.hvac_mode != heat_mode
    temp_change = trv.setpoint is None or abs(trv.setpoint - setpoint) >= TRV_WRITE_THRESHOLD
    if mode_change:
        return TrvPlan(TrvCommand(hvac_mode=heat_mode, temperature=setpoint), setpoint=setpoint)
    if not temp_change:
        return TrvPlan(setpoint=setpoint)
    if last_write_ms is not None and now_ms - last_write_ms < TRV_MIN_WRITE_INTERVAL_MS:
        return TrvPlan(retry_at_ms=last_write_ms + TRV_MIN_WRITE_INTERVAL_MS, setpoint=setpoint)
    return TrvPlan(TrvCommand(temperature=setpoint), setpoint=setpoint)


def backoff_delay_ms(failures: int) -> float:
    """Wait after ``failures`` consecutive failed writes: 1, 2, 4, ... minutes, at most 30."""
    if failures <= 0:
        return 0.0
    return float(min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** min(failures - 1, 16)))


@dataclass(slots=True)
class TrvBackoff:
    """Consecutive write failures per TRV and when it may be written again (epoch ms)."""

    failures: dict[str, int] = field(default_factory=dict)
    until_ms: dict[str, float] = field(default_factory=dict)
    since_ms: dict[str, float] = field(default_factory=dict)  # first failure of the outage

    def blocked_until(self, entity_id: str, now_ms: float) -> float | None:
        """End of the back-off of a TRV, or None when it may be written now."""
        until = self.until_ms.get(entity_id)
        return until if until is not None and until > now_ms else None

    def failed(self, entity_id: str, now_ms: float) -> int:
        """Record a failed write; returns the number of consecutive failures."""
        count = self.failures.get(entity_id, 0) + 1
        self.failures[entity_id] = count
        self.until_ms[entity_id] = now_ms + backoff_delay_ms(count)
        self.since_ms.setdefault(entity_id, now_ms)
        return count

    def reset(self, entity_id: str) -> bool:
        """Forget the failures of a TRV (write succeeded / it reported); True if it had any."""
        self.until_ms.pop(entity_id, None)
        self.since_ms.pop(entity_id, None)
        return self.failures.pop(entity_id, None) is not None

    def failing(self, entity_id: str) -> bool:
        """Whether the last write(s) to this TRV failed."""
        return entity_id in self.failures

    def failing_since(self, entity_id: str) -> float | None:
        """Epoch ms of the first failed write of the current outage (None when not failing)."""
        return self.since_ms.get(entity_id) if entity_id in self.failures else None

    def to_dict(self) -> dict[str, Any]:
        """JSON form ``{entity_id: {failures, until_ms, since_ms}}``."""
        return {
            entity_id: {
                "failures": count,
                "until_ms": self.until_ms.get(entity_id),
                "since_ms": self.since_ms.get(entity_id),
            }
            for entity_id, count in self.failures.items()
        }

    @classmethod
    def from_dict(cls, data: Any) -> TrvBackoff:
        """Lenient restore (entries without a positive failure count are dropped)."""
        backoff = cls()
        if not isinstance(data, Mapping):
            return backoff
        for entity_id, raw in data.items():
            if not isinstance(entity_id, str) or not isinstance(raw, Mapping):
                continue
            count = raw.get("failures")
            if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
                continue
            backoff.failures[entity_id] = count
            for name, target in (("until_ms", backoff.until_ms), ("since_ms", backoff.since_ms)):
                value = raw.get(name)
                if (
                    isinstance(value, int | float)
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                ):
                    target[entity_id] = float(value)
        return backoff


def trv_reported_change(
    old_state: str | None,
    old_attributes: Mapping[str, Any],
    new_state: str | None,
    new_attributes: Mapping[str, Any],
) -> bool:
    """Whether a TRV state change shows it responds: HVAC mode or setpoint changed.

    Temperature / valve reports alone do not count: a sleepy TRV keeps reporting its
    temperature while it misses every write.
    """
    if old_state != new_state:
        return True
    return old_attributes.get("temperature") != new_attributes.get("temperature")
