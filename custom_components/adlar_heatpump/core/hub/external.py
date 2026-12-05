"""TRV external room sensor: discovery and write plan (new in 0.10.0, no TypeScript original).

Some TRVs regulate on a temperature written to them instead of their own radiator-side
reading. Sonoff TRVZB:

* **ZHA** (zha-device-handlers ``zhaquirks/sonoff/trvzb.py``): switch
  ``external_temperature_sensor`` (attribute ``external_temperature_sensor_enable``, 0x600E) and
  number ``external_temperature_sensor_value`` (0x600D; 0.0-99.9 °C, step 0.1). The number's state
  is unknown until it is written.
* **Zigbee2MQTT** (zigbee-herdsman-converters ``src/devices/sonoff.ts``): select
  ``temperature_sensor_select`` (``local_temperature`` / ``remote_temperature`` /
  ``remote_source_offline``; older releases ``internal`` / ``external``) and number
  ``external_temperature_input`` (0-99.9 °C, step 0.1).

Neither source documents a timeout; users report the TRVZB falls back to its internal sensor
after about 2 hours (7200 s) without a new value (Z2M reports ``remote_source_offline``). The
hub writes the room temperature (rounded to the number's step, within its min / max) when it
changed by >= :data:`EXTERNAL_WRITE_DELTA_C` since the last write and at least every
:data:`EXTERNAL_REFRESH_MS` (30 min, a quarter of that timeout); writes to one entity are at
least :data:`EXTERNAL_MIN_WRITE_INTERVAL_MS` apart.

Same-device entities are recognised by their entity id, unique id, original name and
translation key (:func:`external_entity_role`), like the valve entities in :mod:`.trv`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

from ..util.jscompat import js_round_to
from .trv import round_to_step

EXTERNAL_WRITE_DELTA_C: Final = 0.2
EXTERNAL_REFRESH_MS: Final = 30 * 60_000
EXTERNAL_MIN_WRITE_INTERVAL_MS: Final = 60_000
EXTERNAL_DEFAULT_MIN: Final = 0.0
EXTERNAL_DEFAULT_MAX: Final = 99.9
EXTERNAL_DEFAULT_STEP: Final = 0.1

type Role = Literal["value", "enable", "select"]

# name fragments per role, best first
_VALUE_HINTS: Final = (
    "external_temperature_sensor_value",  # ZHA (Sonoff TRVZB quirk)
    "external_temperature_input",  # Zigbee2MQTT
    "external_temperature",
)
_ENABLE_HINTS: Final = (
    "external_temperature_sensor",  # ZHA (Sonoff TRVZB quirk)
    "external_temperature",
    "external_sensor",
)
_SELECT_HINTS: Final = ("temperature_sensor_select",)  # Zigbee2MQTT
# offsets / calibration are corrections, not the sensor value
_EXCLUDE: Final = ("calibration", "offset")

EXTERNAL_OPTIONS: Final = ("remote_temperature", "external")
INTERNAL_OPTIONS: Final = ("local_temperature", "internal")


def _text(names: Sequence[str]) -> str:
    return " ".join(name.lower().replace(" ", "_") for name in names if name)


def external_entity_role(domain: str, names: Sequence[str]) -> tuple[Role, int] | None:
    """Role and rank (lower = better) of a same-device entity, None when it is not one.

    ``names`` are the entity id (object part), unique id, original name and translation key.
    """
    text = _text(names)
    if not text or any(word in text for word in _EXCLUDE):
        return None
    hints: tuple[str, ...]
    role: Role
    if domain == "number":
        role, hints = "value", _VALUE_HINTS
    elif domain == "switch":
        if "value" in text or "input" in text:
            return None
        role, hints = "enable", _ENABLE_HINTS
    elif domain == "select":
        role, hints = "select", _SELECT_HINTS
    else:
        return None
    for index, hint in enumerate(hints):
        if hint in text:
            return role, index
    return None


@dataclass(slots=True, frozen=True)
class ExternalEntities:
    """External-sensor entities of one TRV: the value number and how to switch to it."""

    value: str
    enable: str | None = None  # switch (ZHA)
    select: str | None = None  # select (Zigbee2MQTT)

    @property
    def has_mode(self) -> bool:
        """The TRV has an entity that switches between internal and external sensor."""
        return self.enable is not None or self.select is not None

    def to_dict(self) -> dict[str, str | None]:
        """JSON form."""
        return {"value": self.value, "enable": self.enable, "select": self.select}


def pick_external_entities(
    candidates: Sequence[tuple[str, str, Sequence[str]]],
) -> ExternalEntities | None:
    """Best value / enable / select entities from ``(entity_id, domain, names)``.

    None without a value number (the TRV does not support an external sensor).
    """
    best: dict[Role, tuple[int, str]] = {}
    for entity_id, domain, names in candidates:
        found = external_entity_role(domain, names)
        if found is None:
            continue
        role, rank = found
        if role not in best or (rank, entity_id) < best[role]:
            best[role] = (rank, entity_id)
    if "value" not in best:
        return None
    enable = best.get("enable")
    select = best.get("select")
    return ExternalEntities(
        value=best["value"][1],
        enable=enable[1] if enable else None,
        select=select[1] if select and not enable else None,
    )


def select_option(options: Sequence[str], external: bool) -> str | None:
    """Return the select option for the external (True) / internal (False) sensor."""
    for option in EXTERNAL_OPTIONS if external else INTERNAL_OPTIONS:
        if option in options:
            return option
    return None


def mode_from_state(
    entities: ExternalEntities, state: str | None, options: Sequence[str] = ()
) -> bool | None:
    """Whether the TRV uses the external sensor (None = unknown / no mode entity).

    ``state`` / ``options`` are those of the enable switch or the select.
    """
    if state is None:
        return None
    if entities.enable is not None:
        if state in ("on", "off"):
            return state == "on"
        return None
    if entities.select is not None:
        if state in EXTERNAL_OPTIONS:
            return True
        if state in INTERNAL_OPTIONS or state == "remote_source_offline" or state in options:
            return False
    return None


@dataclass(slots=True, frozen=True)
class ExternalInfo:
    """Current state of a TRV's external-sensor entities (temperatures in °C)."""

    entities: ExternalEntities
    available: bool
    mode: bool | None = None  # True = external, False = internal, None = unknown / no entity
    min_value: float = EXTERNAL_DEFAULT_MIN
    max_value: float = EXTERNAL_DEFAULT_MAX
    step: float = EXTERNAL_DEFAULT_STEP


