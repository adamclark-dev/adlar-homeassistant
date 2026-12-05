"""Integration tests of rooms from Home Assistant areas (0.9.0)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.hub.const import (
    AREA_SYNC_DELAY,
    hub_store_key,
    room_unique_id,
)
from custom_components.adlar_heatpump.hub.manager import HubManager

from ..conftest import DEVICE_ID, FakeTuya, make_entry, setup_entry


def _hub(entry: MockConfigEntry) -> HubManager:
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    return hub


def _mock_trv_services(hass: HomeAssistant) -> None:
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_hvac_mode")


def _entity(
    hass: HomeAssistant,
    domain: str,
    object_id: str,
    area_id: str | None,
    *,
    platform: str = "zha",
    device_class: str | None = None,
    device_id: str | None = None,
) -> str:
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        domain,
        platform,
        f"uid_{object_id}",
        suggested_object_id=object_id,
        original_device_class=device_class,
        device_id=device_id,
    )
    if area_id is not None:
        registry.async_update_entity(entry.entity_id, area_id=area_id)
    if domain == "climate":
        hass.states.async_set(
            entry.entity_id,
            "heat",
            {
                "hvac_modes": ["off", "heat"],
                "current_temperature": 20.0,
                "temperature": 20.0,
                "min_temp": 5,
                "max_temp": 30,
                "target_temp_step": 0.5,
            },
        )
    return entry.entity_id


def _area(hass: HomeAssistant, name: str) -> str:
    return ar.async_get(hass).async_create(name).id


def _room_by_area(hub: HubManager, area_id: str) -> Any:
    return next((room for room in hub.config.rooms if room.area_id == area_id), None)


def _room_climate(hass: HomeAssistant, room_id: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(
        "climate", DOMAIN, room_unique_id(DEVICE_ID, room_id, "climate")
    )


async def _resync(hass: HomeAssistant) -> None:
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=AREA_SYNC_DELAY + 1))
    await hass.async_block_till_done()


async def test_rooms_created_from_areas_on_start(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Every area with a TRV becomes a room that follows the area, with its entities."""
    living = _area(hass, "Living room")
    bedroom = _area(hass, "Bedroom")
    attic = _area(hass, "Attic")
    trv = _entity(hass, "climate", "living_trv", living)
    sensor = _entity(hass, "sensor", "living_temp", living, device_class="temperature")
    window = _entity(hass, "binary_sensor", "living_window", living, device_class="window")
    _entity(hass, "sensor", "attic_temp", attic, device_class="temperature")
    # bedroom TRV through its device's area
    zha = MockConfigEntry(domain="zha")
    zha.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha.entry_id, identifiers={("zha", "bed_trv")}
    )
    dr.async_get(hass).async_update_device(device.id, area_id=bedroom)
    bed_trv = _entity(hass, "climate", "bed_trv", None, device_id=device.id)
    _mock_trv_services(hass)

    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)

    assert [room.name for room in hub.config.rooms] == ["Bedroom", "Living room"]
    room = _room_by_area(hub, living)
    assert room.follow_area and room.auto_created
    assert room.trvs == [trv]
    assert room.temperature_sensor == sensor
    assert room.window_sensors == [window]
    assert _room_by_area(hub, bedroom).trvs == [bed_trv]
    assert _room_by_area(hub, attic) is None
    assert _room_climate(hass, room.id) is not None
    areas = {area["area_id"]: area for area in hub.status()["areas"]}
    assert set(areas) == {living, bedroom}
    assert areas[living] == {
        "area_id": living,
        "name": "Living room",
        "trv_count": 1,
        "room_id": room.id,
        "excluded": False,
    }


