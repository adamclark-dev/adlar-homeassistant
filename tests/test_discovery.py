"""Tests of following the heat pump to a new IP address (UDP broadcast rediscovery)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.adlar_heatpump import discovery
from custom_components.adlar_heatpump.const import DOMAIN, ISSUE_DEVICE_UNREACHABLE
from custom_components.adlar_heatpump.diagnostics import async_get_config_entry_diagnostics

from .conftest import DEVICE_ID, HOST, NOT_FOUND, FakeTuya, setup_entry, wait_for

NEW_HOST = "192.168.1.88"
FOUND = {"ip": NEW_HOST, "version": "3.3", "id": DEVICE_ID, "data": {}}


def _issue(hass: HomeAssistant, entry: MockConfigEntry) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(
        DOMAIN, f"{ISSUE_DEVICE_UNREACHABLE}_{entry.entry_id}"
    )


async def _advance(hass: HomeAssistant, seconds: float = 400) -> None:
    """Fire the reconnect timers (backoff is at most 300 s) without real waiting."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def _fail_until_scanned(
    hass: HomeAssistant, entry: MockConfigEntry, find_device: MagicMock, calls: int = 1
) -> None:
    client = entry.runtime_data.client
    await wait_for(lambda: not client.connected)
    for _ in range(10):
        if find_device.call_count >= calls:
            break
        await _advance(hass)
        await asyncio.sleep(0.05)  # the scan runs in a background task + executor
    await wait_for(lambda: find_device.call_count >= calls)
    assert find_device.call_count == calls


async def test_ip_change_followed(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Repeated connection errors -> scan -> new address stored and reconnected."""
    find_device.return_value = dict(FOUND)
    await setup_entry(hass, aurora_entry)
    client = aurora_entry.runtime_data.client
    assert client.connected
    find_device.assert_not_called()

    aurora_fake.reachable_host = NEW_HOST  # DHCP gave the unit a new address
    await _fail_until_scanned(hass, aurora_entry, find_device)
    find_device.assert_called_once_with(dev_id=DEVICE_ID)
    await wait_for(lambda: client.connected)
    assert client.host == NEW_HOST
    assert aurora_entry.data[CONF_HOST] == NEW_HOST
    assert aurora_entry.state is ConfigEntryState.LOADED

    rediscovery = aurora_entry.runtime_data.rediscovery
    assert rediscovery is not None
    assert rediscovery.ip_changes == 1
    assert rediscovery.last_result == "found_new_ip"
    diagnostics = await async_get_config_entry_diagnostics(hass, aurora_entry)
    assert diagnostics["rediscovery"]["ip_changes"] == 1
    assert NEW_HOST not in str(diagnostics)


async def test_not_found_raises_issue_after_30_minutes(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Unreachable and not found: a warning issue after 30 min, removed on reconnect."""
    await setup_entry(hass, aurora_entry)
    aurora_fake.reachable_host = "192.168.1.250"  # the unit is gone
    await _fail_until_scanned(hass, aurora_entry, find_device)
    rediscovery = aurora_entry.runtime_data.rediscovery
    assert rediscovery is not None
    assert rediscovery.last_result == "not_found"
    assert _issue(hass, aurora_entry) is None  # not 30 minutes yet

    assert rediscovery.unreachable_since is not None
    rediscovery.unreachable_since -= timedelta(minutes=31)
    await _advance(hass)
    issue = _issue(hass, aurora_entry)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert not issue.is_fixable
    assert issue.translation_placeholders == {"name": aurora_entry.title, "minutes": "30"}

    aurora_fake.reachable_host = None  # back online at its address
    client = aurora_entry.runtime_data.client
    for _ in range(5):
        if client.connected:
            break
        await _advance(hass)
    await wait_for(lambda: client.connected)
    assert _issue(hass, aurora_entry) is None
    assert aurora_entry.data[CONF_HOST] == HOST


async def test_issue_removed_on_unload(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Unloading the entry removes the unreachable issue."""
    await setup_entry(hass, aurora_entry)
    aurora_fake.reachable_host = "192.168.1.250"
    await _fail_until_scanned(hass, aurora_entry, find_device)
    rediscovery = aurora_entry.runtime_data.rediscovery
    assert rediscovery is not None and rediscovery.unreachable_since is not None
    rediscovery.unreachable_since -= timedelta(minutes=31)
    await _advance(hass)
    assert _issue(hass, aurora_entry) is not None
    assert await hass.config_entries.async_unload(aurora_entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, aurora_entry) is None


async def test_scan_rate_limited(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """At most one scan per 10 minutes per device."""
    await setup_entry(hass, aurora_entry)
    aurora_fake.reachable_host = "192.168.1.250"
    await _fail_until_scanned(hass, aurora_entry, find_device)
    for _ in range(4):
        await _advance(hass)
    assert find_device.call_count == 1

    # 10 minutes later (monotonic clock) the next failure scans again
    discovery._LAST_SCAN[DEVICE_ID] -= 601
    await _fail_until_scanned(hass, aurora_entry, find_device, calls=2)


async def test_key_errors_do_not_scan(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Decrypt / version errors are not an address problem."""
    await setup_entry(hass, aurora_entry)
    client = aurora_entry.runtime_data.client
    aurora_fake.accepted_versions = set()
    aurora_fake.receive_error = {"Err": "914", "Error": "Check device key or version"}
    await wait_for(lambda: not client.connected)
    for _ in range(5):
        await _advance(hass)
    assert client.key_failures >= 3
    assert client.connection_failures == 0
    find_device.assert_not_called()
    assert _issue(hass, aurora_entry) is None


async def test_setup_finds_new_address(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Setup: unreachable at the stored address, found at a new one -> set up there."""
    aurora_fake.reachable_host = NEW_HOST
    find_device.return_value = dict(FOUND)
    await setup_entry(hass, aurora_entry)
    assert aurora_entry.state is ConfigEntryState.LOADED
    assert aurora_entry.data[CONF_HOST] == NEW_HOST
    assert aurora_entry.runtime_data.client.host == NEW_HOST
    find_device.assert_called_once_with(dev_id=DEVICE_ID)


async def test_setup_not_found_retries(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Setup: not found on the network -> setup retry, address unchanged."""
    aurora_fake.reachable_host = NEW_HOST
    find_device.return_value = dict(NOT_FOUND)
    await setup_entry(hass, aurora_entry)
    assert aurora_entry.state is ConfigEntryState.SETUP_RETRY
    assert aurora_entry.data[CONF_HOST] == HOST
    find_device.assert_called_once_with(dev_id=DEVICE_ID)


async def test_setup_key_error_does_not_scan(
    hass: HomeAssistant, aurora_fake: FakeTuya, aurora_entry: MockConfigEntry, find_device
) -> None:
    """Setup: a key / version error never starts a scan."""
    aurora_fake.accepted_versions = set()
    await setup_entry(hass, aurora_entry)
    assert aurora_entry.state is ConfigEntryState.SETUP_RETRY
    find_device.assert_not_called()
