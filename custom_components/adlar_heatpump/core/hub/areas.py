"""Rooms from Home Assistant areas (new in 0.9.0, no TypeScript original).

:func:`area_snapshot` groups registry entities (resolved by the caller: entity area, else its
device's area) into each area's radiator valves (TRVs), temperature sensors, window sensors and
valve position entities in one pass. :func:`sync_rooms` turns the snapshot into hub rooms:

* an area with at least one TRV, not excluded ("Don't manage") and without a room linked to it
  (any room with that ``area_id``) gets a new room that follows the area (``follow_area``);
* a room that follows its area gets the area's devices again; its temperature sensor is kept
  while it is still in the area. It is renamed with the area only while its name still equals
  the area name seen at the last sync (``Room.area_name``), so a name the user chose is kept.
  Temperatures, mode, schedule, weight, compensation and presence are never touched;
* a room that follows its area is removed when the area is gone, excluded or has no TRVs left;
* rooms that do not follow an area are never changed, and their TRVs are never added to a
  room that does (one controller per valve).

TRV candidates: climate entities that are enabled, not this integration's (the caller marks
them ``own``), not of a platform that controls TRVs itself (RoomMind / Better Thermostat) or
on a device that has such a climate entity, and not otherwise known to be controlled by one
(``AreaEntity.conflict``). Room ids for new rooms come from the caller (no randomness here).

Only climate entities that look like a radiator valve are TRVs (0.9.1, :func:`looks_like_trv`;
before, every climate entity was, and a wall thermostat such as a Nest got the hub's setpoints):

* never: a known wall-thermostat / HVAC platform (:data:`NON_TRV_PLATFORMS`: Nest, ecobee,
  Honeywell, ...) or an entity with a cooling / fan / dry HVAC mode (a TRV only heats);
* yes: it reports a valve opening (attribute or same-device valve entity, ``valve_hint``), or
  its device model / name or entity id / name contains a TRV word (:data:`TRV_NAME_HINTS`:
  ``TRV``, radiator, valve, ...), or its platform is a Zigbee / Z-Wave / Homematic bridge
  (:data:`TRV_PLATFORMS`) where climate entities are almost always radiator valves;
* otherwise not. tado and Netatmo climate entities are zones / rooms that may be a wall
  thermostat, and cloud platforms such as Tuya also expose wall thermostats and heaters, so
  they are not TRVs by platform (only by valve or name). Hand-picked TRVs of rooms that do
  not follow an area are never filtered.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from .model import MAX_NAME_LENGTH, MAX_ROOMS, Room, valid_entity_id

TEMPERATURE_CLASS = "temperature"
WINDOW_CLASSES = frozenset({"window", "door", "opening"})

# wall thermostats / HVAC controllers: never a radiator valve
NON_TRV_PLATFORMS = frozenset(
    {
        "nest",
        "ecobee",
        "honeywell",
        "lyric",
        "venstar",
        "radiotherm",
        "nexia",
        "sensibo",
        "generic_thermostat",
    }
)
# Zigbee / Z-Wave / Homematic bridges: their climate entities are (almost) always TRVs
TRV_PLATFORMS = frozenset(
    {"zha", "mqtt", "zwave_js", "deconz", "homematicip_cloud", "homematic", "fritzbox"}
)
# words in a device model / name or entity id / name that mark a radiator valve
TRV_NAME_HINTS = (
    "trv",
    "radiator",
    "radiateur",
    "heizkörper",
    "heizkoerper",
    "thermostatkopf",
    "valve",
    "vanne",
    "radiatorkraan",
)
# HVAC modes a radiator valve never has
NON_TRV_MODES = frozenset({"cool", "heat_cool", "dry", "fan_only"})


@dataclass(slots=True, frozen=True)
class AreaEntity:
    """A registry entity with its resolved area (entity area, else its device's area)."""

    entity_id: str
    area_id: str | None
    platform: str
    device_id: str | None = None
    device_class: str | None = None
    disabled: bool = False
    own: bool = False
    conflict: bool = False
    # climate entities only (filled by the caller): reports a valve opening (attribute or
    # same-device valve entity), device model / name and entity name texts, HVAC modes
    valve_hint: bool = False
    names: tuple[str, ...] = ()
    hvac_modes: tuple[str, ...] = ()

    @property
    def domain(self) -> str:
        """Entity domain (the part before the dot)."""
        return self.entity_id.split(".", 1)[0]


def looks_like_trv(entity: AreaEntity) -> bool:
    """Whether a climate entity looks like a radiator valve (rules in the module docstring)."""
    if entity.platform in NON_TRV_PLATFORMS:
        return False
    if any(mode in NON_TRV_MODES for mode in entity.hvac_modes):
        return False
    if entity.valve_hint:
        return True
    text = " ".join((entity.entity_id, *entity.names)).casefold()
    if any(hint in text for hint in TRV_NAME_HINTS):
        return True
    return entity.platform in TRV_PLATFORMS


@dataclass(slots=True)
class AreaDevices:
    """What one area provides: TRVs, temperature / window sensors (all sorted), valve entities."""

    area_id: str
    name: str
    trvs: list[str] = field(default_factory=list)
    temperature_sensors: list[str] = field(default_factory=list)
    window_sensors: list[str] = field(default_factory=list)
    valve_entities: dict[str, str] = field(default_factory=dict)

    def suggestion(self) -> dict[str, object]:
        """Return the ``area/suggest`` websocket result."""
        return {
            "trvs": list(self.trvs),
            "temperature_sensors": list(self.temperature_sensors),
            "window_sensors": list(self.window_sensors),
            "valve_entities": dict(self.valve_entities),
        }


def area_snapshot(
    entities: Iterable[AreaEntity],
    area_names: Mapping[str, str],
    conflict_platforms: Collection[str],
    valve_for: Callable[[str], str | None],
) -> dict[str, AreaDevices]:
    """Devices of every area in ``area_names`` (areas without devices included, empty).

    ``valve_for`` returns the valve position entity of a TRV (or None).
    """
    snapshot = {
        area_id: AreaDevices(area_id, name.strip() or area_id)
        for area_id, name in area_names.items()
    }
    candidates = [
        entity
        for entity in entities
        if not entity.disabled
        and not entity.own
        and entity.area_id in snapshot
        and valid_entity_id(entity.entity_id)
    ]
    conflict_devices = {
        entity.device_id
        for entity in candidates
        if entity.domain == "climate"
        and entity.platform in conflict_platforms
        and entity.device_id is not None
    }
    climate_devices: dict[str, set[str]] = {}
    for entity in candidates:
        if entity.domain != "climate" or entity.area_id is None:
            continue
        if entity.device_id is not None:
            climate_devices.setdefault(entity.area_id, set()).add(entity.device_id)
        if (
            entity.platform in conflict_platforms
            or entity.conflict
            or (entity.device_id is not None and entity.device_id in conflict_devices)
            or not looks_like_trv(entity)
        ):
            continue
        snapshot[entity.area_id].trvs.append(entity.entity_id)
    for entity in candidates:
        if entity.area_id is None:
            continue
        area = snapshot[entity.area_id]
        if entity.domain == "sensor" and entity.device_class == TEMPERATURE_CLASS:
            if entity.device_id not in climate_devices.get(entity.area_id, set()):
                area.temperature_sensors.append(entity.entity_id)
        elif entity.domain == "binary_sensor" and entity.device_class in WINDOW_CLASSES:
            area.window_sensors.append(entity.entity_id)
    for area in snapshot.values():
        area.trvs.sort()
        area.temperature_sensors.sort()
        area.window_sensors.sort()
        for trv in area.trvs:
            valve = valve_for(trv)
            if (
                valve is not None
                and valid_entity_id(valve)
                and valve.split(".", 1)[0] in ("number", "sensor")
            ):
                area.valve_entities[trv] = valve
    return snapshot


def _room_name(area: AreaDevices) -> str:
    return _fit_name(area.name, area.area_id)


def _fit_name(name: str, area_id: str) -> str:
    """Area name as a room name (stripped, cut to ``MAX_NAME_LENGTH``)."""
    return name.strip()[:MAX_NAME_LENGTH].strip() or area_id[:MAX_NAME_LENGTH]


def apply_area(room: Room, area: AreaDevices, taken: Collection[str] = ()) -> Room:
    """Return ``room`` with the devices of ``area`` (TRVs in ``taken`` left out).

    The temperature sensor is kept while it is still in the area, else the first one of the
    area, else none (TRV average). The room is renamed only while its name equals the area name
    of the previous sync; ``area_name`` is updated.
    """
    trvs = [trv for trv in area.trvs if trv not in taken]
    sensor = room.temperature_sensor
    if sensor not in area.temperature_sensors:
        sensor = area.temperature_sensors[0] if area.temperature_sensors else None
    name = room.name
    if room.area_name is not None and room.name in (
        room.area_name,
        _fit_name(room.area_name, area.area_id),
    ):
        name = _room_name(area)
    return replace(
        room,
        name=name,
        trvs=trvs,
        temperature_sensor=sensor,
        window_sensors=list(area.window_sensors),
        valve_entities={trv: valve for trv, valve in area.valve_entities.items() if trv in trvs},
        area_name=area.name,
    )


@dataclass(slots=True)
class AreaSyncResult:
    """Outcome of :func:`sync_rooms` (room ids; ``skipped`` are area ids over ``MAX_ROOMS``)."""

    rooms: list[Room]
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """Whether the room list differs from the input."""
        return bool(self.created or self.updated or self.removed)


def sync_rooms(
    rooms: Sequence[Room],
    snapshot: Mapping[str, AreaDevices],
    excluded: Collection[str],
    new_id: Callable[[], str],
) -> AreaSyncResult:
    """Create, update and remove area-following rooms (rules in the module docstring)."""
    taken: set[str] = {trv for room in rooms if not room.follow_area for trv in room.trvs}
    result = AreaSyncResult(rooms=[])
    for room in rooms:
        if not room.follow_area:
            result.rooms.append(room)
            continue
        area = snapshot.get(room.area_id) if room.area_id is not None else None
        updated = (
            apply_area(room, area, taken)
            if area is not None and room.area_id not in excluded
            else None
        )
        if updated is None or not updated.trvs:
            result.removed.append(room.id)
            continue
        taken.update(updated.trvs)
        result.rooms.append(updated)
        if updated != room:
            result.updated.append(room.id)
    linked = {room.area_id for room in result.rooms if room.area_id is not None}
    for area in sorted(snapshot.values(), key=lambda a: (a.name.casefold(), a.area_id)):
        if area.area_id in excluded or area.area_id in linked:
            continue
        if not any(trv not in taken for trv in area.trvs):
            continue
        if len(result.rooms) >= MAX_ROOMS:
            result.skipped.append(area.area_id)
            continue
        room = apply_area(
            Room(
                id=new_id(),
                name=_room_name(area),
                area_id=area.area_id,
                follow_area=True,
                auto_created=True,
            ),
            area,
            taken,
        )
        taken.update(room.trvs)
        linked.add(area.area_id)
        result.rooms.append(room)
        result.created.append(room.id)
    return result
