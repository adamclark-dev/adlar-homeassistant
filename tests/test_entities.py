"""Entity tests for the Aurora II and Fjord Pro profiles."""

from __future__ import annotations

from homeassistant.components.climate import (
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODE,
    ATTR_PRESET_MODE,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_PRESET_MODE,
    SERVICE_SET_TEMPERATURE,
    HVACAction,
    HVACMode,
)
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN, SERVICE_SELECT_OPTION
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.water_heater import (
    ATTR_AWAY_MODE,
    ATTR_OPERATION_MODE,
    DOMAIN as WATER_HEATER_DOMAIN,
    SERVICE_SET_AWAY_MODE,
    SERVICE_SET_OPERATION_MODE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.profiles import AURORA, decode, encode

from .conftest import DEVICE_ID, FakeTuya, entity_id, setup_entry, wait_for

# ------------------------------------------------------------------ profile encoding


def test_aurora_mode_spellings() -> None:
    """Both firmware spellings decode; the last reported spelling is written back."""
    mode = AURORA.get("mode")
    assert decode(mode, "floor_heatign_and_hot_water") == "floor_heating_and_hot_water"
    assert decode(mode, "cold_and_hot_water") == "cold_and_hot_water"
    assert decode(mode, "cold_and_hotwater") == "cold_and_hot_water"
    assert encode(mode, "floor_heating_and_hot_water") == "floor_heating_and_hot_water"
    assert (
        encode(mode, "floor_heating_and_hot_water", "floor_heatign_and_hot_water")
        == "floor_heatign_and_hot_water"
    )


def test_aurora_scaling_and_firmware() -> None:
    """Scale factors (voltage ÷10 correction) and firmware formatting."""
    assert decode(AURORA.get("voltage_a"), 2305) == 230.5
    assert decode(AURORA.get("current_a"), 4520) == 4.52
    assert decode(AURORA.get("electric_power"), 10450) == 1045.0
    assert decode(AURORA.get("energy_total"), 123456) == 1234.56
    assert decode(AURORA.get("firmware"), 433) == "v4.3.3"
    assert decode(AURORA.get("firmware"), 1234) == "v12.3.4"
    assert decode(AURORA.get("fault"), 42) == "unknown"
    assert decode(AURORA.get("fault_active"), 0) is False


def test_encode_rounds_and_validates() -> None:
    """Setpoints are rounded half-up to int and range checked."""
    target = AURORA.get("target_temperature")
    assert encode(target, 21.5) == 22
    assert isinstance(encode(target, 21.4), int)
    with pytest.raises(ValueError, match="value_out_of_range"):
        encode(target, 76)


# ------------------------------------------------------------------ Aurora


async def _call(hass: HomeAssistant, domain: str, service: str, data: dict) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def test_aurora_states(hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry) -> None:
    """Initial states of the main Aurora entities."""
    await setup_entry(hass, aurora_entry)
    climate = hass.states.get(entity_id(hass, "climate", "climate"))
    assert climate.state == HVACMode.HEAT
    assert climate.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert climate.attributes["current_temperature"] == 30
    assert climate.attributes[ATTR_TEMPERATURE] == 35
    assert climate.attributes[ATTR_PRESET_MODE] == "eco"
    assert climate.attributes["min_temp"] == 5
    assert climate.attributes["max_temp"] == 75

    heater = hass.states.get(entity_id(hass, "water_heater", "water_heater"))
    assert heater.state == "heat_pump"
    assert heater.attributes[ATTR_TEMPERATURE] == 50
    assert heater.attributes["current_temperature"] == 48
    assert heater.attributes["min_temp"] == 35

    def state(platform: str, key: str) -> str:
        return hass.states.get(entity_id(hass, platform, key)).state

    assert state("sensor", "voltage_a") == "230.5"
    assert state("sensor", "current_a") == "4.52"
    assert state("sensor", "energy_total") == "1234.56"
    assert state("sensor", "energy_today") == "12.34"
    assert state("sensor", "firmware") == "v4.3.3"
    assert state("sensor", "fault") == "no_fault"
    assert state("binary_sensor", "fault_active") == STATE_OFF
    assert state("binary_sensor", "compressor") == STATE_ON
    assert state("select", "mode") == "heating_and_hot_water"
    assert state("select", "heating_curve") == "h5"
    assert state("select", "hot_water_curve") == "h2"
    assert state("select", "power_module") == "single_phase"
    assert state("switch", "power") == STATE_ON

    registry = er.async_get(hass)
    eev = registry.async_get(entity_id(hass, "sensor", "eev_steps"))
    assert eev.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert registry.async_get(entity_id(hass, "sensor", "coil_temperature")).entity_category


async def test_aurora_climate_modes(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Climate HVAC modes keep the hot water part of the combined mode."""
    await setup_entry(hass, aurora_entry)
    climate = entity_id(hass, "climate", "climate")

    await _call(
        hass,
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_HVAC_MODE: HVACMode.COOL},
    )
    assert aurora_fake.writes[-1] == ("2", "cold_and_hotwater")
    assert hass.states.get(climate).state == HVACMode.COOL  # optimistic

    await _call(
        hass,
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_HVAC_MODE: HVACMode.OFF},
    )
    assert aurora_fake.writes[-1] == ("2", "hot_water")
    assert hass.states.get(climate).state == HVACMode.OFF
    assert hass.states.get(entity_id(hass, "water_heater", "water_heater")).state == "heat_pump"

    # water heater off with nothing else left powers the unit off
    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: entity_id(hass, "water_heater", "water_heater")},
    )
    assert aurora_fake.writes[-1] == ("1", False)

    # heat from power off: mode + power in one command
    await _call(
        hass,
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_HVAC_MODE: HVACMode.HEAT},
    )
    assert aurora_fake.writes[-2:] == [("2", "heating"), ("1", True)]


async def test_aurora_floor_heating_preserved(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Floor heating stays floor heating; the firmware typo spelling is kept."""
    aurora_fake.status_dps["2"] = "floor_heatign_and_hot_water"
    await setup_entry(hass, aurora_entry)
    climate = entity_id(hass, "climate", "climate")
    heater = entity_id(hass, "water_heater", "water_heater")
    assert hass.states.get(climate).state == HVACMode.HEAT
    assert hass.states.get(entity_id(hass, "select", "mode")).state == (
        "floor_heating_and_hot_water"
    )
    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_OPERATION_MODE,
        {ATTR_ENTITY_ID: heater, ATTR_OPERATION_MODE: STATE_OFF},
    )
    assert aurora_fake.writes[-1] == ("2", "floor_heating")
    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_OPERATION_MODE,
        {ATTR_ENTITY_ID: heater, ATTR_OPERATION_MODE: "heat_pump"},
    )
    assert aurora_fake.writes[-1] == ("2", "floor_heating_and_hot_water")