@dataclass(slots=True)
class ExternalRuntime:
    """Per TRV: what the hub wrote (``managed`` is persisted, the rest is runtime only).

    ``managed`` = the hub switched / drives the TRV's external sensor (it switches it back
    to the internal sensor when no longer used); ``value_c`` / ``written_ms`` = the last
    successfully written value; ``value_attempt_ms`` / ``mode_attempt_ms`` = the last attempts.
    """

    managed: bool = False
    value_c: float | None = None
    written_ms: float | None = None
    value_attempt_ms: float | None = None
    mode_attempt_ms: float | None = None


@dataclass(slots=True, frozen=True)
class ExternalPlan:
    """Writes for one TRV: ``value`` (°C), then ``mode`` (True = external, False = internal).

    ``active`` = the TRV regulates on the written room temperature (its setpoint compensation
    is off); ``retry_at_ms`` = when to evaluate again.
    """

    value: float | None = None
    mode: bool | None = None
    active: bool = False
    retry_at_ms: float | None = None


def external_value(room_temperature: float, info: ExternalInfo) -> float:
    """Room temperature rounded to the number's step and clamped to its min / max."""
    step = info.step if info.step > 0 else EXTERNAL_DEFAULT_STEP
    value = round_to_step(room_temperature, step)
    return js_round_to(max(info.min_value, min(info.max_value, value)), 2)


def _allowed(last_ms: float | None, now_ms: float) -> bool:
    return last_ms is None or now_ms - last_ms >= EXTERNAL_MIN_WRITE_INTERVAL_MS


def plan_external(
    info: ExternalInfo | None,
    rt: ExternalRuntime,
    *,
    use: bool,
    room_temperature: float | None,
    hold: bool,
    now_ms: float,
) -> ExternalPlan:
    """Plan the external-sensor writes of one TRV.

    ``use`` = the room wants its sensor used (setting ``auto``, a fresh room sensor, room not
    off, hub enabled); ``hold`` = do not write the value now (the room is not heated: window
    open). Without ``use`` a TRV the hub manages is switched back to its internal sensor.
    """
    if info is None or not info.available:
        return ExternalPlan()
    entities = info.entities
    if not use:
        if not rt.managed or not entities.has_mode or info.mode is False:
            return ExternalPlan()
        if not _allowed(rt.mode_attempt_ms, now_ms):
            return ExternalPlan(
                retry_at_ms=(rt.mode_attempt_ms or 0) + EXTERNAL_MIN_WRITE_INTERVAL_MS
            )
        return ExternalPlan(mode=False)
    if room_temperature is None:
        return ExternalPlan()
    active = rt.written_ms is not None and (not entities.has_mode or info.mode is True)
    retry: list[float] = []
    value: float | None = None
    if not hold:
        candidate = external_value(room_temperature, info)
        due = (
            rt.written_ms is None
            or rt.value_c is None
            or js_round_to(abs(candidate - rt.value_c), 2) >= EXTERNAL_WRITE_DELTA_C
            or now_ms - rt.written_ms >= EXTERNAL_REFRESH_MS
        )
        if due and _allowed(rt.value_attempt_ms, now_ms):
            value = candidate
        elif due:
            retry.append((rt.value_attempt_ms or 0) + EXTERNAL_MIN_WRITE_INTERVAL_MS)
        elif rt.written_ms is not None:
            retry.append(rt.written_ms + EXTERNAL_REFRESH_MS)
    mode: bool | None = None
    if (
        entities.has_mode
        and info.mode is not True
        and (rt.written_ms is not None or value is not None)
    ):
        if _allowed(rt.mode_attempt_ms, now_ms):
            mode = True
        else:
            retry.append((rt.mode_attempt_ms or 0) + EXTERNAL_MIN_WRITE_INTERVAL_MS)
    return ExternalPlan(
        value=value, mode=mode, active=active, retry_at_ms=min(retry) if retry else None
    )


def read_options(attributes: Mapping[str, Any]) -> tuple[str, ...]:
    """``options`` attribute of a select entity."""
    options = attributes.get("options")
    if isinstance(options, (list, tuple)):
        return tuple(str(option) for option in options)
    return ()
