"""Heating hub configuration: settings, rooms, validation (new in 0.6.0, no TypeScript original).

The configuration is edited over the websocket API and persisted in a ``Store``. Parsing is
strict (``HubValidationError`` names the offending field) so the API can report bad input;
:meth:`HubConfig.from_dict` is lenient for stored data and drops what it cannot parse.
Room ids are passed in by the caller (no randomness here).

0.7.0: room mode ``auto`` (follow the week :class:`~.schedule.Schedule`), ``use_presence``,
presence / away / holiday / override settings and the house holiday mode.

0.8.0: pre-heat (``preheat_enabled``, ``max_preheat_min``) and price-aware heating
(``price_aware``, ``price_preheat_c``, ``price_setback_c``) settings; Store v3 keeps each room's
learned heat-up samples and pre-heat accuracy log in the room runtime.

0.9.0: rooms from Home Assistant areas (:mod:`.areas`): ``Room.follow_area`` (devices come from
the area and are re-synced), ``Room.auto_created`` (informational), ``Room.area_name`` (the area
name seen at the last sync: the room follows an area rename only while its name still equals
it), ``HubSettings.auto_rooms`` and ``HubConfig.excluded_areas`` (areas marked "Don't manage").
Store v4 marks existing rooms ``follow_area: false``.

0.10.0: ``Room.trv_external_sensor`` (``auto`` = write the room sensor's temperature into TRVs
that support an external sensor, ``off``) and the cycle guard settings (``cycle_guard``,
``cycle_guard_max_off_min``). Store v5 sets ``trv_external_sensor: auto`` on existing rooms.

0.12.0: ``price_preheat_c`` range 0-2.0 (stored values in range are kept), the opt-in comfort dip
in expensive hours ``price_comfort_dip_c`` (0-1.0, default 0) and ``dispatch_entity`` (``""`` =
find the Octopus Intelligent dispatching entity, ``"none"``, or a ``binary_sensor`` entity id).
Store v7 (no data change: the new settings take their defaults when the configuration is loaded).

0.12.1: heat-off rule settings (:func:`~.flow.heat_request`): ``heat_off_when_satisfied`` (false =
keep heating on at low power; true = the rule before 0.12.1), ``heat_off_margin_c``,
``heat_off_delay_min`` and ``heat_off_outdoor_c``. No Store change (defaults fill in on load).

0.13.0: TRV strategy (``trv_strategy``: ``regulate`` / ``limiter``, ``trv_limiter_offset_c``),
the charging entity a dispatch needs (``dispatch_charging_entity``: ``""`` = automatic,
``"none"`` or a ``binary_sensor`` entity id) and the hot water schedule of Fjord water heaters
(``dhw_schedule``: ``off`` / ``cheap``, ``dhw_target_c``, ``dhw_allow_heater``,
``dhw_topup_below_c`` (0 = off, else 25-45), ``dhw_legionella``, ``dhw_legionella_day``,
``dhw_legionella_c``). No Store change for the configuration (defaults fill in on load).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime, tzinfo
import math
import re
from typing import Any, Final

from ..report.weekly import REPORT_SETTINGS, parse_report_setting
from .dispatch import CHARGING_AUTO, CHARGING_NONE, DISPATCH_AUTO, DISPATCH_NONE
from .errors import HubValidationError
from .schedule import DAYS, Schedule
from .trv import TRV_STRATEGIES

FLOW_CONTROL_MODES: Final = ("valve_led", "deficit", "off")
ROOM_MODES: Final = ("auto", "comfort", "eco", "off")
OVERRIDE_MODES: Final = ("comfort", "eco", "off")
OVERRIDE_DURATIONS: Final = ("next_change", "2h", "4h", "permanent")
EXTERNAL_SENSOR_MODES: Final = ("auto", "off")
DHW_SCHEDULES: Final = ("off", "cheap")
DHW_TOPUP_MIN_C: Final = 25.0
DHW_TOPUP_MAX_C: Final = 45.0
PRESENCE_DOMAINS: Final = ("person", "device_tracker", "binary_sensor")
MAX_ROOMS: Final = 50
MAX_NAME_LENGTH: Final = 64
ROOM_TEMP_MIN: Final = 5.0
ROOM_TEMP_MAX: Final = 30.0

_ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


def valid_entity_id(value: str) -> bool:
    """Return whether ``value`` is an entity id the room validation accepts."""
    return bool(_ENTITY_ID.match(value))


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
    "away_temp": (float, 5.0, 30.0),
    "away_delay_min": (int, 0, 1440),
    "holiday_temp": (float, 5.0, 30.0),
    "max_preheat_min": (int, 0, 360),
    "price_preheat_c": (float, 0.0, 2.0),
    "price_setback_c": (float, 0.0, 5.0),
    "price_comfort_dip_c": (float, 0.0, 1.0),
    "cycle_guard_max_off_min": (int, 10, 240),
    "heat_off_margin_c": (float, 0.2, 2.0),
    "heat_off_delay_min": (int, 5, 240),
    "heat_off_outdoor_c": (float, 10.0, 25.0),
    "trv_limiter_offset_c": (float, 0.5, 4.0),
    "dhw_target_c": (float, 40.0, 60.0),
    "dhw_legionella_c": (float, 55.0, 65.0),
}
BOOL_SETTINGS: Final = (
    "preheat_enabled",
    "price_aware",
    "auto_rooms",
    "cycle_guard",
    "heat_off_when_satisfied",
    "dhw_allow_heater",
    "dhw_legionella",
)
# string settings with a fixed choice (0.13.0)
CHOICE_SETTINGS: Final[dict[str, tuple[str, ...]]] = {
    "trv_strategy": TRV_STRATEGIES,
    "dhw_schedule": DHW_SCHEDULES,
    "dhw_legionella_day": DAYS,
}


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


def _dispatch_entity(name: str, value: Any) -> str:
    if value in (DISPATCH_AUTO, DISPATCH_NONE):
        return str(value)
    return _entity_id(name, value, ("binary_sensor",))


def _charging_entity(name: str, value: Any) -> str:
    if value in (CHARGING_AUTO, CHARGING_NONE):
        return str(value)
    return _entity_id(name, value, ("binary_sensor",))


def _topup(name: str, value: Any) -> float:
    """0 (off) or 25-45 °C."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HubValidationError(name, "must be a number")
    if value == 0:
        return 0.0
    return float(_number(name, value, float, DHW_TOPUP_MIN_C, DHW_TOPUP_MAX_C))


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
    away_temp: float = 16.0
    away_delay_min: int = 15
    presence_entities: list[str] = field(default_factory=list)
    holiday_temp: float = 12.0
    override_default: str = "next_change"
    preheat_enabled: bool = True
    max_preheat_min: int = 180
    price_aware: bool = False
    price_preheat_c: float = 0.5
    price_setback_c: float = 1.0
    price_comfort_dip_c: float = 0.0
    dispatch_entity: str = DISPATCH_AUTO
    auto_rooms: bool = True
    cycle_guard: bool = True
    cycle_guard_max_off_min: int = 60
    # heat-off rule (0.12.1): false = keep heating on at low power until the rooms are clearly
    # warm (margin, delay) or it is warm outside; true = off as soon as no room calls
    heat_off_when_satisfied: bool = False
    heat_off_margin_c: float = 0.5
    heat_off_delay_min: int = 30
    heat_off_outdoor_c: float = 16.0
    # TRV strategy (0.13.0): "regulate" (TRVs regulate the room) or "limiter" (valves stay open
    # and only close when a room is warmer than its target by the offset)
    trv_strategy: str = "regulate"
    trv_limiter_offset_c: float = 1.5
    # a dispatch needs this entity charging (0.13.0): "" = automatic, "none", or an entity id
    dispatch_charging_entity: str = CHARGING_AUTO
    # hot water schedule of Fjord water heaters (0.13.0, :mod:`.dhw`)
    dhw_schedule: str = "off"
    dhw_target_c: float = 50.0
    dhw_allow_heater: bool = False
    dhw_topup_below_c: float = 0.0
    dhw_legionella: bool = True
    dhw_legionella_day: str = "sun"
    dhw_legionella_c: float = 60.0
    # weekly report delivery (0.10.0, worker B; validated by core/report/weekly.py)
    report_notify: str = ""
    report_day: str = "sun"
    report_time: str = "18:00"

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        values = {f.name: getattr(self, f.name) for f in fields(self)}
        values["presence_entities"] = list(self.presence_entities)
        return values

    @property
    def presence_configured(self) -> bool:
        """Presence entities are set (else the house always counts as home)."""
        return bool(self.presence_entities)

    def merged(self, data: Mapping[str, Any]) -> HubSettings:
        """Return a copy with ``data`` applied (partial updates allowed); strict."""
        values = self.to_dict()
        for key, value in data.items():
            if key == "flow_control":
                if value not in FLOW_CONTROL_MODES:
                    raise HubValidationError(key, f"must be one of {', '.join(FLOW_CONTROL_MODES)}")
                values[key] = value
            elif key == "override_default":
                if value not in OVERRIDE_DURATIONS:
                    raise HubValidationError(key, f"must be one of {', '.join(OVERRIDE_DURATIONS)}")
                values[key] = value
            elif key == "presence_entities":
                values[key] = _entity_list(key, value, PRESENCE_DOMAINS)
            elif key == "dispatch_entity":
                values[key] = _dispatch_entity(key, value)
            elif key == "dispatch_charging_entity":
                values[key] = _charging_entity(key, value)
            elif key in CHOICE_SETTINGS:
                if value not in CHOICE_SETTINGS[key]:
                    raise HubValidationError(
                        key, f"must be one of {', '.join(CHOICE_SETTINGS[key])}"
                    )
                values[key] = value
            elif key == "dhw_topup_below_c":
                values[key] = _topup(key, value)
            elif key in BOOL_SETTINGS:
                if not isinstance(value, bool):
                    raise HubValidationError(key, "must be true or false")
                values[key] = value
            elif key in SETTING_RANGES:
                kind, lo, hi = SETTING_RANGES[key]
                values[key] = _number(key, value, kind, lo, hi)
            elif key in REPORT_SETTINGS:  # weekly report delivery (0.10.0)
                values[key] = parse_report_setting(key, value)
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
    schedule: Schedule = field(default_factory=Schedule)
    use_presence: bool = True
    follow_area: bool = False
    auto_created: bool = False
    area_name: str | None = None
    trv_external_sensor: str = "auto"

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
            "schedule": self.schedule.to_dict(),
            "use_presence": self.use_presence,
            "follow_area": self.follow_area,
            "auto_created": self.auto_created,
            "area_name": self.area_name,
            "trv_external_sensor": self.trv_external_sensor,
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
        schedule = Schedule.parse(values.get("schedule"))
        use_presence = values.get("use_presence", True)
        if not isinstance(use_presence, bool):
            raise HubValidationError("use_presence", "must be true or false")
        follow_area = values.get("follow_area", False)
        if not isinstance(follow_area, bool):
            raise HubValidationError("follow_area", "must be true or false")
        if follow_area and area_id is None:
            raise HubValidationError("follow_area", "needs an area")
        auto_created = values.get("auto_created", False)
        if not isinstance(auto_created, bool):
            raise HubValidationError("auto_created", "must be true or false")
        area_name = values.get("area_name")
        if area_name is not None and not isinstance(area_name, str):
            raise HubValidationError("area_name", "must be text or null")
        external = values.get("trv_external_sensor", "auto")
        if external not in EXTERNAL_SENSOR_MODES:
            raise HubValidationError(
                "trv_external_sensor", f"must be one of {', '.join(EXTERNAL_SENSOR_MODES)}"
            )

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
            schedule=schedule,
            use_presence=use_presence,
            follow_area=follow_area,
            auto_created=auto_created,
            area_name=area_name,
            trv_external_sensor=external,
        )