async def test_registry_update_resyncs_debounced(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """A registry change resyncs after the debounce: new TRV added, emptied area's room removed."""
    living = _area(hass, "Living")
    bedroom = _area(hass, "Bedroom")
    _entity(hass, "climate", "living_trv", living)
    bed_trv = _entity(hass, "climate", "bed_trv", bedroom)
    _mock_trv_services(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)
    await _resync(hass)
    bed_room = _room_by_area(hub, bedroom)
    assert bed_room is not None
    version = hub.config_version

    second = _entity(hass, "climate", "living_trv_2", living)
    await hass.async_block_till_done()
    assert len(_room_by_area(hub, living).trvs) == 1  # debounced, not yet
    await _resync(hass)
    assert _room_by_area(hub, living).trvs == ["climate.living_trv", second]
    assert hub.config_version > version

    er.async_get(hass).async_update_entity(bed_trv, area_id=None)
    await _resync(hass)
    assert _room_by_area(hub, bedroom) is None
    assert _room_climate(hass, bed_room.id) is None
    assert bedroom not in hub.config.excluded_areas


async def test_deleted_area_room_is_excluded(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Deleting an area room marks the area Don't manage; it is not recreated."""
    living = _area(hass, "Living")
    _entity(hass, "climate", "living_trv", living)
    _mock_trv_services(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)
    room = _room_by_area(hub, living)

    await hub.async_delete_room(room.id)
    assert hub.config.excluded_areas == [living]
    await hub.async_sync_areas()
    assert hub.config.rooms == []
    assert hub.status()["areas"][0]["excluded"] is True

    # still excluded after a reload
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _hub(entry).config.rooms == []


async def test_follow_area_room_of_excluded_area_is_kept(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """A room saved to follow a Don't manage area manages the area again (sync keeps it)."""
    living = _area(hass, "Living")
    trv = _entity(hass, "climate", "living_trv", living)
    _mock_trv_services(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)
    await hub.async_delete_room(_room_by_area(hub, living).id)
    assert hub.config.excluded_areas == [living]

    room = await hub.async_save_room({"name": "Lounge", "area_id": living, "follow_area": True})
    assert room.trvs == [trv]
    assert hub.config.excluded_areas == []
    await hub.async_sync_areas()
    assert [r.id for r in hub.config.rooms] == [room.id]


async def test_stop_cancels_pending_area_sync(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """A debounced area sync pending at unload is cancelled (no sync after stop)."""
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)
    await _resync(hass)
    living = _area(hass, "Living")
    _entity(hass, "climate", "living_trv", living)
    await hass.async_block_till_done()
    assert hub._area_unsub is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hub._area_unsub is None
    await _resync(hass)
    assert hub.config.rooms == []


async def test_auto_rooms_off_creates_nothing(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_storage: dict[str, Any]
) -> None:
    """With auto_rooms off nothing is created; switching it on syncs."""
    entry = make_entry("aurora")
    hass_storage[hub_store_key(entry.entry_id)] = {
        "version": 4,
        "minor_version": 1,
        "key": hub_store_key(entry.entry_id),
        "data": {"config": {"enabled": True, "rooms": [], "settings": {"auto_rooms": False}}},
    }
    living = _area(hass, "Living")
    _entity(hass, "climate", "living_trv", living)
    _mock_trv_services(hass)
    await setup_entry(hass, entry)
    hub = _hub(entry)
    await _resync(hass)
    assert hub.config.rooms == []
    assert hub.status()["areas"][0]["room_id"] is None

    await hub.async_save_settings({"auto_rooms": True})
    assert _room_by_area(hub, living) is not None


async def test_store_migration_v3_to_v4(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_storage: dict[str, Any]
) -> None:
    """Existing rooms keep their devices (follow_area false); their area gets no duplicate."""
    living = _area(hass, "Living")
    trv = _entity(hass, "climate", "living_trv", living)
    _entity(hass, "climate", "living_trv_2", living)
    entry = make_entry("aurora")
    key = hub_store_key(entry.entry_id)
    hass_storage[key] = {
        "version": 3,
        "minor_version": 1,
        "key": key,
        "data": {
            "config": {
                "enabled": True,
                "rooms": [{"id": "r1", "name": "Lounge", "area_id": living, "trvs": [trv]}],
                "settings": {},
                "holiday": {"enabled": False, "until": None},
            },
            "flow": {"heat_off_by_hub": False},
            "rooms": {"r1": {"learning": {"samples": []}, "accuracy": []}},
        },
    }
    _mock_trv_services(hass)
    await setup_entry(hass, entry)
    hub = _hub(entry)
    assert [room.id for room in hub.config.rooms] == ["r1"]
    room = hub.room("r1")
    assert room is not None and not room.follow_area and room.trvs == [trv]
    await hub.async_stop()
    stored = hass_storage[key]
    assert stored["version"] == 5
    assert stored["data"]["config"]["rooms"][0]["follow_area"] is False
    assert stored["data"]["config"]["excluded_areas"] == []


async def test_websocket_areas(hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client) -> None:
    """areas/sync, areas/exclude and room/save with follow_area."""
    living = _area(hass, "Living")
    hall = _area(hass, "Hall")
    trv = _entity(hass, "climate", "living_trv", living)
    _mock_trv_services(hass)
    client = await hass_ws_client(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)
    eid = entry.entry_id
    room_id = _room_by_area(hub, living).id

    # exclude -> room deleted; manage again -> recreated
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/areas/exclude",
            "entry_id": eid,
            "area_id": living,
            "excluded": True,
        }
    )
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["config"]["excluded_areas"] == [living]
    assert msg["result"]["config"]["rooms"] == []
    assert _room_climate(hass, room_id) is None
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/areas/exclude",
            "entry_id": eid,
            "area_id": living,
            "excluded": False,
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["config"]["excluded_areas"] == []
    rooms = msg["result"]["config"]["rooms"]
    assert [room["area_id"] for room in rooms] == [living]
    assert rooms[0]["follow_area"] and rooms[0]["auto_created"]

    # sync now: a TRV that appeared in the hall
    hall_trv = _entity(hass, "climate", "hall_trv", hall)
    await client.send_json_auto_id({"type": "adlar_heatpump/hub/areas/sync", "entry_id": eid})
    msg = await client.receive_json()
    assert msg["success"]
    hall_room = _room_by_area(hub, hall)
    assert msg["result"]["created"] == [hall_room.id] and msg["result"]["removed"] == []
    assert hall_room.trvs == [hall_trv]

    # a room switched to its own devices, then back to following the area
    living_room = _room_by_area(hub, living)
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {"id": living_room.id, "follow_area": False, "trvs": []},
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["room"]["trvs"] == [] and not msg["result"]["room"]["follow_area"]
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {"id": living_room.id, "follow_area": True},
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["room"]["trvs"] == [trv] and msg["result"]["room"]["follow_area"]

    # follow_area without an area is rejected
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {"name": "Nowhere", "follow_area": True},
        }
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "invalid_format"

    # auto rooms off -> areas/sync refused
    await hub.async_save_settings({"auto_rooms": False})
    await client.send_json_auto_id({"type": "adlar_heatpump/hub/areas/sync", "entry_id": eid})
    msg = await client.receive_json()
    assert msg["error"]["code"] == "auto_rooms_disabled"


