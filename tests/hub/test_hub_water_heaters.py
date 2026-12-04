"""Integration tests of the Fjord water heaters in the hub status (0.9.0, read only)."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import PropertyMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DOMAIN,
)
from custom_components.adlar_heatpump.hub.manager import HubManager
from custom_components.adlar_heatpump.tuya_client import TuyaLocalClient

from ..conftest import (
    AURORA_STATUS,
    DEVICE_ID,
    FJORD_STATUS,
    LOCAL_KEY,
    FakeTuya,
    FakeTuyaDevice,
    make_entry,
    setup_entry,
)

FJORD_ID = "bf0000000000fjordabc"


@pytest.fixture
def fakes() -> Generator[dict[str, FakeTuya]]:
    """Fake Aurora and Fjord Pro devices, chosen by device id."""
    devices = {DEVICE_ID: FakeTuya(AURORA_STATUS), FJORD_ID: FakeTuya(FJORD_STATUS)}

    def _factory(
        dev_id: str,
        address: str | None = None,
        local_key: str = "",
        version: float = 3.3,
        **kwargs: Any,
    ) -> FakeTuyaDevice:
        return FakeTuyaDevice(devices[dev_id], dev_id, address or "", local_key, version, **kwargs)

    with patch(
        "custom_components.adlar_heatpump.tuya_client.tinytuya.Device", side_effect=_factory
    ):
        yield devices


def _fjord_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Hot water",
        unique_id=FJORD_ID,
        data={
            "host": "192.168.1.51",
            CONF_DEVICE_ID: FJORD_ID,
            CONF_LOCAL_KEY: LOCAL_KEY,
            CONF_MODEL: "fjord_pro",
            CONF_PROTOCOL_VERSION: "3.5",
        },
    )


def _hub(entry: MockConfigEntry) -> HubManager:
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    return hub


async def test_status_lists_fjord_water_heaters(
    hass: HomeAssistant, fakes: dict[str, FakeTuya]
) -> None:
    """A Fjord next to an Aurora shows up read only; nulls when disconnected; gone on unload."""
    aurora = make_entry("aurora")
    await setup_entry(hass, aurora)
    hub = _hub(aurora)
    assert hub.status()["water_heaters"] == []

    pushes: list[None] = []
    hub.async_add_status_listener(lambda: pushes.append(None))
    fjord = _fjord_entry()
    await setup_entry(hass, fjord)
    assert fjord.runtime_data.hub is None
    assert pushes  # the newly loaded entry pushed the status

    heaters = hub.status()["water_heaters"]
    assert len(heaters) == 1
    heater = heaters[0]
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, FJORD_ID), fjord.entry_id)
    assert device is not None
    assert {k: heater[k] for k in ("entry_id", "title", "model", "device_id")} == {
        "entry_id": fjord.entry_id,
        "title": "Hot water",
        "model": "Fjord Pro",
        "device_id": device.id,
    }
    assert heater["available"] is True
    assert heater["power"] is True
    assert heater["work_mode"] == "eco"
    assert heater["water_temp"] == 47.0
    assert heater["setpoint"] == 52.0
    assert heater["compressor_running"] is True
    assert heater["heater_running"] is False
    assert heater["defrost"] is False
    assert heater["fault_active"] is False
    assert heater["fault"] is None
    entities = heater["entities"]
    assert entities["water_heater"] is not None and entities["water_heater"].startswith(
        "water_heater."
    )
    assert entities["water_temp"] is not None
    assert entities["setpoint"] is None  # the setpoint is part of the water heater entity
    assert set(entities) == {
        "water_heater",
        "water_temp",
        "setpoint",
        "power",
        "energy",
        "energy_today",
        "cost_today",
        "cop_7d",
    }
    # the hub never wrote to the Fjord
    assert fakes[FJORD_ID].writes == []

    # a Fjord coordinator update pushes the status
    pushes.clear()
    fjord.runtime_data.coordinator.async_update_listeners()
    assert pushes

    # disconnected: live values are null
    with patch.object(TuyaLocalClient, "connected", new_callable=PropertyMock, return_value=False):
        heater = hub.status()["water_heaters"][0]
    assert heater["available"] is False
    assert heater["water_temp"] is None and heater["power"] is None
    assert heater["work_mode"] is None and heater["power_w"] is None

    # unloading the Fjord removes it
    assert await hass.config_entries.async_unload(fjord.entry_id)
    await hass.async_block_till_done()
    assert hub.status()["water_heaters"] == []
