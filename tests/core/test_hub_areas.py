"""Unit tests of rooms from Home Assistant areas (core/hub/areas.py, 0.9.0)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.hub.areas import (
    AreaDevices,
    AreaEntity,
    apply_area,
    area_snapshot,
    looks_like_trv,
    sync_rooms,
)
from custom_components.adlar_heatpump.core.hub.model import (
    MAX_ROOMS,
    HubConfig,
    HubSettings,
    HubValidationError,
    Room,
    migrate_stored,
)
from custom_components.adlar_heatpump.core.hub.schedule import Schedule

CONFLICT = ("better_thermostat", "roommind")


def _ids(prefix: str = "new") -> Callable[[], str]:
    counter = iter(range(1, 1000))
    return lambda: f"{prefix}{next(counter)}"


def _area(
    area_id: str,
    name: str,
    trvs: list[str],
    *,
    sensors: list[str] | None = None,
    windows: list[str] | None = None,
    valves: dict[str, str] | None = None,
) -> AreaDevices:
    return AreaDevices(area_id, name, trvs, sensors or [], windows or [], valves or {})


def _follow(room_id: str, area_id: str, name: str, trvs: list[str], **extra: Any) -> Room:
    room = Room(
        id=room_id,
        name=name,
        area_id=area_id,
        trvs=trvs,
        follow_area=True,
        auto_created=True,
        area_name=name,
    )
    return replace(room, **extra)


# ------------------------------------------------------------------ snapshot


def test_snapshot_groups_devices_per_area() -> None:
    """TRVs, temperature / window sensors and valves per area; TRV-device sensors skipped."""
    entities = [
        AreaEntity("climate.living_trv", "living", "zha", device_id="d1"),
        AreaEntity("sensor.living_trv_temp", "living", "zha", "d1", "temperature"),
        AreaEntity("sensor.living_temp", "living", "mqtt", "d2", "temperature"),
        AreaEntity("sensor.living_humidity", "living", "mqtt", "d2", "humidity"),
        AreaEntity("binary_sensor.living_window", "living", "zha", "d3", "window"),
        AreaEntity("binary_sensor.living_motion", "living", "zha", "d3", "motion"),
        AreaEntity("climate.bed_trv", "bedroom", "zha", device_id="d4"),
        AreaEntity("climate.nowhere", None, "zha", device_id="d5"),
        AreaEntity("climate.unknown_area", "garage", "zha", device_id="d6"),
    ]
    valves = {"climate.living_trv": "sensor.living_trv_valve", "climate.bed_trv": "light.bad"}
    snapshot = area_snapshot(
        entities,
        {"living": "Living room", "bedroom": "Bedroom", "empty": "Attic"},
        CONFLICT,
        valves.get,
    )
    assert set(snapshot) == {"living", "bedroom", "empty"}
    living = snapshot["living"]
    assert living.name == "Living room"
    assert living.trvs == ["climate.living_trv"]
    assert living.temperature_sensors == ["sensor.living_temp"]
    assert living.window_sensors == ["binary_sensor.living_window"]
    assert living.valve_entities == {"climate.living_trv": "sensor.living_trv_valve"}
    assert snapshot["bedroom"].valve_entities == {}  # not a number / sensor entity
    assert snapshot["empty"].suggestion() == {
        "trvs": [],
        "temperature_sensors": [],
        "window_sensors": [],
        "valve_entities": {},
    }


def test_snapshot_skips_disabled_own_and_conflicting_climates() -> None:
    """Disabled, own, RoomMind / Better Thermostat (and their devices) and conflicts are skipped."""
    entities = [
        AreaEntity("climate.ok", "a", "zha", device_id="d1"),
        AreaEntity("climate.disabled", "a", "zha", device_id="d2", disabled=True),
        AreaEntity("climate.room_thermostat", "a", "adlar_heatpump", device_id="d3", own=True),
        AreaEntity("climate.bt_wrapper", "a", "better_thermostat", device_id="d4"),
        AreaEntity("climate.real_trv_of_bt", "a", "zha", device_id="d4"),
        AreaEntity("climate.roommind", "a", "roommind", device_id="d5"),
        AreaEntity("climate.mentioned", "a", "zha", device_id="d6", conflict=True),
    ]
    snapshot = area_snapshot(entities, {"a": "A"}, CONFLICT, lambda _trv: None)
    assert snapshot["a"].trvs == ["climate.ok"]


def test_only_radiator_valves_are_trvs() -> None:
    """0.9.1: wall thermostats (Nest) are no TRVs; valve / name / bridge platform hints are."""
    heat = ("heat", "off")
    entities = [
        # Nest wall thermostat: heat / off, no valve
        AreaEntity(
            "climate.living_room", "a", "nest", "d1", names=("Living Room",), hvac_modes=heat
        ),
        # a Nest never counts, even with a TRV-like name
        AreaEntity("climate.radiator", "a", "nest", "d2", hvac_modes=heat),
        # unknown platform: only with a valve or a TRV name
        AreaEntity("climate.zone", "a", "tado", "d3", names=("Zone",), hvac_modes=heat),
        AreaEntity("climate.study", "a", "tado", "d4", valve_hint=True, hvac_modes=heat),
        AreaEntity("climate.hall", "a", "tuya", "d5", names=("TRVZB",), hvac_modes=heat),
        AreaEntity("climate.bath", "a", "shelly", "d6", names=("Radiator thermostat",)),
        AreaEntity("climate.kitchen", "a", "tuya", "d7", names=("Wall thermostat",)),
        # Zigbee / Z-Wave bridges: TRVs, unless they can cool (air conditioner)
        AreaEntity("climate.bed", "a", "zha", "d8", hvac_modes=heat),
        AreaEntity("climate.attic", "a", "zwave_js", "d9"),
        AreaEntity("climate.ac", "a", "mqtt", "d10", hvac_modes=("off", "heat", "cool")),
    ]
    snapshot = area_snapshot(entities, {"a": "A"}, CONFLICT, lambda _trv: None)
    assert snapshot["a"].trvs == [
        "climate.attic",
        "climate.bath",
        "climate.bed",
        "climate.hall",
        "climate.study",
    ]
    assert not looks_like_trv(entities[0])
    assert looks_like_trv(AreaEntity("climate.trv_study_thermostat", "a", "tuya"))


# ------------------------------------------------------------------ sync rules


def test_sync_creates_rooms_for_areas_with_trvs() -> None:
    """One room per area with TRVs (sorted by name), following the area, with default temps."""
    snapshot = {
        "living": _area(
            "living",
            "Living",
            ["climate.l1", "climate.l2"],
            sensors=["sensor.l_a", "sensor.l_b"],
            windows=["binary_sensor.lw"],
            valves={"climate.l1": "sensor.l1_valve"},
        ),
        "bed": _area("bed", "Bedroom", ["climate.b1"]),
        "attic": _area("attic", "Attic", []),
    }
    result = sync_rooms([], snapshot, [], _ids())
    assert result.changed and result.created == ["new1", "new2"]
    bed, living = result.rooms
    assert (bed.name, bed.area_id, bed.trvs) == ("Bedroom", "bed", ["climate.b1"])
    assert living.trvs == ["climate.l1", "climate.l2"]
    assert living.temperature_sensor == "sensor.l_a"
    assert living.window_sensors == ["binary_sensor.lw"]
    assert living.valve_entities == {"climate.l1": "sensor.l1_valve"}
    assert living.follow_area and living.auto_created and living.area_name == "Living"
    assert (living.comfort_temp, living.eco_temp, living.mode) == (21.0, 18.0, "comfort")
    # stored rooms parse back unchanged
    config = HubConfig.from_dict({"rooms": [room.to_dict() for room in result.rooms]})
    assert config.rooms == result.rooms
    # a second sync changes nothing
    again = sync_rooms(result.rooms, snapshot, [], _ids("x"))
    assert not again.changed and again.rooms == result.rooms


def test_sync_updates_devices_and_keeps_user_fields() -> None:
    """Devices follow the area; temps, mode, schedule, weight etc. are never touched."""
    schedule = Schedule.parse({"mon": [{"start": "07:00", "end": "09:00"}]})
    room = _follow(
        "r1",
        "living",
        "Living",
        ["climate.l1"],
        temperature_sensor="sensor.l_b",
        window_sensors=["binary_sensor.old"],
        valve_entities={"climate.l1": "sensor.l1_valve"},
        comfort_temp=22.5,
        eco_temp=16.0,
        mode="auto",
        weight=2.0,
        trv_compensation=False,
        schedule=schedule,
        use_presence=False,
    )
    snapshot = {
        "living": _area(
            "living",
            "Living",
            ["climate.l1", "climate.l2"],
            sensors=["sensor.l_a", "sensor.l_b"],
            windows=["binary_sensor.new"],
        )
    }
    result = sync_rooms([room], snapshot, [], _ids())
    assert result.updated == ["r1"] and not result.created and not result.removed
    updated = result.rooms[0]
    assert updated.trvs == ["climate.l1", "climate.l2"]
    assert updated.temperature_sensor == "sensor.l_b"  # still in the area: kept
    assert updated.window_sensors == ["binary_sensor.new"]
    assert updated.valve_entities == {}
    assert (updated.comfort_temp, updated.eco_temp, updated.mode) == (22.5, 16.0, "auto")
    assert updated.weight == 2.0 and not updated.trv_compensation and not updated.use_presence
    assert updated.schedule == schedule

    # the sensor left the area -> first remaining one; none left -> TRV average (None)
    snapshot["living"].temperature_sensors = ["sensor.l_c"]
    assert sync_rooms([updated], snapshot, [], _ids()).rooms[0].temperature_sensor == "sensor.l_c"
    snapshot["living"].temperature_sensors = []
    assert sync_rooms([updated], snapshot, [], _ids()).rooms[0].temperature_sensor is None


def test_sync_renames_only_unrenamed_rooms() -> None:
    """A room follows an area rename only while its name still equals the old area name."""
    snapshot = {"living": _area("living", "Lounge", ["climate.l1"])}
    room = _follow("r1", "living", "Living", ["climate.l1"])
    renamed = sync_rooms([room], snapshot, [], _ids()).rooms[0]
    assert renamed.name == "Lounge" and renamed.area_name == "Lounge"

    custom = replace(room, name="Our living room")
    kept = sync_rooms([custom], snapshot, [], _ids()).rooms[0]
    assert kept.name == "Our living room" and kept.area_name == "Lounge"

    # a room that starts following: area name recorded, no rename
    started = replace(room, area_name=None, name="Front room")
    assert apply_area(started, snapshot["living"]).name == "Front room"


def test_sync_renames_room_of_long_area_name() -> None:
    """A room named after a cut long area name still follows that area's rename."""
    long_name = "L" * 80
    snapshot = {"living": _area("living", long_name, ["climate.l1"])}
    created = sync_rooms([], snapshot, [], _ids()).rooms[0]
    assert created.name == "L" * 64 and created.area_name == long_name

    snapshot["living"].name = "Lounge"
    renamed = sync_rooms([created], snapshot, [], _ids()).rooms[0]
    assert renamed.name == "Lounge" and renamed.area_name == "Lounge"


