"""Tests for the Tuya client, the coordinator and setup / unload."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, issue_registry as ir
import pytest

from custom_components.adlar_heatpump.const import DOMAIN, ISSUE_INVALID_KEY
from custom_components.adlar_heatpump.coordinator import (
    DpsUpdate,
    IntervalEnergyAccumulator,
)
from custom_components.adlar_heatpump.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.adlar_heatpump.tuya_client import (
    CannotConnect,
    InvalidKey,
    TuyaErrorKind,
    error_from_result,
    extract_dps,
    probe_versions,
    status_to_dps,
)

from .conftest import DEVICE_ID, HOST, LOCAL_KEY, FakeTuya, entity_id, setup_entry, wait_for

# ------------------------------------------------------------------ pure helpers


def test_extract_and_status_helpers() -> None:
    """DPS keys become ints; error dicts become typed exceptions."""
    assert extract_dps({"dps": {"1": True, "104": 10, "x": 1}}) == {1: True, 104: 10}
    assert extract_dps({"t": 1}) is None
    assert status_to_dps({"dps": {"2": "cold"}}) == {2: "cold"}
    with pytest.raises(CannotConnect):
        status_to_dps(None)
    with pytest.raises(InvalidKey):
        status_to_dps({"Err": "914", "Error": "Check device key or version"})
    assert error_from_result({"Err": "905"}).kind is TuyaErrorKind.CONNECTION
    assert error_from_result({"Err": "904"}).kind is TuyaErrorKind.KEY_OR_VERSION


def test_probe_versions() -> None:
    """Auto tries the preferred version first."""
    assert probe_versions("auto") == ("3.3", "3.4", "3.5")
    assert probe_versions("auto", "3.5") == ("3.5", "3.3", "3.4")
    assert probe_versions("3.4", "3.5") == ("3.4",)


def _t(minute: float) -> datetime:
    return datetime(2026, 1, 1, 12, 0, tzinfo=UTC) + timedelta(minutes=minute)


def test_interval_energy_accumulator() -> None:
    """Pushes count once per window; status replies never double count."""
    acc = IntervalEnergyAccumulator(15)
    # first value seen from a status reply only seeds
    assert not acc.update(0.11, _t(1), full=True)
    assert acc.total == 0
    # same value repeated by a status reply in the same window: ignored
    assert not acc.update(0.11, _t(5), full=True)
    # push of a new interval value
    assert acc.update(0.127, _t(15.1), full=False)
    # identical push repeated in the same window: duplicate
    assert not acc.update(0.127, _t(16), full=False)
    # status reply in a later window repeating the last counted value: ignored
    assert not acc.update(0.127, _t(29), full=True)
    # same value pushed again in a new window: real (steady) consumption
    assert acc.update(0.127, _t(30.1), full=False)
    # a status reply with a different value in a new window = missed push
    assert acc.update(0.2, _t(61), full=True)
    assert acc.total == pytest.approx(0.454)
    # invalid values are ignored
    assert not acc.update(-1, _t(80), full=False)
    restored = IntervalEnergyAccumulator.from_dict(acc.to_dict())
    assert restored.total == acc.total
    assert restored.last_value == acc.last_value
    assert restored.last_window == acc.last_window
    assert IntervalEnergyAccumulator.from_dict({"total": "x"}).total == 0


# ------------------------------------------------------------------ setup / runtime


async def test_setup_and_unload(hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry) -> None:
    """The entry loads after the first status and unloads cleanly."""
    await setup_entry(hass, aurora_entry)
    assert aurora_entry.state is ConfigEntryState.LOADED
    coordinator = aurora_entry.runtime_data.coordinator
    assert coordinator.connected
    assert coordinator.get_value("mode") == "heating_and_hot_water"

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, DEVICE_ID), aurora_entry.entry_id
    )
    assert device is not None
    assert device.sw_version == "v4.3.3"
    assert device.manufacturer == "Adlar"

    assert await hass.config_entries.async_unload(aurora_entry.entry_id)
    assert aurora_entry.state is ConfigEntryState.NOT_LOADED
    assert not coordinator.connected


async def test_setup_not_ready(hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry) -> None:
    """An unreachable device makes setup retry."""
    aurora_fake.status_error = {"Err": "905", "Error": "Offline"}
    await setup_entry(hass, aurora_entry)
    assert aurora_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_invalid_key_creates_issue(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """A decrypt / version error raises a repair issue."""
    aurora_fake.accepted_versions = set()
    await setup_entry(hass, aurora_entry)
    assert aurora_entry.state is ConfigEntryState.SETUP_RETRY
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, f"{ISSUE_INVALID_KEY}_{aurora_entry.entry_id}"
    )
    assert issue is not None
    assert issue.translation_key == ISSUE_INVALID_KEY


async def test_push_updates_state_and_listeners(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Pushed DPS reach entities and DPS listeners."""
    await setup_entry(hass, aurora_entry)
    coordinator = aurora_entry.runtime_data.coordinator
    updates: list[DpsUpdate] = []
    unsub = coordinator.async_add_dps_listener(updates.append)

    sensor = entity_id(hass, "sensor", "inlet_temperature")
    assert hass.states.get(sensor).state == "30"

    aurora_fake.push({21: 31, 104: 12000})
    await wait_for(lambda: hass.states.get(sensor).state == "31")
    assert hass.states.get(entity_id(hass, "sensor", "electric_power")).state == "1200.0"
    assert updates
    assert updates[-1].changed == {21: 31, 104: 12000}
    assert not updates[-1].full
    assert updates[-1].state[2] == "heating_and_hot_water"

    # identical push: listeners still get it, nothing changed
    aurora_fake.push({21: 31})
    await wait_for(lambda: len(updates) >= 2)
    assert updates[-1].changed == {}
    unsub()


async def test_connection_loss_and_recovery(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Entities become unavailable when reconnecting fails and recover afterwards."""
    await setup_entry(hass, aurora_entry)
    sensor = entity_id(hass, "sensor", "inlet_temperature")
    client = aurora_entry.runtime_data.client

    aurora_fake.receive_error = {"Err": "901", "Error": "Network Error"}
    aurora_fake.status_error = {"Err": "905", "Error": "Offline"}
    await wait_for(lambda: not client.connected)
    # first retry after 1 s fails -> unavailable
    await wait_for(lambda: hass.states.get(sensor).state == STATE_UNAVAILABLE, timeout=5)

    aurora_fake.receive_error = None
    aurora_fake.status_error = None
    aurora_fake.status_dps["21"] = 33
    await wait_for(lambda: hass.states.get(sensor).state == "33", timeout=15)
    assert client.connected
    assert client.reconnects >= 1


async def test_never_concurrent_calls(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Writes and the receive loop never call tinytuya concurrently."""
    await setup_entry(hass, aurora_entry)
    coordinator = aurora_entry.runtime_data.coordinator
    for value in range(30, 40):
        await coordinator.async_write_raw({4: value})
        aurora_fake.push({21: value})
    await wait_for(lambda: coordinator.get_raw(21) == 39)
    assert aurora_fake.max_concurrent_calls == 1


async def test_diagnostics_redacts(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry
) -> None:
    """Credentials and address are redacted."""
    await setup_entry(hass, aurora_entry)
    diag = await async_get_config_entry_diagnostics(hass, aurora_entry)
    text = str(diag)
    assert LOCAL_KEY not in text
    assert DEVICE_ID not in text
    assert HOST not in text
    assert diag["profile"] == "aurora"
    assert diag["dps"]["2"] == "heating_and_hot_water"
    assert diag["connection"]["connected"] is True