async def test_websocket_areas_need_admin(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client, hass_read_only_access_token: str
) -> None:
    """Read-only users cannot sync or exclude areas."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    for message in (
        {"type": "adlar_heatpump/hub/areas/sync", "entry_id": entry.entry_id},
        {
            "type": "adlar_heatpump/hub/areas/exclude",
            "entry_id": entry.entry_id,
            "area_id": "living",
            "excluded": True,
        },
    ):
        await client.send_json_auto_id(message)
        msg = await client.receive_json()
        assert msg["error"]["code"] == "unauthorized"


async def test_wall_thermostat_is_not_a_trv(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """0.9.1: a Nest thermostat is no TRV; a room that only had one is removed by the sync."""
    from custom_components.adlar_heatpump.core.hub.model import Room

    study = _area(hass, "Study")
    hall = _area(hass, "Hall")
    trv = _entity(hass, "climate", "study_trv", study)
    study_nest = _entity(hass, "climate", "study_nest", study, platform="nest")
    hall_nest = _entity(hass, "climate", "hall_nest", hall, platform="nest")
    # a cloud platform: a TRV only by its device model
    tuya = MockConfigEntry(domain="tuya")
    tuya.add_to_hass(hass)
    kitchen = _area(hass, "Kitchen")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=tuya.entry_id, identifiers={("tuya", "kitchen")}, model="TRVZB"
    )
    dr.async_get(hass).async_update_device(device.id, area_id=kitchen)
    kitchen_trv = _entity(hass, "climate", "kitchen", None, platform="tuya", device_id=device.id)
    _entity(hass, "climate", "kitchen_wall", kitchen, platform="tuya")
    _mock_trv_services(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = _hub(entry)
    assert _room_by_area(hub, study).trvs == [trv]
    assert _room_by_area(hub, hall) is None
    assert _room_by_area(hub, kitchen).trvs == [kitchen_trv]

    # rooms created by 0.9.0 with the thermostat as TRV
    study_room = _room_by_area(hub, study)
    hub.config.rooms[hub.config.rooms.index(study_room)] = Room(
        id=study_room.id,
        name="Study",
        area_id=study,
        trvs=[study_nest, trv],
        follow_area=True,
        auto_created=True,
        area_name="Study",
    )
    hub.config.rooms.append(
        Room(
            id="hall_room",
            name="Hall",
            area_id=hall,
            trvs=[hall_nest],
            follow_area=True,
            auto_created=True,
            area_name="Hall",
        )
    )
    result = await hub.async_sync_areas()
    assert result is not None
    assert result.removed == ["hall_room"]
    assert _room_by_area(hub, study).trvs == [trv]
    assert _room_by_area(hub, hall) is None