def test_sync_removes_rooms_of_gone_or_empty_areas() -> None:
    """A following room goes when its area is deleted or has no TRVs; not excluded then."""
    rooms = [
        _follow("r1", "gone", "Gone", ["climate.g1"]),
        _follow("r2", "empty", "Empty", ["climate.e1"]),
        _follow("r3", "living", "Living", ["climate.l1"]),
    ]
    snapshot = {
        "empty": _area("empty", "Empty", []),
        "living": _area("living", "Living", ["climate.l1"]),
    }
    excluded: list[str] = []
    result = sync_rooms(rooms, snapshot, excluded, _ids())
    assert result.removed == ["r1", "r2"]
    assert [room.id for room in result.rooms] == ["r3"]
    assert excluded == []


def test_sync_never_touches_manual_rooms() -> None:
    """Rooms that do not follow an area are never changed or removed."""
    manual = Room(id="m1", name="Mine", area_id="gone", trvs=["climate.x"])
    result = sync_rooms([manual], {}, [], _ids())
    assert result.rooms == [manual] and not result.changed


def test_sync_excluded_areas() -> None:
    """Excluded areas get no room; a following room of an excluded area is removed."""
    snapshot = {
        "living": _area("living", "Living", ["climate.l1"]),
        "bed": _area("bed", "Bedroom", ["climate.b1"]),
    }
    room = _follow("r1", "bed", "Bedroom", ["climate.b1"])
    result = sync_rooms([room], snapshot, ["living", "bed"], _ids())
    assert result.rooms == [] and result.removed == ["r1"] and result.created == []


