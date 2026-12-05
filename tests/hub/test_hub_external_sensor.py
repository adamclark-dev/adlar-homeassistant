"""Integration tests of the TRV external room sensor (hub manager, 0.10.0)."""

from __future__ import annotations

from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.adlar_heatpump.hub.manager import HubManager

from ..conftest import FakeTuya, make_entry, setup_entry

SENSOR = "sensor.study_temperature"


def _hub(entry: MockConfigEntry) -> HubManager:
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    return hub


def _device(hass: HomeAssistant, platform: str, name: str) -> str:
    config = MockConfigEntry(domain=platform)
    config.add_to_hass(hass)
    return (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=config.entry_id, identifiers={(platform, name)})
        .id
    )


def _registry_entity(
    hass: HomeAssistant,
    domain: str,
    object_id: str,
    device_id: str | None,
    *,
    platform: str = "zha",
    translation_key: str | None = None,
    unique_id: str | None = None,
) -> str:
    return (
        er.async_get(hass)
        .async_get_or_create(
            domain,
            platform,
            unique_id or f"uid_{object_id}",
            suggested_object_id=object_id,
            device_id=device_id,
            translation_key=translation_key,
        )
        .entity_id
    )


def _climate(hass: HomeAssistant, entity_id: str, current: float = 23.0) -> None:
    hass.states.async_set(
        entity_id,
        "heat",
        {
            "hvac_modes": ["off", "heat"],
            "current_temperature": current,
            "temperature": 20.0,
            "min_temp": 5,
            "max_temp": 30,
            "target_temp_step": 0.5,
        },
    )


def _sensor(hass: HomeAssistant, value: float | str) -> None:
    hass.states.async_set(SENSOR, str(value), {ATTR_UNIT_OF_MEASUREMENT: "°C"})


class Calls:
    """Mocked services of the TRV and its external-sensor entities."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.climate = async_mock_service(hass, "climate", "set_temperature")
        async_mock_service(hass, "climate", "set_hvac_mode")
        self.value = async_mock_service(hass, "number", "set_value")
        self.on = async_mock_service(hass, "switch", "turn_on")
        self.off = async_mock_service(hass, "switch", "turn_off")
        self.select = async_mock_service(hass, "select", "select_option")


def _zha_trv(hass: HomeAssistant) -> tuple[str, str, str]:
    """A Sonoff TRVZB on ZHA: climate, external sensor switch and value number."""
    device = _device(hass, "zha", "trv_study")
    trv = _registry_entity(hass, "climate", "trv_study", device)
    switch = _registry_entity(
        hass,
        "switch",
        "trv_study_external_temperature_sensor",
        device,
        translation_key="external_temperature_sensor",
        unique_id="a4:c1:38:00:00:00:00:01-1-64529-external_temperature_sensor_enable",
    )
    number = _registry_entity(
        hass,
        "number",
        "trv_study_external_temperature_sensor_value",
        device,
        translation_key="external_temperature_sensor_value",
        unique_id="a4:c1:38:00:00:00:00:01-1-64529-external_temperature_sensor_value",
    )
    _climate(hass, trv)
    hass.states.async_set(switch, "off")
    hass.states.async_set(
        number,
        "unknown",  # ZHA: unknown until written
        {"min": 0.0, "max": 99.9, "step": 0.1, ATTR_UNIT_OF_MEASUREMENT: "°C"},
    )
    return trv, switch, number


async def _setup(hass: HomeAssistant) -> tuple[MockConfigEntry, HubManager]:
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    return entry, _hub(entry)


async def _room(hub: HubManager, trv: str, **extra: Any) -> str:
    room = await hub.async_save_room(
        {"name": "Study", "trvs": [trv], "temperature_sensor": SENSOR, "comfort_temp": 21, **extra}
    )
    return room.id


def _trv_status(hub: HubManager, trv: str) -> dict[str, Any]:
    status = hub.status()
    return next(t for room in status["rooms"] for t in room["trvs"] if t["entity_id"] == trv)[
        "external_sensor"
    ]


def _skip_rate_limits(hub: HubManager, trv: str) -> None:
    ext = hub._external[trv]
    ext.value_attempt_ms = ext.mode_attempt_ms = None
    hub._trv_writes.clear()


async def _evaluate(hass: HomeAssistant, hub: HubManager) -> None:
    await hub.async_evaluate()
    await hass.async_block_till_done()


async def test_zha_trv_regulates_on_the_room_sensor(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Value then switch on; compensation off once active; 0.2 °C threshold; 30 min refresh."""
    trv, switch, number = _zha_trv(hass)
    _sensor(hass, 20.04)
    _entry, hub = await _setup(hass)
    calls = Calls(hass)

    await _room(hub, trv)
    await hass.async_block_till_done()
    assert [c.data for c in calls.value] == [{"entity_id": number, "value": 20.0}]
    assert [c.data for c in calls.on] == [{"entity_id": switch}]
    # not confirmed yet: compensation still on (21 + 23 - 20.04 -> 24)
    assert calls.climate[-1].data["temperature"] == 24.0
    status = _trv_status(hub, trv)
    assert status["supported"] and not status["active"] and status["last_written"]

    # the TRV reports external mode -> setpoint = room target (no compensation)
    hass.states.async_set(switch, "on")
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert _trv_status(hub, trv)["active"]
    assert calls.climate[-1].data["temperature"] == 21.0
    assert len(calls.on) == 1

    # < 0.2 °C change: no write; >= 0.2 °C: written
    _sensor(hass, 20.14)
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert len(calls.value) == 1
    _sensor(hass, 20.24)
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert calls.value[-1].data["value"] == 20.2

    # unchanged, but 30 min since the last write -> refreshed
    hub._external[trv].written_ms = (hub._external[trv].written_ms or 0) - 30 * 60_000
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert len(calls.value) == 3 and calls.value[-1].data["value"] == 20.2


