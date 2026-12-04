"""Heating hub configuration: settings, rooms, validation (new in 0.6.0, no TypeScript original).

The configuration is edited over the websocket API and persisted in a ``Store``. Parsing is
strict (``HubValidationError`` names the offending field) so the API can report bad input;
:meth:`HubConfig.from_dict` is lenient for stored data and drops what it cannot parse.
Room ids are passed in by the caller (no randomness here).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
import math
import re
from typing import Any, Final

FLOW_CONTROL_MODES: Final = ("valve_led", "deficit", "off")
ROOM_MODES: Final = ("comfort", "eco", "off")
MAX_ROOMS: Final = 50
MAX_NAME_LENGTH: Final = 64
ROOM_TEMP_MIN: Final = 5.0
ROOM_TEMP_MAX: Final = 30.0

_ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")

# setting -> (type, min, max)
SETTING_RANGES: Final[dict[str, tuple[type, float, float]]] = {
    "valve_target_pct": (int, 30, 100),
    "flow_step_c": (float, 0.5, 3.0),
    "control_interval_min": (int, 1, 60),
    "min_run_min": (int, 0, 240),
    "min_off_min": (int, 0, 240),
    "window_open_delay_s": (int, 0, 3600),
    "window_close_delay_s": (int, 0, 3600),
    "boost_minutes": (int, 5, 1440),
    "boost_delta_c": (float, 0.5, 5.0),
}


class HubValidationError(ValueError):
    """Invalid hub configuration input."""

    def __init__(self, field_name: str, message: str) -> None:
        """Store the field and a readable message."""
        super().__init__(f"{field_name}: {message}")
        self.field = field_name


def _number(name: str, value: Any, kind: type, lo: float, hi: float) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HubValidationError(name, "must be a number")
    if not math.isfinite(value) or value < lo or value > hi:
        raise HubValidationError(name, f"must be between {lo:g} and {hi:g}")
    if kind is int:
        if value != int(value):
            raise HubValidationError(name, "must be a whole number")
        return int(value)
    return float(value)


def _entity_id(name: str, value: Any, domains: tuple[str, ...]) -> str:
    if not isinstance(value, str) or not _ENTITY_ID.match(value):
        raise HubValidationError(name, f"invalid entity id {value!r}")
    if value.split(".", 1)[0] not in domains:
        raise HubValidationError(name, f"{value} must be a {' / '.join(domains)} entity")
    return value


def _entity_list(name: str, value: Any, domains: tuple[str, ...]) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HubValidationError(name, "must be a list")
    result: list[str] = []
    for item in value:
        entity_id = _entity_id(name, item, domains)
        if entity_id not in result:
            result.append(entity_id)
    return result


@dataclass(slots=True)
class HubSettings:
    """House-wide hub settings."""

    flow_control: str = "valve_led"
    valve_target_pct: int = 80
    flow_step_c: float = 1.0
    control_interval_min: int = 5
    min_run_min: int = 20
    min_off_min: int = 10
    window_open_delay_s: int = 60
    window_close_delay_s: int = 120
    boost_minutes: int = 60
    boost_delta_c: float = 2.0

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def merged(self, data: Mapping[str, Any]) -> HubSettings:
        """Return a copy with ``data`` applied (partial updates allowed); strict."""
        values = self.to_dict()
        for key, value in data.items():
            if key == "flow_control":
                if value not in FLOW_CONTROL_MODES:
                    raise HubValidationError(key, f"must be one of {', '.join(FLOW_CONTROL_MODES)}")
                values[key] = value
            elif key in SETTING_RANGES:
                kind, lo, hi = SETTING_RANGES[key]
                values[key] = _number(key, value, kind, lo, hi)
            else:
                raise HubValidationError(key, "unknown setting")
        return HubSettings(**values)

    @classmethod
    def from_dict(cls, data: Any) -> HubSettings:
        """Lenient restore: invalid values keep their default."""
        settings = cls()
        if not isinstance(data, Mapping):
            return settings
        for key, value in data.items():
            try:
                settings = settings.merged({key: value})
            except HubValidationError:
                continue
        return settings


@dataclass(slots=True)
class Room:
    """One heated room."""

    id: str
    name: str
    area_id: str | None = None
    trvs: list[str] = field(default_factory=list)
    temperature_sensor: str | None = None
    valve_entities: dict[str, str] = field(default_factory=dict)
    window_sensors: list[str] = field(default_factory=list)
    comfort_temp: float = 21.0
    eco_temp: float = 18.0
    mode: str = "comfort"
    weight: float = 1.0
    trv_compensation: bool = True

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "id": self.id,
            "name": self.name,
            "area_id": self.area_id,
            "trvs": list(self.trvs),
            "temperature_sensor": self.temperature_sensor,
            "valve_entities": dict(self.valve_entities),
            "window_sensors": list(self.window_sensors),
            "comfort_temp": self.comfort_temp,
            "eco_temp": self.eco_temp,
            "mode": self.mode,
            "weight": self.weight,
            "trv_compensation": self.trv_compensation,
        }

    @classmethod
    def parse(cls, data: Mapping[str, Any], room_id: str, base: Room | None = None) -> Room:
        """Strictly parse ``data`` (merged over ``base`` when updating an existing room)."""
        values = base.to_dict() if base is not None else {}
        values.update(data)
        values["id"] = room_id

        name = values.get("name")
        if not isinstance(name, str) or not name.strip():
            raise HubValidationError("name", "is required")
        name = name.strip()
        if len(name) > MAX_NAME_LENGTH:
            raise HubValidationError("name", f"is longer than {MAX_NAME_LENGTH} characters")

        area_id = values.get("area_id")
        if area_id is not None and (not isinstance(area_id, str) or not area_id):
            raise HubValidationError("area_id", "must be an area id or null")

        trvs = _entity_list("trvs", values.get("trvs"), ("climate",))
        sensor = values.get("temperature_sensor")
        if sensor is not None:
            sensor = _entity_id("temperature_sensor", sensor, ("sensor",))
        windows = _entity_list(
            "window_sensors", values.get("window_sensors"), ("binary_sensor", "input_boolean")
        )

        raw_valves = values.get("valve_entities") or {}
        if not isinstance(raw_valves, Mapping):
            raise HubValidationError("valve_entities", "must be an object")
        if "valve_entities" not in data:
            # update without valve overrides: keep the stored ones of TRVs still in the room
            raw_valves = {trv: valve for trv, valve in raw_valves.items() if trv in trvs}
        valves: dict[str, str] = {}
        for trv, valve in raw_valves.items():
            if trv not in trvs:
                raise HubValidationError("valve_entities", f"{trv} is not one of the room's TRVs")
            if valve in (None, ""):
                continue
            valves[trv] = _entity_id("valve_entities", valve, ("number", "sensor"))

        comfort = _number(
            "comfort_temp", values.get("comfort_temp", 21.0), float, ROOM_TEMP_MIN, ROOM_TEMP_MAX
        )
        eco = _number("eco_temp", values.get("eco_temp", 18.0), float, ROOM_TEMP_MIN, ROOM_TEMP_MAX)
        mode = values.get("mode", "comfort")
        if mode not in ROOM_MODES:
            raise HubValidationError("mode", f"must be one of {', '.join(ROOM_MODES)}")
        weight = _number("weight", values.get("weight", 1.0), float, 0.1, 10.0)
        compensation = values.get("trv_compensation", True)
        if not isinstance(compensation, bool):
            raise HubValidationError("trv_compensation", "must be true or false")

        return cls(
            id=room_id,
            name=name,
            area_id=area_id,
            trvs=trvs,
            temperature_sensor=sensor,
            valve_entities=valves,
            window_sensors=windows,
            comfort_temp=float(comfort),
            eco_temp=float(eco),
            mode=mode,
            weight=float(weight),
            trv_compensation=compensation,
        )


@dataclass(slots=True)
class HubConfig:
    """The persisted hub configuration."""

    enabled: bool = True
    rooms: list[Room] = field(default_factory=list)
    settings: HubSettings = field(default_factory=HubSettings)

    def to_dict(self) -> dict[str, Any]:
        """JSON form (the websocket ``HubConfig``)."""
        return {
            "enabled": self.enabled,
            "rooms": [room.to_dict() for room in self.rooms],
            "settings": self.settings.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Any) -> HubConfig:
        """Lenient restore from the Store: unparsable rooms are dropped."""
        config = cls()
        if not isinstance(data, Mapping):
            return config
        config.enabled = data.get("enabled", True) is not False
        config.settings = HubSettings.from_dict(data.get("settings"))
        for raw in data.get("rooms") or []:
            if not isinstance(raw, Mapping) or not isinstance(raw.get("id"), str):
                continue
            try:
                room = Room.parse(raw, raw["id"])
                config._check_unique_trvs(room)
            except HubValidationError:
                continue
            config.rooms.append(room)
        return config

    def room(self, room_id: str) -> Room | None:
        """Return a room by id."""
        return next((room for room in self.rooms if room.id == room_id), None)

    def _check_unique_trvs(self, room: Room) -> None:
        for other in self.rooms:
            if other.id == room.id:
                continue
            if shared := set(other.trvs) & set(room.trvs):
                raise HubValidationError(
                    "trvs", f"{', '.join(sorted(shared))} already belongs to {other.name}"
                )

    def save_room(self, data: Mapping[str, Any], new_id: str) -> tuple[Room, bool]:
        """Create (no / empty ``id``) or update a room; returns (room, created).

        Raises ``KeyError`` for an unknown id and ``HubValidationError`` for bad input.
        """
        room_id = data.get("id")
        existing: Room | None = None
        if room_id:
            if not isinstance(room_id, str) or (existing := self.room(room_id)) is None:
                raise KeyError(room_id)
        elif len(self.rooms) >= MAX_ROOMS:
            raise HubValidationError("rooms", f"at most {MAX_ROOMS} rooms")
        room = Room.parse(data, existing.id if existing else new_id, existing)
        self._check_unique_trvs(room)
        if existing is None:
            self.rooms.append(room)
            return room, True
        self.rooms[self.rooms.index(existing)] = room
        return room, False

    def remove_room(self, room_id: str) -> Room:
        """Remove a room (KeyError when unknown)."""
        room = self.room(room_id)
        if room is None:
            raise KeyError(room_id)
        self.rooms.remove(room)
        return room
