"""Integration tests of the heating hub schedules, presence, holiday and overrides (0.7.0)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.hub.const import hub_store_key, room_unique_id
from custom_components.adlar_heatpump.hub.manager import HubManager

from ..conftest import DEVICE_ID, FakeTuya, make_entry, setup_entry

TRV = "climate.living_trv"
SENSOR = "sensor.living_temperature"
PERSON = "person.anna"
ALL_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _trv(hass: HomeAssistant, current: float = 20.0) -> None:
    hass.states.async_set(
        TRV,
        "heat",
        {
            "hvac_modes": ["off", "heat"],
            "current_temperature": current,
            "temperature": 20.0,
            "min_temp": 5,
            "max_temp": 30,
            "target_temp_step": 0.5,
            "friendly_name": "Living TRV",
        },
    )


def _sensor(hass: HomeAssistant, value: float) -> None:
    hass.states.async_set(SENSOR, str(value), {ATTR_UNIT_OF_MEASUREMENT: "°C"})


def _hub(entry: MockConfigEntry) -> HubManager:
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    return hub


def _climate(hass: HomeAssistant, room_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        "climate", DOMAIN, room_unique_id(DEVICE_ID, room_id, "climate")
    )
    assert entity_id is not None
    return entity_id


def _house(hass: HomeAssistant, platform: str, key: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}")


async def _setup(hass: HomeAssistant) -> tuple[MockConfigEntry, HubManager]:
    _trv(hass)
    _sensor(hass, 20.0)
    await hass.config.async_set_time_zone("Europe/London")
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    # no climate service mocks: they would replace the room climate entities' services too
    # (the fake TRV is a bare state; the hub logs and skips its failed writes)
    return entry, _hub(entry)


async def _room(hub: HubManager, **extra: Any) -> str:
    room = await hub.async_save_room(
        {
            "name": "Living room",
            "trvs": [TRV],
            "temperature_sensor": SENSOR,
            "comfort_temp": 21,
            "eco_temp": 17,
            **extra,
        }
    )
    return room.id


def _schedule(start: str, end: str) -> dict[str, list[dict[str, str]]]:
    return {day: [{"start": start, "end": end}] for day in ALL_DAYS}


async def test_store_migration_v1_to_v2(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_storage: dict[str, Any]
) -> None:
    """A v1 hub keeps its rooms and manual modes; schedules start empty."""
    entry = make_entry("aurora")
    hass_storage[hub_store_key(entry.entry_id)] = {
        "version": 1,
        "minor_version": 1,
        "key": hub_store_key(entry.entry_id),
        "data": {
            "config": {
                "enabled": True,
                "rooms": [{"id": "r1", "name": "Living", "mode": "eco", "trvs": [TRV]}],
                "settings": {"min_run_min": 30},
            },
            "flow": {"heat_off_by_hub": False},
            "rooms": {"r1": {"boost_until_ms": 0, "last_on_mode": "eco"}},
        },
    }
    _trv(hass)
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    room = hub.room("r1")
    assert room is not None and room.mode == "eco" and room.schedule.empty and room.use_presence
    assert hub.settings.min_run_min == 30 and not hub.config.holiday.enabled
    assert hub.runtime("r1").last_manual_mode == "eco"
    await hub.async_stop()
    assert hass_storage[hub_store_key(entry.entry_id)]["version"] == 7


async def test_auto_mode_follows_schedule(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """An auto room uses comfort inside a period, eco outside, and re-evaluates at the change."""
    freezer.move_to(datetime(2026, 12, 2, 8, 0, tzinfo=UTC))  # Wednesday 08:00 GMT
    _entry, hub = await _setup(hass)
    room_id = await _room(hub, mode="auto", schedule=_schedule("07:00", "09:00"))
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "comfort" and room["target"] == 21.0
    assert room["scheduled_mode"] == "comfort"
    assert room["next_change"] == {"at": "2026-12-02T09:00:00+00:00", "mode": "eco"}
    assert room["override"] is None and room["use_presence"] is True
    climate = hass.states.get(_climate(hass, room_id))
    assert climate is not None and climate.state == "auto"
    assert climate.attributes["preset_mode"] == "comfort"
    assert climate.attributes["next_change"] == "2026-12-02T09:00:00+00:00"

    freezer.move_to(datetime(2026, 12, 2, 9, 0, 1, tzinfo=UTC))
    await hub.async_evaluate()
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "eco" and room["target"] == 17.0
    assert room["next_change"]["at"] == "2026-12-03T07:00:00+00:00"


async def test_climate_modes_and_set_temperature_override(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """Climate auto / heat / off; set_temperature creates an override (default duration)."""
    freezer.move_to(datetime(2026, 12, 2, 8, 0, tzinfo=UTC))
    _entry, hub = await _setup(hass)
    room_id = await _room(hub, mode="eco", schedule=_schedule("07:00", "09:00"))
    climate = _climate(hass, room_id)

    async def call(service: str, **data: Any) -> None:
        await hass.services.async_call(
            "climate", service, {"entity_id": climate, **data}, blocking=True
        )

    await call("set_hvac_mode", hvac_mode="auto")
    assert hub.room(room_id).mode == "auto"  # type: ignore[union-attr]
    await call("set_hvac_mode", hvac_mode="heat")
    assert hub.room(room_id).mode == "eco"  # type: ignore[union-attr]  # last manual mode
    await call("set_hvac_mode", hvac_mode="off")
    assert hass.states.get(climate).state == "off"  # type: ignore[union-attr]
    await call("turn_on")
    assert hub.room(room_id).mode == "eco"  # type: ignore[union-attr]
    await call("set_hvac_mode", hvac_mode="auto")

    version = hub.config_version
    await call("set_temperature", temperature=22.5)
    room = hub.status()["rooms"][0]
    # default "next_change": until the schedule's next change (09:00)
    assert room["override"] == {
        "target": 22.5,
        "mode": None,
        "until": "2026-12-02T09:00:00+00:00",
    }
    assert room["effective_mode"] == "override" and room["target"] == 22.5
    assert hub.config_version == version  # an override is runtime state, not configuration
    state = hass.states.get(climate)
    assert state is not None and state.attributes["temperature"] == 22.5
    assert state.attributes["override_until"] == "2026-12-02T09:00:00+00:00"
    assert state.attributes["effective_mode"] == "override"

    freezer.move_to(datetime(2026, 12, 2, 9, 0, 1, tzinfo=UTC))
    await hub.async_evaluate()
    room = hub.status()["rooms"][0]
    assert room["override"] is None and room["effective_mode"] == "eco"

    # choosing a preset is a manual mode change that ends an override
    await hub.async_set_override(room_id, target=20.0, duration="permanent")
    await call("set_preset_mode", preset_mode="comfort")
    room = hub.status()["rooms"][0]
    assert room["override"] is None and room["mode"] == "comfort"


async def test_presence_away_and_someone_home_sensor(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """Rooms following presence drop to the away temperature after the delay."""
    freezer.move_to(datetime(2026, 12, 2, 8, 0, tzinfo=UTC))
    hass.states.async_set(PERSON, "home")
    _entry, hub = await _setup(hass)
    room_id = await _room(hub)
    other = await hub.async_save_room({"name": "Office", "use_presence": False})
    assert _house(hass, "binary_sensor", "hub_someone_home") is None
    assert hub.status()["presence"] == {"configured": False, "home": True, "away_since": None}

    await hub.async_save_settings({"presence_entities": [PERSON], "away_delay_min": 15})
    await hass.async_block_till_done()
    home_sensor = _house(hass, "binary_sensor", "hub_someone_home")
    assert home_sensor is not None
    assert hass.states.get(home_sensor).state == STATE_ON  # type: ignore[union-attr]

    hass.states.async_set(PERSON, "not_home")
    await hub.async_evaluate()
    assert hub.status()["presence"]["home"] is True  # delay not over
    freezer.tick(timedelta(minutes=15))
    await hub.async_evaluate()
    await hass.async_block_till_done()
    status = hub.status()
    assert status["presence"] == {
        "configured": True,
        "home": False,
        "away_since": "2026-12-02T08:00:00+00:00",
    }
    rooms = {room["id"]: room for room in status["rooms"]}
    assert rooms[room_id]["effective_mode"] == "away" and rooms[room_id]["target"] == 16.0
    assert rooms[other.id]["effective_mode"] == "comfort"
    assert hass.states.get(home_sensor).state == STATE_OFF  # type: ignore[union-attr]

    # unavailable counts as home (fail safe)
    hass.states.async_set(PERSON, "unavailable")
    await hub.async_evaluate()
    assert hub.status()["presence"]["home"] is True

    await hub.async_save_settings({"presence_entities": []})
    await hass.async_block_till_done()
    assert _house(hass, "binary_sensor", "hub_someone_home") is None


async def test_holiday_switch_and_expiry(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """The holiday switch puts every room at the holiday temperature; an end time ends it."""
    freezer.move_to(datetime(2026, 12, 2, 8, 0, tzinfo=UTC))
    _entry, hub = await _setup(hass)
    await _room(hub)
    switch = _house(hass, "switch", "hub_holiday")
    assert switch is not None
    version = hub.config_version
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    assert hub.config.holiday.enabled and hub.config.holiday.until is None
    assert hub.config_version > version
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "holiday" and room["target"] == 12.0
    assert hub.status()["holiday"] == {"enabled": True, "until": None}

    await hub.async_set_holiday(True, "2026-12-02T10:00:00+00:00")
    freezer.move_to(datetime(2026, 12, 2, 10, 0, 1, tzinfo=UTC))
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert not hub.config.holiday.enabled
    assert hub.status()["rooms"][0]["effective_mode"] == "comfort"
    assert hass.states.get(switch).state == STATE_OFF  # type: ignore[union-attr]


async def test_actions(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """hub_set_override / hub_clear_override (room climates) and hub_set_holiday."""
    freezer.move_to(datetime(2026, 12, 2, 8, 0, tzinfo=UTC))
    _entry, hub = await _setup(hass)
    room_id = await _room(hub)
    climate = _climate(hass, room_id)

    await hass.services.async_call(
        DOMAIN,
        "hub_set_override",
        {"entity_id": climate, "mode": "eco", "duration": "2h"},
        blocking=True,
    )
    room = hub.status()["rooms"][0]
    assert room["override"] == {
        "target": None,
        "mode": "eco",
        "until": "2026-12-02T10:00:00+00:00",
    }
    assert room["target"] == 17.0

    await hass.services.async_call(
        DOMAIN, "hub_clear_override", {"entity_id": climate}, blocking=True
    )
    assert hub.status()["rooms"][0]["override"] is None

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "hub_set_override", {"entity_id": climate}, blocking=True
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "hub_set_override",
            {"entity_id": TRV, "temperature": 20},
            blocking=True,
        )

    await hass.services.async_call(
        DOMAIN,
        "hub_set_holiday",
        {"enabled": True, "until": "2026-12-24T18:00:00+00:00"},
        blocking=True,
    )
    assert hub.config.holiday.to_dict() == {
        "enabled": True,
        "until": "2026-12-24T18:00:00+00:00",
    }
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "hub_set_holiday",
            {"enabled": True, "until": "2020-01-01T00:00:00+00:00"},
            blocking=True,
        )
    await hass.services.async_call(DOMAIN, "hub_set_holiday", {"enabled": False}, blocking=True)
    assert not hub.config.holiday.enabled


async def test_websocket_override_holiday_and_settings(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client, freezer: FrozenDateTimeFactory
) -> None:
    """room/override, holiday/set, the new room fields / settings and status additions."""
    client = await hass_ws_client(hass)  # authenticate before the clock moves
    freezer.move_to(datetime(2026, 12, 2, 8, 0, tzinfo=UTC))
    entry, hub = await _setup(hass)
    eid = entry.entry_id

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {
                "name": "Living",
                "trvs": [TRV],
                "mode": "auto",
                "use_presence": False,
                "schedule": {"mon": [{"start": "17:00", "end": "22:00"}]},
            },
        }
    )
    msg = await client.receive_json()
    room = msg["result"]["room"]
    assert room["mode"] == "auto" and room["use_presence"] is False
    assert room["schedule"]["mon"] == [{"start": "17:00", "end": "22:00"}]
    assert room["schedule"]["sun"] == []

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {"id": room["id"], "schedule": {"mon": [{"start": "22:00", "end": "17:00"}]}},
        }
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "invalid_format"
    assert msg["error"]["message"].startswith("schedule.mon")

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/settings/save",
            "entry_id": eid,
            "settings": {
                "away_temp": 15.5,
                "away_delay_min": 5,
                "presence_entities": [PERSON],
                "holiday_temp": 11,
                "override_default": "4h",
            },
        }
    )
    msg = await client.receive_json()
    settings = msg["result"]["config"]["settings"]
    assert settings["presence_entities"] == [PERSON] and settings["override_default"] == "4h"
    assert msg["result"]["config"]["holiday"] == {"enabled": False, "until": None}

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/override",
            "entry_id": eid,
            "room_id": room["id"],
            "target": 23,
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["room"]["id"] == room["id"]
    override = hub.status()["rooms"][0]["override"]
    assert override == {"target": 23.0, "mode": None, "until": "2026-12-02T12:00:00+00:00"}

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/override", "entry_id": eid, "room_id": room["id"]}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "invalid_format"
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/override",
            "entry_id": eid,
            "room_id": "nope",
            "clear": True,
        }
    )
    assert (await client.receive_json())["error"]["code"] == "not_found"
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/override",
            "entry_id": eid,
            "room_id": room["id"],
            "clear": True,
        }
    )
    assert (await client.receive_json())["success"]
    assert hub.status()["rooms"][0]["override"] is None

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/holiday/set",
            "entry_id": eid,
            "enabled": True,
            "until": "2026-12-24T18:00",  # naive = local time (Europe/London, GMT)
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["config"]["holiday"] == {
        "enabled": True,
        "until": "2026-12-24T18:00:00+00:00",
    }
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/holiday/set", "entry_id": eid, "enabled": True, "until": "x"}
    )
    assert (await client.receive_json())["error"]["code"] == "invalid_format"

    status = hub.status()
    assert status["holiday"]["enabled"] is True
    assert status["presence"]["configured"] is True
    assert isinstance(status["config_version"], int) and status["config_version"] > 0


async def test_subscription_closed_on_reload(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client
) -> None:
    """Reloading the entry closes the status subscription (closed event, then an error)."""
    client = await hass_ws_client(hass)
    entry, _ = await _setup(hass)
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/subscribe", "entry_id": entry.entry_id}
    )
    msg = await client.receive_json()
    sub_id = msg["id"]
    assert msg["success"]
    assert "status" in (await client.receive_json())["event"]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    closed = None
    error = None
    for _ in range(5):
        msg = await client.receive_json()
        if msg.get("type") == "event" and "closed" in msg["event"]:
            closed = msg
        elif msg.get("type") == "result":
            error = msg
            break
    assert closed is not None and closed["id"] == sub_id
    assert closed["event"] == {"closed": True, "reason": "hub_stopped"}
    assert error is not None and error["id"] == sub_id and error["error"]["code"] == "hub_stopped"


async def test_removal_restores_heating(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Removing the integration while the hub has heating switched off switches it back on."""
    _trv(hass, current=22.0)
    _sensor(hass, 22.0)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    await hub.async_save_settings(
        {"min_run_min": 0, "min_off_min": 0, "heat_off_when_satisfied": True}
    )
    await _room(hub)
    await hub.async_evaluate()
    assert hub.flow.heat_off_by_hub
    assert aurora_fake.status_dps["2"] == "hot_water"

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert aurora_fake.status_dps["2"] == "heating_and_hot_water"
    assert aurora_fake.writes[-1] == ("2", "heating_and_hot_water")


async def test_reload_does_not_restore_heating(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """A reload (not a removal) leaves heating off; the hub keeps managing it."""
    _trv(hass, current=22.0)
    _sensor(hass, 22.0)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    await hub.async_save_settings(
        {"min_run_min": 0, "min_off_min": 0, "heat_off_when_satisfied": True}
    )
    await _room(hub)
    await hub.async_evaluate()
    writes = len(aurora_fake.writes)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert not [w for w in aurora_fake.writes[writes:] if w == ("2", "heating_and_hot_water")]
    assert _hub(entry).flow.heat_off_by_hub