def migrate_stored(old_version: int, data: Any) -> dict[str, Any]:
    """Migrate the hub Store data to the current version (7).

    v1 -> v2 (0.7.0): rooms keep their manual mode and get an empty schedule and
    ``use_presence``; the house gets a disabled holiday; room runtime has no overrides.
    v2 -> v3 (0.8.0): every room runtime starts with no learned samples and an empty pre-heat
    accuracy log (new settings take their defaults when the configuration is loaded).
    v3 -> v4 (0.9.0): existing rooms keep their hand-picked devices (``follow_area: false``,
    ``auto_created: false``); ``auto_rooms`` and ``excluded_areas`` take their defaults.
    v4 -> v5 (0.10.0): rooms get ``trv_external_sensor: auto``; the compressor cycles and the
    cycle guard start empty (new settings take their defaults).
    v5 -> v6 (0.11.0): the TRV write back-off is persisted; it starts empty (no outage).
    v6 -> v7 (0.12.0): no data change; ``price_comfort_dip_c`` (0) and ``dispatch_entity``
    (auto) take their defaults and a stored ``price_preheat_c`` stays as it is (the range only
    widened).
    """
    result: dict[str, Any] = dict(data) if isinstance(data, Mapping) else {}
    if old_version < 2:
        config = dict(result.get("config") or {})
        rooms = []
        for raw in config.get("rooms") or []:
            if isinstance(raw, Mapping):
                room = dict(raw)
                room.setdefault("schedule", Schedule().to_dict())
                room.setdefault("use_presence", True)
                rooms.append(room)
        config["rooms"] = rooms
        config.setdefault("holiday", Holiday().to_dict())
        result["config"] = config
    if old_version < 3:
        runtimes = result.get("rooms")
        migrated: dict[str, Any] = {}
        if isinstance(runtimes, Mapping):
            for room_id, raw in runtimes.items():
                runtime = dict(raw) if isinstance(raw, Mapping) else {}
                runtime.setdefault("learning", {"samples": []})
                runtime.setdefault("accuracy", [])
                migrated[str(room_id)] = runtime
        result["rooms"] = migrated
    if old_version < 4:
        config = dict(result.get("config") or {})
        rooms = []
        for raw in config.get("rooms") or []:
            if isinstance(raw, Mapping):
                room = dict(raw)
                room.setdefault("follow_area", False)
                room.setdefault("auto_created", False)
                rooms.append(room)
        config["rooms"] = rooms
        result["config"] = config
    if old_version < 5:
        config = dict(result.get("config") or {})
        rooms = []
        for raw in config.get("rooms") or []:
            if isinstance(raw, Mapping):
                room = dict(raw)
                room.setdefault("trv_external_sensor", "auto")
                rooms.append(room)
        config["rooms"] = rooms
        result["config"] = config
    if old_version < 6:
        result.setdefault("trv_backoff", {})
    return result