async def test_fallback_when_sensor_unavailable_and_resume(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """An unavailable room sensor switches the TRV back to its internal sensor."""
    trv, switch, _number = _zha_trv(hass)
    _sensor(hass, 20.0)
    _entry, hub = await _setup(hass)
    calls = Calls(hass)
    await _room(hub, trv)
    await hass.async_block_till_done()
    hass.states.async_set(switch, "on")
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert hub._external[trv].managed

    _sensor(hass, STATE_UNAVAILABLE)
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert [c.data for c in calls.off] == [{"entity_id": switch}]
    assert not hub._external[trv].managed
    assert not _trv_status(hub, trv)["active"]

    hass.states.async_set(switch, "off")
    _sensor(hass, 20.5)
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert calls.value[-1].data["value"] == 20.5
    assert len(calls.on) == 2


async def test_setting_off_room_off_delete_disable_and_unload_restore(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Every way out of external mode switches the TRV back (only when the hub switched it)."""
    trv, switch, _number = _zha_trv(hass)
    _sensor(hass, 20.0)
    entry, hub = await _setup(hass)
    calls = Calls(hass)
    room_id = await _room(hub, trv)
    await hass.async_block_till_done()
    hass.states.async_set(switch, "on")

    async def _back_on() -> None:
        hass.states.async_set(switch, "on")
        _skip_rate_limits(hub, trv)
        await _evaluate(hass, hub)
        assert hub._external[trv].managed

    # room setting off
    _skip_rate_limits(hub, trv)
    await hub.async_save_room({"id": room_id, "trv_external_sensor": "off"})
    await hass.async_block_till_done()
    assert len(calls.off) == 1
    hass.states.async_set(switch, "off")
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert len(calls.off) == 1  # internal already: nothing more

    # back to auto, then room off
    await hub.async_save_room({"id": room_id, "trv_external_sensor": "auto"})
    await hass.async_block_till_done()
    await _back_on()
    _skip_rate_limits(hub, trv)
    await hub.async_set_mode(room_id, "off")
    await hass.async_block_till_done()
    assert len(calls.off) == 2

    # hub disabled
    await hub.async_set_mode(room_id, "comfort")
    await hass.async_block_till_done()
    await _back_on()
    _skip_rate_limits(hub, trv)
    await hub.async_set_enabled(False)
    await hass.async_block_till_done()
    assert len(calls.off) == 3
    await hub.async_set_enabled(True)
    await hass.async_block_till_done()
    await _back_on()

    # unload
    _skip_rate_limits(hub, trv)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls.off) == 4


async def test_room_deleted_restores_trv(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """A deleted room's TRV is switched back to its internal sensor."""
    trv, switch, _number = _zha_trv(hass)
    _sensor(hass, 20.0)
    _entry, hub = await _setup(hass)
    calls = Calls(hass)
    room_id = await _room(hub, trv)
    await hass.async_block_till_done()
    hass.states.async_set(switch, "on")
    _skip_rate_limits(hub, trv)
    await hub.async_delete_room(room_id)
    await hass.async_block_till_done()
    assert [c.data for c in calls.off] == [{"entity_id": switch}]
    assert trv not in hub._external or not hub._external[trv].managed
    await hub.async_stop()
    stored = hub._data_to_save()
    assert stored["external_managed"] == []


async def test_sensor_on_the_trv_is_not_a_room_sensor(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """A temperature sensor of the TRV itself is not written back into the TRV."""
    trv, _switch, _number = _zha_trv(hass)
    device = er.async_get(hass).async_get(trv).device_id  # type: ignore[union-attr]
    trv_sensor = _registry_entity(hass, "sensor", "trv_study_temperature", device)
    hass.states.async_set(trv_sensor, "22.0", {ATTR_UNIT_OF_MEASUREMENT: "°C"})
    _entry, hub = await _setup(hass)
    calls = Calls(hass)
    await hub.async_save_room({"name": "Study", "trvs": [trv], "temperature_sensor": trv_sensor})
    await hass.async_block_till_done()
    assert not calls.value and not calls.on
    assert not _trv_status(hub, trv)["active"]


async def test_zigbee2mqtt_select(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Zigbee2MQTT: external_temperature_input + temperature_sensor_select."""
    device = _device(hass, "mqtt", "trv_study")
    trv = _registry_entity(hass, "climate", "trv_study", device, platform="mqtt")
    number = _registry_entity(
        hass, "number", "trv_study_external_temperature_input", device, platform="mqtt"
    )
    select = _registry_entity(
        hass, "select", "trv_study_temperature_sensor_select", device, platform="mqtt"
    )
    _climate(hass, trv)
    options = ["local_temperature", "remote_temperature", "remote_source_offline"]
    hass.states.async_set(select, "local_temperature", {"options": options})
    hass.states.async_set(number, "0", {"min": 0, "max": 99.9, "step": 0.1})
    _sensor(hass, 19.96)
    _entry, hub = await _setup(hass)
    calls = Calls(hass)
    room_id = await _room(hub, trv)
    await hass.async_block_till_done()
    assert calls.value[-1].data == {"entity_id": number, "value": 20.0}
    assert calls.select[-1].data == {"entity_id": select, "option": "remote_temperature"}

    hass.states.async_set(select, "remote_temperature", {"options": options})
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert _trv_status(hub, trv)["active"]
    _skip_rate_limits(hub, trv)
    await hub.async_save_room({"id": room_id, "trv_external_sensor": "off"})
    await hass.async_block_till_done()
    assert calls.select[-1].data == {"entity_id": select, "option": "local_temperature"}


async def test_failing_external_writes_back_off(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """A failing value write backs off like a TRV write; the TRV keeps compensating."""
    trv, _switch, number = _zha_trv(hass)
    _sensor(hass, 20.0)
    attempts: list[ServiceCall] = []

    async def _fail(call: ServiceCall) -> None:
        attempts.append(call)
        raise RuntimeError("no route")

    _entry, hub = await _setup(hass)
    calls = Calls(hass)
    hass.services.async_register("number", "set_value", _fail)
    await _room(hub, trv)
    await hass.async_block_till_done()
    assert len(attempts) == 1
    assert not calls.on  # the mode is not switched before a value was written
    assert hub._trv_backoff.failing(number)
    _skip_rate_limits(hub, trv)
    await _evaluate(hass, hub)
    assert len(attempts) == 1  # backing off
    assert calls.climate[-1].data["temperature"] == 24.0  # compensation still on
