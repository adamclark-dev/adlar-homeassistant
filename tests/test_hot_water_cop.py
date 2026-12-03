"""Hot water COP estimate entities (Fjord) and their persistence."""

from __future__ import annotations

from typing import Any

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.smart.const import smart_store_key

from .conftest import DEVICE_ID, FakeTuya, entity_id, make_entry, setup_entry

KEYS = ("hot_water_cop_last_cycle", "hot_water_cop_7d", "hot_water_heat_delivered")


async def test_sensors_for_fjord(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry: MockConfigEntry
) -> None:
    """Fjord Pro gets the three hot water COP sensors (unknown until a cycle counted)."""
    await setup_entry(hass, fjord_entry)
    last = hass.states.get(entity_id(hass, "sensor", "hot_water_cop_last_cycle"))
    assert last.state == STATE_UNKNOWN
    assert last.attributes["tank_volume_l"] == 200
    assert hass.states.get(entity_id(hass, "sensor", "hot_water_cop_7d")).state == STATE_UNKNOWN
    delivered = hass.states.get(entity_id(hass, "sensor", "hot_water_heat_delivered"))
    assert float(delivered.state) == 0
    assert delivered.attributes["device_class"] == "energy"
    assert delivered.attributes["state_class"] == "total_increasing"
    manager = fjord_entry.runtime_data.smart
    assert manager.hot_water_cop is not None
    assert manager.diagnostics()["hot_water_cop"]["state"] == "idle"


async def test_no_sensors_for_aurora(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry
) -> None:
    """Aurora has a real COP: no hot water estimate."""
    await setup_entry(hass, aurora_entry)
    registry = er.async_get(hass)
    for key in KEYS:
        assert registry.async_get_entity_id("sensor", DOMAIN, f"{DEVICE_ID}_{key}") is None
    assert aurora_entry.runtime_data.smart.hot_water_cop is None


async def test_restored_cycles(
    hass: HomeAssistant, fjord_fake: FakeTuya, hass_storage: dict[str, Any]
) -> None:
    """Accepted cycles and the heat total survive a restart (tank volume from the options)."""
    base = make_entry("fjord_pro", "3.5")
    entry = MockConfigEntry(
        domain=base.domain,
        title=base.title,
        unique_id=base.unique_id,
        data=dict(base.data),
        options={"hot_water": {"tank_volume_l": 150}},
    )
    now_ms = dt_util.utcnow().timestamp() * 1000
    hour = 3_600_000
    cycles = [
        {
            "start_ms": now_ms - 26 * hour,
            "end_ms": now_ms - 25 * hour,
            "temp_start": 44,
            "temp_end": 54,
            "heat_kwh": 1.744,
            "electricity_kwh": 0.6,
            "cop": 1.744 / 0.6,
        },
        {
            "start_ms": now_ms - 2 * hour,
            "end_ms": now_ms - hour,
            "temp_start": 45,
            "temp_end": 55,
            "heat_kwh": 1.744,
            "electricity_kwh": 0.5,
            "cop": 1.744 / 0.5,
        },
    ]
    hass_storage[smart_store_key(entry.entry_id)] = {
        "version": 1,
        "minor_version": 1,
        "key": smart_store_key(entry.entry_id),
        "data": {
            "hot_water_cop": {
                "cycles": cycles,
                "heat_delivered_kwh": 12.5,
                "rejected": {"heater": 1},
            }
        },
    }
    await setup_entry(hass, entry)
    last = hass.states.get(entity_id(hass, "sensor", "hot_water_cop_last_cycle"))
    assert float(last.state) == pytest.approx(3.49)
    assert last.attributes["heat_kwh"] == 1.744
    assert last.attributes["electricity_kwh"] == 0.5
    assert last.attributes["temperature_rise"] == 10
    assert last.attributes["duration_min"] == 60
    assert last.attributes["tank_volume_l"] == 150
    assert "ended_at" in last.attributes
    week = hass.states.get(entity_id(hass, "sensor", "hot_water_cop_7d"))
    assert float(week.state) == pytest.approx(round(3.488 / 1.1, 2))
    assert week.attributes["cycles"] == 2
    delivered = hass.states.get(entity_id(hass, "sensor", "hot_water_heat_delivered"))
    assert float(delivered.state) == pytest.approx(12.5)
    assert entry.runtime_data.smart.diagnostics()["hot_water_cop"]["rejected"] == {"heater": 1}