def parse_until(value: Any, tz: tzinfo) -> datetime | None:
    """ISO 8601 date-time (naive = local time in ``tz``) -> aware UTC; None stays None."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise HubValidationError("until", "must be an ISO date-time or null")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as err:
        raise HubValidationError("until", f"invalid date-time {value!r}") from err
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(UTC)


@dataclass(slots=True)
class Holiday:
    """House holiday mode: every room at ``holiday_temp`` until ``until`` (None = indefinite)."""

    enabled: bool = False
    until: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        """JSON form (``until`` ISO 8601 UTC or null)."""
        return {
            "enabled": self.enabled,
            "until": self.until.isoformat() if self.until is not None else None,
        }

    @classmethod
    def parse(cls, enabled: Any, until: Any, *, now: datetime, tz: tzinfo) -> Holiday:
        """Strict parse; ``until`` must lie in the future (ignored when disabled)."""
        if not isinstance(enabled, bool):
            raise HubValidationError("enabled", "must be true or false")
        if not enabled:
            return cls()
        end = parse_until(until, tz)
        if end is not None and end <= now:
            raise HubValidationError("until", "must be in the future")
        return cls(True, end)

    @classmethod
    def from_dict(cls, data: Any) -> Holiday:
        """Lenient restore."""
        if not isinstance(data, Mapping) or data.get("enabled") is not True:
            return cls()
        try:
            until = parse_until(data.get("until"), UTC)
        except HubValidationError:
            until = None
        return cls(True, until)

    def active(self, now: datetime) -> bool:
        """Return whether holiday mode is on and has not ended."""
        return self.enabled and (self.until is None or now < self.until)


@dataclass(slots=True)
class HubConfig:
    """The persisted hub configuration."""

    enabled: bool = True
    rooms: list[Room] = field(default_factory=list)
    settings: HubSettings = field(default_factory=HubSettings)
    holiday: Holiday = field(default_factory=Holiday)
    excluded_areas: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """JSON form (the websocket ``HubConfig``)."""
        return {
            "enabled": self.enabled,
            "rooms": [room.to_dict() for room in self.rooms],
            "settings": self.settings.to_dict(),
            "holiday": self.holiday.to_dict(),
            "excluded_areas": list(self.excluded_areas),
        }

    @classmethod
    def from_dict(cls, data: Any) -> HubConfig:
        """Lenient restore from the Store: unparsable rooms are dropped."""
        config = cls()
        if not isinstance(data, Mapping):
            return config
        config.enabled = data.get("enabled", True) is not False
        config.settings = HubSettings.from_dict(data.get("settings"))
        config.holiday = Holiday.from_dict(data.get("holiday"))
        excluded = data.get("excluded_areas")
        if isinstance(excluded, list):
            for area_id in excluded:
                if isinstance(area_id, str) and area_id and area_id not in config.excluded_areas:
                    config.excluded_areas.append(area_id)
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

    def save_room(
        self,
        data: Mapping[str, Any],
        new_id: str,
        transform: Callable[[Room], Room] | None = None,
    ) -> tuple[Room, bool]:
        """Create (no / empty ``id``) or update a room; returns (room, created).

        ``transform`` adjusts the parsed room before it is checked and stored (a room that
        follows its area takes its devices from it). Raises ``KeyError`` for an unknown id and
        ``HubValidationError`` for bad input.
        """
        room_id = data.get("id")
        existing: Room | None = None
        if room_id:
            if not isinstance(room_id, str) or (existing := self.room(room_id)) is None:
                raise KeyError(room_id)
        elif len(self.rooms) >= MAX_ROOMS:
            raise HubValidationError("rooms", f"at most {MAX_ROOMS} rooms")
        room = Room.parse(data, existing.id if existing else new_id, existing)
        if transform is not None:
            room = transform(room)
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