def test_sync_manual_room_with_area_is_not_duplicated() -> None:
    """A room linked to the area (any room with that area_id) counts as the area's room."""
    manual = Room(id="m1", name="Living", area_id="living", trvs=["climate.l1"])
    snapshot = {"living": _area("living", "Living", ["climate.l1", "climate.l2"])}
    result = sync_rooms([manual], snapshot, [], _ids())
    assert result.rooms == [manual] and not result.changed


def test_sync_does_not_take_trvs_of_manual_rooms() -> None:
    """A TRV used by a manual room is not added to an area room (one controller per valve)."""
    manual = Room(id="m1", name="Mine", area_id=None, trvs=["climate.l1"])
    snapshot = {
        "living": _area("living", "Living", ["climate.l1", "climate.l2"]),
        "hall": _area("hall", "Hall", ["climate.l1"]),
    }
    result = sync_rooms([manual], snapshot, [], _ids())
    assert result.created == ["new1"]  # hall: its only TRV is taken -> no room
    assert result.rooms[1].trvs == ["climate.l2"]

    # a following room loses the TRV once a manual room uses it, and goes when none is left
    follow = _follow("r1", "hall", "Hall", ["climate.l1"])
    removed = sync_rooms([manual, follow], snapshot, ["living"], _ids())
    assert removed.removed == ["r1"]


