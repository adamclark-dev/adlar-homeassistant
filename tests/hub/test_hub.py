"""Integration tests of the heating hub (manager, entities, websocket API, panel)."""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import patch

from homeassistant.components.frontend import DATA_PANELS
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_OFF, STATE_ON
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.hub.const import (
    PANEL_URL_PATH,
    room_device_identifier,
    room_unique_id,
)
from custom_components.adlar_heatpump.hub.manager import HubManager, iso_from_ms
from custom_components.adlar_heatpump.smart.manager import HubInput, SmartManager

from ..conftest import DEVICE_ID, FakeTuya, make_entry, setup_entry, wait_for

TRV = "climate.living_trv"
SENSOR = "sensor.living_temperature"
WINDOW = "binary_sensor.living_window"


def _trv(
    hass: HomeAssistant,
    *,
    current: float = 22.0,
    setpoint: float = 20.0,
    mode: str = "heat",
    **extra: Any,
) -> None:
    hass.states.async_set(
        TRV,
        mode,
        {
            "hvac_modes": ["off", "heat"],
            "current_temperature": current,
            "temperature": setpoint,
            "min_temp": 5,
            "max_temp": 30,
            "target_temp_step": 0.5,
            "friendly_name": "Living TRV",
            **extra,
        },
    )


def _sensor(hass: HomeAssistant, value: float) -> None:
    hass.states.async_set(SENSOR, str(value), {ATTR_UNIT_OF_MEASUREMENT: "°C"})


def _hub(entry: MockConfigEntry) -> HubManager:
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    return hub


async def _room(hub: HubManager, **extra: Any) -> str:
    room = await hub.async_save_room(
        {
            "name": "Living room",
            "trvs": [TRV],
            "temperature_sensor": SENSOR,
            "window_sensors": [WINDOW],
            **extra,
        }
    )
    return room.id


def _room_entity(hass: HomeAssistant, platform: str, room_id: str, kind: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, room_unique_id(DEVICE_ID, room_id, kind)
    )