async def test_aurora_setpoints_and_preset(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Setpoints are sent as int and validated; presets map to DPS 5."""
    await setup_entry(hass, aurora_entry)
    climate = entity_id(hass, "climate", "climate")
    heater = entity_id(hass, "water_heater", "water_heater")

    await _call(
        hass,
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: climate, ATTR_TEMPERATURE: 21.6},
    )
    assert aurora_fake.writes[-1] == ("4", 22)
    assert isinstance(aurora_fake.writes[-1][1], int)

    with pytest.raises(ServiceValidationError):
        await _call(
            hass,
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: climate, ATTR_TEMPERATURE: 80},
        )

    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: heater, ATTR_TEMPERATURE: 55},
    )
    assert aurora_fake.writes[-1] == ("101", 55)
    with pytest.raises(ServiceValidationError):
        await _call(
            hass,
            WATER_HEATER_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: heater, ATTR_TEMPERATURE: 30},
        )

    await _call(
        hass,
        CLIMATE_DOMAIN,
        SERVICE_SET_PRESET_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_PRESET_MODE: "boost"},
    )
    assert aurora_fake.writes[-1] == ("5", "Boost")

    await _call(
        hass,
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: entity_id(hass, "select", "heating_curve"), "option": "l3"},
    )
    assert aurora_fake.writes[-1] == ("13", "L3")
    await _call(
        hass,
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: entity_id(hass, "select", "power_module"), "option": "three_phase"},
    )
    assert aurora_fake.writes[-1] == ("106", 2)

    await _call(
        hass, SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id(hass, "switch", "power")}
    )
    assert aurora_fake.writes[-1] == ("1", False)


async def test_aurora_fault_and_defrost(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Fault codes are translated; defrost shows as hvac action."""
    await setup_entry(hass, aurora_entry)
    fault = entity_id(hass, "sensor", "fault")
    problem = entity_id(hass, "binary_sensor", "fault_active")
    climate = entity_id(hass, "climate", "climate")

    aurora_fake.push({15: 3, 33: True})
    await wait_for(lambda: hass.states.get(fault).state == "compressor_overheating")
    assert hass.states.get(fault).attributes["code"] == 3
    assert hass.states.get(problem).state == STATE_ON
    assert hass.states.get(climate).attributes[ATTR_HVAC_ACTION] == HVACAction.DEFROSTING

    aurora_fake.push({15: 42, 20: 0, 27: False, 33: False})
    await wait_for(lambda: hass.states.get(fault).state == "unknown")
    assert hass.states.get(climate).attributes[ATTR_HVAC_ACTION] == HVACAction.IDLE

    # DPS 27 stuck on (live Aurora) while the frequency says stopped / running
    aurora_fake.push({27: True})
    await hass.async_block_till_done()
    assert hass.states.get(climate).attributes[ATTR_HVAC_ACTION] == HVACAction.IDLE
    aurora_fake.push({20: 45})
    await wait_for(
        lambda: hass.states.get(climate).attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    )


# ------------------------------------------------------------------ Fjord Pro


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_fjord_entities(hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry) -> None:
    """Only present DPS get entities; hidden DPS are never exposed."""
    await setup_entry(hass, fjord_entry)
    heater = hass.states.get(entity_id(hass, "water_heater", "water_heater"))
    assert heater.state == "eco"
    assert heater.attributes[ATTR_TEMPERATURE] == 52
    assert heater.attributes["current_temperature"] == 47
    assert heater.attributes[ATTR_AWAY_MODE] == STATE_OFF
    assert heater.attributes["operation_list"] == ["eco", "auto", "boost", "off"]
    assert heater.attributes["max_temp"] == 63

    registry = er.async_get(hass)
    keys = {
        e.unique_id.removeprefix(f"{DEVICE_ID}_")
        for e in er.async_entries_for_config_entry(registry, fjord_entry.entry_id)
    }
    # DPS 106/108/120-123/139/156/157 absent from the status reply -> no entities
    for absent in (
        "probe_2_temperature",
        "probe_4_temperature",
        "pv_heater_setpoint",
        "aux_state",
        "heat_pump_state",
        "cp_state",
    ):
        assert absent not in keys
    assert {
        "probe_3_temperature",
        "heater_setpoint",
        "vacation_days",
        "fault",
        "heater_energy",
        "compressor_energy",
        "energy_total",
    } <= keys
    assert not any(k in keys for k in ("temp_set", "reset_params", "capp_select"))

    # -1000 = probe not connected -> unavailable
    probe = entity_id(hass, "sensor", "probe_3_temperature")
    assert hass.states.get(probe).state == STATE_UNAVAILABLE
    assert hass.states.get(entity_id(hass, "binary_sensor", "compressor_running")).state == (
        STATE_ON
    )
    assert hass.states.get(entity_id(hass, "binary_sensor", "defrost")).state == STATE_OFF
    assert hass.states.get(entity_id(hass, "sensor", "compressor_state")).state == "active"


async def test_fjord_writes(hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry) -> None:
    """Setpoints are ints, operation modes map to DPS 5 / DPS 1, away to DPS 126."""
    await setup_entry(hass, fjord_entry)
    heater = entity_id(hass, "water_heater", "water_heater")

    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: heater, ATTR_TEMPERATURE: 52.4},
    )
    assert fjord_fake.writes[-1] == ("116", 52)
    assert isinstance(fjord_fake.writes[-1][1], int)

    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_OPERATION_MODE,
        {ATTR_ENTITY_ID: heater, ATTR_OPERATION_MODE: "boost"},
    )
    assert fjord_fake.writes[-1] == ("5", "Boost")

    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_OPERATION_MODE,
        {ATTR_ENTITY_ID: heater, ATTR_OPERATION_MODE: STATE_OFF},
    )
    assert fjord_fake.writes[-1] == ("1", False)
    assert hass.states.get(heater).state == STATE_OFF

    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_OPERATION_MODE,
        {ATTR_ENTITY_ID: heater, ATTR_OPERATION_MODE: "auto"},
    )
    assert fjord_fake.writes[-2:] == [("5", "Auto"), ("1", True)]

    await _call(
        hass,
        WATER_HEATER_DOMAIN,
        SERVICE_SET_AWAY_MODE,
        {ATTR_ENTITY_ID: heater, ATTR_AWAY_MODE: True},
    )
    assert fjord_fake.writes[-1] == ("126", True)

    await _call(
        hass,
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: entity_id(hass, "number", "heater_setpoint"), "value": 61.6},
    )
    assert fjord_fake.writes[-1] == ("118", 62)


