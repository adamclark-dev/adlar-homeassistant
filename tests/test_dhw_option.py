"""The Aurora option "This heat pump heats a hot water tank" (no-DHW installations)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    HVACMode,
)
from homeassistant.components.select import (
    ATTR_OPTIONS,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_OPTION, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    CONF_HOT_WATER_TANK,
    DOMAIN,
    SECTION_CONNECTION,
    SECTION_INSTALLATION,
)
from custom_components.adlar_heatpump.profiles import AURORA, FJORD_PRO, dhw_enabled

from .conftest import DEVICE_ID, FakeTuya, entity_id, make_entry, setup_entry

# (platform, unique-id key) of every entity that only exists with a hot water tank
DHW_ENTITIES = (
    ("water_heater", "water_heater"),
    ("sensor", "tank_temperature"),
    ("select", "hot_water_curve"),
    ("sensor", "hot_water_available"),
    ("sensor", "showers_available"),
    ("sensor", "hot_water_energy_stored"),
)
HOT_WATER_MODES = {
    "hot_water",
    "cold_and_hot_water",
    "heating_and_hot_water",
    "floor_heating_and_hot_water",
}


def _registry_id(hass: HomeAssistant, platform: str, key: str) -> str | None:
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}")


async def _options_form(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    return dict(result)


def _sections(result: dict[str, Any]) -> set[str]:
    return {str(key) for key in result["data_schema"].schema}


async def _set_tank(hass: HomeAssistant, entry: MockConfigEntry, on: bool) -> None:
    """Change the option through the options flow (which reloads the entry)."""
    result = await _options_form(hass, entry)
    result = dict(
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            {SECTION_CONNECTION: {}, SECTION_INSTALLATION: {CONF_HOT_WATER_TANK: on}},
        )
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def _no_tank_entry() -> MockConfigEntry:
    entry = make_entry("aurora", "3.3")
    return MockConfigEntry(
        domain=entry.domain,
        title=entry.title,
        unique_id=entry.unique_id,
        data=dict(entry.data),
        options={SECTION_INSTALLATION: {CONF_HOT_WATER_TANK: False}},
    )


def test_dhw_enabled_helper() -> None:
    """Only space-heating + DHW profiles have the option; it defaults to on."""
    assert AURORA.dhw_optional
    assert not FJORD_PRO.dhw_optional
    assert dhw_enabled(AURORA, {})
    assert dhw_enabled(AURORA, {SECTION_INSTALLATION: {CONF_HOT_WATER_TANK: True}})
    assert not dhw_enabled(AURORA, {SECTION_INSTALLATION: {CONF_HOT_WATER_TANK: False}})
    # the option is ignored for hot-water-only profiles
    assert dhw_enabled(FJORD_PRO, {SECTION_INSTALLATION: {CONF_HOT_WATER_TANK: False}})
    dhw_only = {defn.key for defn in AURORA.dps if defn.dhw_only}
    assert dhw_only == {"hot_water_curve", "hot_water_target_temperature", "tank_temperature"}


async def test_option_shown_for_aurora_only(hass: HomeAssistant) -> None:
    """Aurora shows the installation section; Fjord does not."""
    aurora = make_entry("aurora", "3.3")
    aurora.add_to_hass(hass)
    sections = _sections(await _options_form(hass, aurora))
    assert SECTION_INSTALLATION in sections
    assert "hot_water" in sections

    fjord = make_entry("fjord_pro", "3.5")
    fjord.add_to_hass(hass)
    sections = _sections(await _options_form(hass, fjord))
    assert SECTION_INSTALLATION not in sections
    assert "hot_water" in sections


async def test_hot_water_section_hidden_when_off(hass: HomeAssistant) -> None:
    """Without a tank the hot water estimate options are hidden."""
    entry = _no_tank_entry()
    entry.add_to_hass(hass)
    sections = _sections(await _options_form(hass, entry))
    assert SECTION_INSTALLATION in sections
    assert "hot_water" not in sections


async def test_toggle_removes_and_restores_entities(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Off removes the DHW entities (registry included); on brings them back unchanged."""
    entry = make_entry("aurora", "3.3")
    await setup_entry(hass, entry)
    before = {item: _registry_id(hass, *item) for item in DHW_ENTITIES}
    assert all(before.values())
    climate = entity_id(hass, "climate", "climate")
    heating_curve = entity_id(hass, "select", "heating_curve")
    writes = len(aurora_fake.writes)

    await _set_tank(hass, entry, on=False)
    for item in DHW_ENTITIES:
        assert _registry_id(hass, *item) is None, item
        assert hass.states.get(before[item] or "") is None, item
    # everything else is untouched
    assert entity_id(hass, "climate", "climate") == climate
    assert entity_id(hass, "select", "heating_curve") == heating_curve
    assert entity_id(hass, "sensor", "inlet_temperature")
    # changing the option writes nothing to the device
    assert len(aurora_fake.writes) == writes

    await _set_tank(hass, entry, on=True)
    after = {item: _registry_id(hass, *item) for item in DHW_ENTITIES}
    assert after == before
    assert hass.states.get(entity_id(hass, "water_heater", "water_heater")) is not None
    assert len(aurora_fake.writes) == writes


async def test_no_tank_modes(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The mode select drops hot water modes; climate writes never include hot water."""
    entry = _no_tank_entry()
    await setup_entry(hass, entry)
    for item in DHW_ENTITIES:
        assert _registry_id(hass, *item) is None, item

    mode = entity_id(hass, "select", "mode")
    state = hass.states.get(mode)
    assert state is not None
    assert set(state.attributes[ATTR_OPTIONS]) == {"cold", "heating", "floor_heating"}
    # the device is still in "heating_and_hot_water": shown as unknown, not a crash
    assert state.state == STATE_UNKNOWN
    climate = entity_id(hass, "climate", "climate")
    assert hass.states.get(climate).state == HVACMode.HEAT

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: mode, ATTR_OPTION: "heating_and_hot_water"},
            blocking=True,
        )

    # a climate change composes the mode without hot water
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_HVAC_MODE: HVACMode.COOL},
        blocking=True,
    )
    assert aurora_fake.writes[-1] == ("2", "cold")
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_HVAC_MODE: HVACMode.HEAT},
        blocking=True,
    )
    assert aurora_fake.writes[-1] == ("2", "heating")
    # off powers the unit off instead of selecting the hot-water-only mode
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: climate, ATTR_HVAC_MODE: HVACMode.OFF},
        blocking=True,
    )
    assert aurora_fake.writes[-1] == ("1", False)
    assert not any(value in HOT_WATER_MODES for _, value in aurora_fake.writes)