async def test_no_hub_for_fjord(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """Fjord (no space heating) gets no hub and no panel."""
    fjord = make_entry("fjord_pro", "3.5")
    await setup_entry(hass, fjord)
    assert fjord.runtime_data.hub is None
    assert PANEL_URL_PATH not in hass.data.get(DATA_PANELS, {})


async def test_hub_for_aurora(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Aurora gets the hub, its house entities and the panel (removed on unload)."""
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    assert isinstance(entry.runtime_data.hub, HubManager)
    registry = er.async_get(hass)
    for platform, key in (
        ("switch", "heating_hub"),
        ("sensor", "hub_heat_demand"),
        ("sensor", "hub_demand_room"),
        ("sensor", "hub_flow_adjustment"),
    ):
        assert registry.async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}") is not None
    assert PANEL_URL_PATH in hass.data[DATA_PANELS]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert PANEL_URL_PATH not in hass.data.get(DATA_PANELS, {})


async def test_static_path_registered(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """With http loaded the bundle directory is served."""
    assert await async_setup_component(hass, "http", {})
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    routes = {getattr(resource, "canonical", None) for resource in hass.http.app.router.resources()}
    assert "/adlar_heatpump_static" in routes


async def test_room_entities_trv_writes_and_store(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """A room gets a device and entities, drives its TRV and survives a reload."""
    _trv(hass, current=22.0, setpoint=18.0)
    _sensor(hass, 20.0)
    hass.states.async_set(WINDOW, STATE_OFF)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    calls = async_mock_service(hass, "climate", "set_temperature")
    mode_calls = async_mock_service(hass, "climate", "set_hvac_mode")
    hub = _hub(entry)

    room_id = await _room(hub, comfort_temp=21)
    await hass.async_block_till_done()

    climate = _room_entity(hass, "climate", room_id, "climate")
    assert climate is not None
    for platform, kind in (
        ("binary_sensor", "calling"),
        ("binary_sensor", "window"),
        ("sensor", "valve"),
    ):
        assert _room_entity(hass, platform, room_id, kind) is not None
    state = hass.states.get(climate)
    assert state is not None
    assert state.state == "heat"
    assert state.attributes["current_temperature"] == 20.0
    assert state.attributes["temperature"] == 21.0
    calling = _room_entity(hass, "binary_sensor", room_id, "calling")
    assert calling is not None and hass.states.get(calling).state == STATE_ON

    # compensation: TRV reads 2 °C above the room -> 21 + 2 = 23
    assert calls[-1].data["entity_id"] == TRV
    assert calls[-1].data["temperature"] == 23.0

    # eco mode via the climate preset -> eco temperature (18) + 2
    _trv(hass, current=22.0, setpoint=23.0)
    hub._trv_writes.clear()  # skip the 60 s rate limit
    await hass.services.async_call(
        "climate", "set_preset_mode", {"entity_id": climate, "preset_mode": "eco"}, blocking=True
    )
    await hass.async_block_till_done()
    assert calls[-1].data["temperature"] == 20.0

    # room off -> TRV off (mode transition, never rate limited)
    # (set_hvac_mode is mocked for the TRV, so the room is switched off through the hub)
    await hub.async_set_mode(room_id, "off")
    await hass.async_block_till_done()
    assert hass.states.get(climate).state == "off"
    assert mode_calls[-1].data == {"entity_id": TRV, "hvac_mode": "off"}

    # store round trip
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    hub = _hub(entry)
    room = hub.room(room_id)
    assert room is not None and room.mode == "off" and room.trvs == [TRV]


async def test_window_open_switches_trv_off_after_delay(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """An open window turns the TRV off once the open delay has passed."""
    _trv(hass)
    _sensor(hass, 20.0)
    hass.states.async_set(WINDOW, STATE_OFF)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    mode_calls = async_mock_service(hass, "climate", "set_hvac_mode")
    hub = _hub(entry)
    await hub.async_save_settings({"window_open_delay_s": 0})
    room_id = await _room(hub)
    hass.states.async_set(WINDOW, STATE_ON)
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert mode_calls[-1].data == {"entity_id": TRV, "hvac_mode": "off"}
    window = _room_entity(hass, "binary_sensor", room_id, "window")
    assert window is not None and hass.states.get(window).state == STATE_ON
    status = hub.status()
    assert status["rooms"][0]["effective_mode"] == "window"


async def test_room_delete_removes_entities_and_device(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Deleting a room removes its entities and its device."""
    _trv(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    room_id = await _room(hub)
    await hass.async_block_till_done()
    devices = dr.async_get(hass)
    identifier = (DOMAIN, room_device_identifier(DEVICE_ID, room_id))
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is not None

    await hub.async_delete_room(room_id)
    await hass.async_block_till_done()
    assert _room_entity(hass, "climate", room_id, "climate") is None
    assert devices.async_get_device_by_identifier(identifier, entry.entry_id) is None


async def test_adaptive_control_precedence(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The hub is an input of adaptive control, never a second setpoint writer."""
    _trv(hass, pi_heating_demand=100)
    _sensor(hass, 20.0)
    hass.states.async_set("sensor.hallway", "18.0", {ATTR_UNIT_OF_MEASUREMENT: "°C"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Adlar Aurora II",
        unique_id=DEVICE_ID,
        data=dict(make_entry("aurora").data),
        options={"sources": {"indoor_temperature_entity": "sensor.hallway"}},
    )
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    smart = entry.runtime_data.smart
    assert isinstance(smart, SmartManager)
    assert smart.indoor_temperature() == 18.0
    hub = _hub(entry)

    await _room(hub, comfort_temp=21)
    assert smart.hub_input == HubInput(20.0, 21.0, 0.0)
    assert smart.indoor_temperature() == 20.0
    assert smart.effective_desired_indoor == 21.0
    # adaptive control does not apply its setpoint -> the hub warns, writes nothing itself
    assert {"key": "adaptive_control_off"} in hub.status()["warnings"]

    writes = len(aurora_fake.writes)
    await hub.async_flow_step()  # valve 100 % and room below target -> +1 °C
    assert hub.flow.adjustment_c == 1.0
    assert hub.status()["flow"]["reason"] == "valve_open"
    assert smart.hub_input is not None and smart.hub_input.flow_offset == 1.0
    assert smart._cycle_inputs(0).hub_offset == 1.0
    assert smart._cycle_inputs(0).desired_indoor == 21.0
    assert not [w for w in aurora_fake.writes[writes:] if w[0] == "4"]

    # deficit mode: input without offset; flow control off / hub off: no input at all
    await hub.async_save_settings({"flow_control": "deficit"})
    assert smart.hub_input == HubInput(20.0, 21.0, 0.0)
    await hub.async_save_settings({"flow_control": "off"})
    assert smart.hub_input is None
    assert smart.indoor_temperature() == 18.0
    await hub.async_save_settings({"flow_control": "valve_led"})
    await hub.async_set_enabled(False)
    assert smart.hub_input is None
    assert hub.status()["flow"]["reason"] == "disabled"


async def test_heat_off_and_back_on_keeps_hot_water(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """No calling room switches space heating off (hot water kept) and on again."""
    _trv(hass)
    _sensor(hass, 22.0)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    await hub.async_save_settings(
        {"min_run_min": 0, "min_off_min": 0, "heat_off_when_satisfied": True}
    )
    await _room(hub, comfort_temp=21)
    await hub.async_evaluate()
    assert ("2", "hot_water") in aurora_fake.writes
    assert hub.flow.heat_off_by_hub

    _sensor(hass, 19.0)
    await hub.async_evaluate()
    assert aurora_fake.writes[-1] == ("2", "heating_and_hot_water")
    assert not hub.flow.heat_off_by_hub


async def test_heat_stays_on_at_target_and_switches_off_when_warm(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Default rule (0.12.1): heating stays on at target; off when warm for the delay or outside."""
    events: list[Event] = []
    hass.bus.async_listen("adlar_heatpump_event", events.append)
    _trv(hass)
    _sensor(hass, 21.2)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    await hub.async_save_settings({"min_run_min": 0, "min_off_min": 0})
    await _room(hub, comfort_temp=21)
    await hub.async_evaluate()
    assert not hub.flow.heat_off_by_hub
    assert ("2", "hot_water") not in aurora_fake.writes
    flow = hub.status()["flow"]
    assert flow["heat_off_rule"] == "warm"
    assert flow["warm_since"] is None and flow["heat_off_reason"] is None

    _sensor(hass, 22.0)  # 1 °C above target: warm, but not yet for heat_off_delay_min
    await hub.async_evaluate()
    assert not hub.flow.heat_off_by_hub
    assert hub.status()["flow"]["warm_since"] is not None
    assert hub.flow.warm_since_ms is not None
    hub.flow.warm_since_ms -= 30 * 60_000  # warm for the whole delay
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert aurora_fake.writes[-1] == ("2", "hot_water")
    flow = hub.status()["flow"]
    assert flow["heat_off_by_hub"] and flow["heat_off_reason"] == "rooms_warm"
    assert flow["warm_since"] is None
    off_events = [e.data for e in events if e.data.get("type") == "hub_heat_off"]
    assert off_events[-1]["reason"] == "rooms_warm"

    # a room calls: back on (unchanged)
    _sensor(hass, 19.0)
    await hub.async_evaluate()
    assert aurora_fake.writes[-1] == ("2", "heating_and_hot_water")
    assert hub.status()["flow"]["heat_off_reason"] is None

    # warm outside and no room calling: off without waiting for the delay
    hub._outdoor_temperature = lambda now: 18.0  # type: ignore[method-assign]
    _sensor(hass, 21.2)
    await hub.async_evaluate()
    assert aurora_fake.writes[-1] == ("2", "hot_water")
    assert hub.status()["flow"]["heat_off_reason"] == "outdoor_warm"

    # the old rule on request
    await hub.async_save_settings({"heat_off_when_satisfied": True})
    assert hub.status()["flow"]["heat_off_rule"] == "satisfied"


async def test_websocket_api(hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client) -> None:
    """CRUD, validation errors, boost / mode, area suggestions and the status subscription."""
    _trv(hass)
    _sensor(hass, 20.0)
    client = await hass_ws_client(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    eid = entry.entry_id

    await client.send_json_auto_id({"type": "adlar_heatpump/hub/entries"})
    msg = await client.receive_json()
    assert msg["result"] == {"entries": [{"entry_id": eid, "title": "Adlar Aurora II"}]}

    await client.send_json_auto_id({"type": "adlar_heatpump/hub/config/get", "entry_id": "x"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "not_found"

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/save", "entry_id": eid, "room": {"name": ""}}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "invalid_format"

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {"name": "Living", "trvs": [TRV], "temperature_sensor": SENSOR},
        }
    )
    msg = await client.receive_json()
    room = msg["result"]["room"]
    assert room["id"] and room["name"] == "Living" and room["comfort_temp"] == 21.0

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/save",
            "entry_id": eid,
            "room": {"id": room["id"], "comfort_temp": 22.5},
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["room"]["comfort_temp"] == 22.5

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/settings/save",
            "entry_id": eid,
            "settings": {"valve_target_pct": 70},
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["config"]["settings"]["valve_target_pct"] == 70

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/boost", "entry_id": eid, "room_id": room["id"]}
    )
    assert (await client.receive_json())["success"]
    hub = _hub(entry)
    assert hub.status()["rooms"][0]["effective_mode"] == "boost"
    assert hub.status()["rooms"][0]["boost_until"] is not None
    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/boost",
            "entry_id": eid,
            "room_id": room["id"],
            "minutes": 0,
        }
    )
    assert (await client.receive_json())["success"]
    assert hub.status()["rooms"][0]["boost_until"] is None

    await client.send_json_auto_id(
        {
            "type": "adlar_heatpump/hub/room/mode",
            "entry_id": eid,
            "room_id": room["id"],
            "mode": "eco",
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["room"]["mode"] == "eco"

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/area/suggest", "entry_id": eid, "area_id": "nowhere"}
    )
    msg = await client.receive_json()
    assert msg["result"] == {
        "trvs": [],
        "temperature_sensors": [],
        "window_sensors": [],
        "valve_entities": {},
    }

    await client.send_json_auto_id({"type": "adlar_heatpump/hub/subscribe", "entry_id": eid})
    msg = await client.receive_json()
    assert msg["success"]
    event = await client.receive_json()
    status = event["event"]["status"]
    assert set(status) == {
        "enabled",
        "heat_pump",
        "demand_pct",
        "demand_room_id",
        "flow",
        "rooms",
        "warnings",
        "cycling",
        "presence",
        "holiday",
        "price",
        "entities",
        "areas",
        "water_heaters",
        "config_version",
    }
    assert status["heat_pump"]["flow_temp"] == 34.0
    assert status["rooms"][0]["trvs"][0]["name"] == "Living TRV"

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/enabled/set", "entry_id": eid, "enabled": False}
    )
    pushed = None
    for _ in range(3):
        msg = await client.receive_json()
        if msg.get("type") == "event":
            pushed = msg["event"]["status"]
            break
    assert pushed is not None and pushed["enabled"] is False

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/delete", "entry_id": eid, "room_id": room["id"]}
    )
    for _ in range(3):
        msg = await client.receive_json()
        if msg.get("type") == "result":
            break
    assert msg["success"] and msg["result"] == {"room_id": room["id"]}


async def test_websocket_writes_need_admin(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client, hass_read_only_access_token: str
) -> None:
    """Read-only users can read but not change the hub."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/config/get", "entry_id": entry.entry_id}
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/enabled/set", "entry_id": entry.entry_id, "enabled": False}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "unauthorized"


async def test_diagnostics_include_hub(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Diagnostics carry the hub config and status."""
    from custom_components.adlar_heatpump.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["hub"]["config"]["enabled"] is True
    assert "status" in data["hub"]


async def test_panel_survives_failed_setup_and_reload(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """A failed panel registration does not leave the entry counted; reloads re-register."""
    entry = make_entry("aurora")
    with patch(
        "custom_components.adlar_heatpump.hub.panel.panel_custom.async_register_panel",
        side_effect=RuntimeError("boom"),
    ):
        await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert PANEL_URL_PATH not in hass.data.get(DATA_PANELS, {})

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert PANEL_URL_PATH in hass.data[DATA_PANELS]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert PANEL_URL_PATH in hass.data[DATA_PANELS]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert PANEL_URL_PATH not in hass.data.get(DATA_PANELS, {})


async def test_room_device_is_linked_via_the_heat_pump(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """A room's device hangs below the heat pump device (via_device_id)."""
    _trv(hass)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    room_id = await _room(_hub(entry))
    await hass.async_block_till_done()
    devices = dr.async_get(hass)
    heat_pump = devices.async_get_device_by_identifier((DOMAIN, DEVICE_ID), entry.entry_id)
    room = devices.async_get_device_by_identifier(
        (DOMAIN, room_device_identifier(DEVICE_ID, room_id)), entry.entry_id
    )
    assert heat_pump is not None and room is not None
    assert room.via_device_id == heat_pump.id


async def test_disabling_the_hub_restores_heating_after_min_off(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Heating the hub switched off comes back when the hub is disabled, but not before min_off."""
    _trv(hass)
    _sensor(hass, 22.0)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    await hub.async_save_settings(
        {"min_run_min": 0, "min_off_min": 10, "heat_off_when_satisfied": True}
    )
    await _room(hub, comfort_temp=21)
    await hub.async_evaluate()
    assert hub.flow.heat_off_by_hub
    writes = len(aurora_fake.writes)

    await hub.async_set_enabled(False)
    assert hub.flow.heat_off_by_hub
    assert not [w for w in aurora_fake.writes[writes:] if w[0] == "2"]

    hub.flow.heat_changed_ms -= 10 * 60_000  # min_off has passed
    await hub.async_evaluate()
    assert aurora_fake.writes[-1] == ("2", "heating_and_hot_water")
    assert not hub.flow.heat_off_by_hub


async def test_no_valve_warning_is_one_house_warning_when_no_trv_reports(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """No TRV reports a valve position -> one house warning; some do -> per-room warnings."""
    _trv(hass)
    _sensor(hass, 20.0)
    bedroom_trv = "climate.bedroom_trv"
    hass.states.async_set(bedroom_trv, "heat", {"hvac_modes": ["off", "heat"], "temperature": 20})
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    await _room(hub)
    bedroom = await hub.async_save_room({"name": "Bedroom", "trvs": [bedroom_trv]})

    warnings = hub.status()["warnings"]
    assert {"key": "no_valve_any"} in warnings
    assert not [w for w in warnings if w["key"] == "no_valve"]

    _trv(hass, pi_heating_demand=40)
    await hub.async_evaluate()
    warnings = hub.status()["warnings"]
    assert {"key": "no_valve_any"} not in warnings
    assert [w for w in warnings if w["key"] == "no_valve"] == [
        {"key": "no_valve", "room_id": bedroom.id}
    ]


async def test_failing_trv_writes_back_off(
    hass: HomeAssistant, aurora_fake: FakeTuya, caplog: pytest.LogCaptureFixture
) -> None:
    """A TRV that does not respond is retried after 1, 2, 4 ... min, warned about once."""
    _trv(hass, current=22.0, setpoint=18.0)
    _sensor(hass, 20.0)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    attempts: list[ServiceCall] = []

    async def _fail(call: ServiceCall) -> None:
        attempts.append(call)
        raise HomeAssistantError("device did not respond")

    hass.services.async_register("climate", "set_temperature", _fail)
    hub = _hub(entry)
    caplog.set_level(logging.DEBUG, logger="custom_components.adlar_heatpump.hub.manager")
    room_id = await _room(hub, comfort_temp=21)
    await hass.async_block_till_done()
    assert len(attempts) == 1
    backoff = hub._trv_backoff
    assert backoff.failing(TRV)
    until = backoff.until_ms[TRV]

    await hub.async_evaluate()
    await hass.async_block_till_done()
    warning = {"key": "trv_not_responding", "room_id": room_id, "entity_id": TRV}

    def not_responding() -> list[dict[str, Any]]:
        return [w for w in hub.status()["warnings"] if {k: w.get(k) for k in warning} == warning]

    (shown,) = not_responding()
    assert shown["since"] == iso_from_ms(backoff.since_ms[TRV])
    assert shown["last_seen_kind"] == "last_report"  # no last-seen sensor: the state's report
    # within the back-off nothing is written (the 60 s rate limit is skipped here)
    hub._trv_writes.clear()
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert len(attempts) == 1

    # back-off over -> retried; the second failure doubles the wait and logs at debug
    backoff.until_ms[TRV] = 0
    hub._trv_writes.clear()
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert len(attempts) == 2
    assert backoff.failures[TRV] == 2
    assert backoff.until_ms[TRV] - until >= 60_000
    failed_logs = [r for r in caplog.records if "writing climate.living_trv failed" in r.message]
    assert [r.levelno for r in failed_logs] == [logging.WARNING, logging.DEBUG]

    # a temperature report alone does not reset the back-off, a new setpoint does
    _trv(hass, current=21.5, setpoint=18.0)
    await hass.async_block_till_done()
    assert backoff.failing(TRV)
    _trv(hass, current=21.5, setpoint=19.0)
    await hass.async_block_till_done()
    assert not backoff.failing(TRV)

    # writes succeed again -> no warning
    hass.services.async_remove("climate", "set_temperature")
    calls = async_mock_service(hass, "climate", "set_temperature")
    hub._trv_writes.clear()
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert calls
    assert not not_responding()


async def test_trv_backoff_survives_restart_and_last_seen(
    hass: HomeAssistant, aurora_fake: FakeTuya, caplog: pytest.LogCaptureFixture
) -> None:
    """0.11.0: an outage continues over a restart (no second warning); last seen from Z2M."""
    entry = make_entry("aurora")
    entry.add_to_hass(hass)
    # a Zigbee2MQTT style TRV with a last-seen sensor on its device
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mqtt", "trv1")}
    )
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "climate", "mqtt", "trv1_climate", suggested_object_id="living_trv", device_id=device.id
    )
    registry.async_get_or_create(
        "sensor",
        "mqtt",
        "trv1_last_seen",
        suggested_object_id="living_trv_last_seen",
        device_id=device.id,
    )
    hass.states.async_set("sensor.living_trv_last_seen", "2026-12-05T08:15:00+00:00")
    _trv(hass, current=22.0, setpoint=18.0)
    _sensor(hass, 20.0)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def _fail(call: ServiceCall) -> None:
        raise HomeAssistantError("device did not respond")

    hass.services.async_register("climate", "set_temperature", _fail)
    caplog.set_level(logging.DEBUG, logger="custom_components.adlar_heatpump.hub.manager")
    room_id = await _room(_hub(entry), comfort_temp=21)
    await hass.async_block_till_done()
    since = _hub(entry)._trv_backoff.since_ms[TRV]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    hub = _hub(entry)
    assert hub._trv_backoff.failing(TRV)
    assert hub._trv_backoff.since_ms[TRV] == since
    hub._trv_backoff.until_ms[TRV] = 0
    hub._trv_writes.clear()
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert hub._trv_backoff.failures[TRV] == 2
    failed = [r for r in caplog.records if "writing climate.living_trv failed" in r.message]
    assert [r.levelno for r in failed] == [logging.WARNING, logging.DEBUG]
    (warning,) = [w for w in hub.status()["warnings"] if w["key"] == "trv_not_responding"]
    assert warning["room_id"] == room_id
    assert warning["since"] == iso_from_ms(since)
    assert warning["last_seen"] == "2026-12-05T08:15:00+00:00"
    assert warning["last_seen_kind"] == "last_seen"


async def test_heating_curve_warning(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The panel warns while adaptive control applies its setpoint and a curve is active."""
    _trv(hass)
    _sensor(hass, 20.0)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    smart = entry.runtime_data.smart
    assert isinstance(smart, SmartManager)
    hub = _hub(entry)
    await _room(hub)
    warning = {"key": "heating_curve_active", "curve": "H5"}
    assert warning not in hub.status()["warnings"]

    await smart.async_set_adaptive_enabled(True)
    smart.set_apply_setpoint(True)
    await hub.async_evaluate()
    assert warning in hub.status()["warnings"]

    aurora_fake.push({13: "OFF"})
    await wait_for(lambda: smart.heating_curve_conflict is None)
    await hub.async_evaluate()
    assert not [w for w in hub.status()["warnings"] if w["key"] == "heating_curve_active"]