async def test_fjord_energy_accumulation(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """Interval deltas accumulate into persisted total_increasing sensors."""
    await setup_entry(hass, fjord_entry)
    heater_energy = entity_id(hass, "sensor", "heater_energy")
    compressor_energy = entity_id(hass, "sensor", "compressor_energy")
    total = entity_id(hass, "sensor", "energy_total")
    # the status reply only seeds the accumulators
    assert float(hass.states.get(compressor_energy).state) == 0
    assert hass.states.get(heater_energy).attributes["state_class"] == "total_increasing"

    fjord_fake.push({159: 20})
    await wait_for(lambda: float(hass.states.get(heater_energy).state) == 0.02)
    fjord_fake.push({160: 130})
    await wait_for(lambda: float(hass.states.get(compressor_energy).state) == 0.13)
    assert float(hass.states.get(total).state) == pytest.approx(0.15)

    # identical push in the same 15-minute window is a duplicate
    coordinator = fjord_entry.runtime_data.coordinator
    seen: list = []
    coordinator.async_add_dps_listener(seen.append)
    fjord_fake.push({159: 20})
    await wait_for(lambda: bool(seen))
    assert coordinator.interval_energy_total("heater_energy") == 0.02

    # totals survive a reload (Store)
    assert await hass.config_entries.async_reload(fjord_entry.entry_id)
    await hass.async_block_till_done()
    assert fjord_entry.runtime_data.coordinator.interval_energy_total("heater_energy") == 0.02
    assert float(hass.states.get(heater_energy).state) == 0.02


async def test_fjord_fault(hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry) -> None:
    """DPS 155 is the error log (last fault); the problem sensor follows the compressor."""
    await setup_entry(hass, fjord_entry)
    fault = entity_id(hass, "sensor", "fault")
    problem = entity_id(hass, "binary_sensor", "fault_active")
    assert hass.states.get(fault).state == "err_none"
    fjord_fake.push({155: "ERR_23_LP"})
    await wait_for(lambda: hass.states.get(fault).state == "err_23_lp")
    # a logged fault is history, not a live problem
    assert hass.states.get(problem).state == STATE_OFF
    fjord_fake.push({114: "hp"})
    await wait_for(lambda: hass.states.get(problem).state == STATE_ON)
    fjord_fake.push({114: "lat"})
    await wait_for(lambda: hass.states.get(problem).state == STATE_OFF)


async def test_fjord_heater_heating(hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry) -> None:
    """The heater's "ma" state counts as running, like "active"."""
    await setup_entry(hass, fjord_entry)
    heater_state = entity_id(hass, "sensor", "heater_state")
    running = entity_id(hass, "binary_sensor", "heater_running")
    assert hass.states.get(running).state == STATE_OFF
    fjord_fake.push({115: "ma"})
    await wait_for(lambda: hass.states.get(heater_state).state == "ma")
    assert hass.states.get(running).state == STATE_ON
    fjord_fake.push({115: "enabled"})
    await wait_for(lambda: hass.states.get(running).state == STATE_OFF)


async def test_unique_ids_use_domain(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """All entities belong to the integration's single device."""
    await setup_entry(hass, aurora_entry)
    entries = er.async_entries_for_config_entry(er.async_get(hass), aurora_entry.entry_id)
    assert entries
    assert all(e.platform == DOMAIN and e.unique_id.startswith(DEVICE_ID) for e in entries)
    assert len({e.device_id for e in entries}) == 1