def test_sync_respects_max_rooms() -> None:
    """At most MAX_ROOMS rooms: extra areas are skipped (warning too_many_rooms)."""
    rooms = [
        Room(id=f"m{i}", name=f"Room {i}", trvs=[f"climate.m{i}"]) for i in range(MAX_ROOMS - 1)
    ]
    snapshot = {
        "a": _area("a", "A", ["climate.a"]),
        "b": _area("b", "B", ["climate.b"]),
    }
    result = sync_rooms(rooms, snapshot, [], _ids())
    assert result.created == ["new1"] and result.skipped == ["b"]
    assert len(result.rooms) == MAX_ROOMS
    assert result.rooms[-1].area_id == "a"


# ------------------------------------------------------------------ model / migration


def test_room_follow_area_validation() -> None:
    """follow_area needs an area; flags are booleans; area_name text or null."""
    room = Room.parse({"name": "Living", "area_id": "living", "follow_area": True}, "r1")
    assert room.follow_area and not room.auto_created and room.area_name is None
    assert room.to_dict()["follow_area"] is True
    with pytest.raises(HubValidationError, match="follow_area"):
        Room.parse({"name": "Living", "follow_area": True}, "r1")
    with pytest.raises(HubValidationError, match="follow_area"):
        Room.parse({"name": "Living", "area_id": "a", "follow_area": "yes"}, "r1")
    with pytest.raises(HubValidationError, match="area_name"):
        Room.parse({"name": "Living", "area_name": 3}, "r1")


def test_settings_auto_rooms_and_excluded_areas() -> None:
    """auto_rooms defaults on; excluded_areas round-trip and are cleaned leniently."""
    assert HubSettings().auto_rooms
    assert not HubSettings().merged({"auto_rooms": False}).auto_rooms
    with pytest.raises(HubValidationError):
        HubSettings().merged({"auto_rooms": 1})
    config = HubConfig.from_dict({"excluded_areas": ["a", "a", "", 3, "b"]})
    assert config.excluded_areas == ["a", "b"]
    assert config.to_dict()["excluded_areas"] == ["a", "b"]
    assert HubConfig.from_dict(config.to_dict()).excluded_areas == ["a", "b"]


def test_migrate_v3_to_v4() -> None:
    """Existing rooms keep their hand-picked devices (follow_area false)."""
    data = {
        "config": {
            "enabled": True,
            "rooms": [{"id": "r1", "name": "Living", "area_id": "living", "trvs": ["climate.a"]}],
            "settings": {},
        },
        "rooms": {"r1": {"learning": {"samples": []}, "accuracy": []}},
    }
    migrated = migrate_stored(3, data)
    assert migrated["config"]["rooms"][0]["follow_area"] is False
    assert migrated["config"]["rooms"][0]["auto_created"] is False
    assert "follow_area" not in data["config"]["rooms"][0]  # input not mutated
    assert migrated["rooms"] == data["rooms"]
    config = HubConfig.from_dict(migrated["config"])
    assert not config.rooms[0].follow_area and config.excluded_areas == []
    assert config.settings.auto_rooms
    assert migrate_stored(4, migrated) == migrated
