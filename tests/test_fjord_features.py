"""Tests of the 0.3.0 Fjord features: power, repairs, fault events, disinfection, hot water."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.adlar_heatpump.const import DOMAIN, EVENT_ADLAR
from custom_components.adlar_heatpump.problems import issue_id

from .conftest import (
    DEVICE_ID,
    FJORD_STATUS,
    FakeTuya,
    entity_id,
    make_entry,
    setup_entry,
    wait_for,
)


def _capture(hass: HomeAssistant) -> list[Event]:
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ADLAR, events.append)
    return events


def _issue(hass: HomeAssistant, key: str, entry: MockConfigEntry) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id(key, entry.entry_id))


def _float(hass: HomeAssistant, entity: str) -> float:
    return float(hass.states.get(entity).state)


# ------------------------------------------------------------------ power


async def test_power_sensors_from_interval_pushes(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """Counted 15-minute deltas become W (kWh × 4000); stale intervals report 0 W."""
    await setup_entry(hass, fjord_entry)
    heater = entity_id(hass, "sensor", "heater_power")
    compressor = entity_id(hass, "sensor", "compressor_power")
    total = entity_id(hass, "sensor", "total_power")
    # the status reply only seeds the accumulators: no interval counted yet
    assert hass.states.get(total).state == STATE_UNKNOWN
    assert hass.states.get(total).attributes["unit_of_measurement"] == "W"

    fjord_fake.push({159: 20})
    await wait_for(lambda: hass.states.get(heater).state == "80.0")
    assert _float(hass, total) == 80.0
    fjord_fake.push({160: 130})
    await wait_for(lambda: hass.states.get(compressor).state == "520.0")
    assert _float(hass, total) == 600.0

    coordinator = fjord_entry.runtime_data.coordinator
    later = dt_util.utcnow() + timedelta(minutes=21)
    assert coordinator.interval_power("energy_total", later) == 0
    assert coordinator.interval_power("heater_energy", later) == 0


async def test_fjord_cost_per_interval(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """Measured power and cost work from the device intervals once a price is set."""
    price = "sensor.electricity_price"
    hass.states.async_set(price, "0.25", {"unit_of_measurement": "GBP/kWh"})
    entry = _fjord_entry(
        {
            "sources": {"electricity_price_entity": price},
            "pricing": {"price_calculation_mode": "market", "vat_percentage": 0},
        }
    )
    await setup_entry(hass, entry)
    cost = entity_id(hass, "sensor", "energy_cost_daily")
    measured = entity_id(hass, "sensor", "measured_power")
    fjord_fake.push({160: 130})
    await wait_for(lambda: hass.states.get(measured).state not in (STATE_UNKNOWN, None))
    assert _float(hass, measured) == 520
    await wait_for(lambda: _float(hass, cost) == pytest.approx(0.0325))
    # a duplicate push in the same window is neither energy nor cost
    fjord_fake.push({160: 130})
    await asyncio.sleep(0.2)
    assert _float(hass, cost) == pytest.approx(0.0325)


# ------------------------------------------------------------------ states and events


@pytest.mark.parametrize("state", ["ma", "tc", "ta", "active"])
async def test_heater_running_states(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry, state: str
) -> None:
    """The electric heater runs in active, ma and both backup modes."""
    await setup_entry(hass, fjord_entry)
    running = entity_id(hass, "binary_sensor", "heater_running")
    assert hass.states.get(running).state == STATE_OFF
    fjord_fake.push({115: state})
    await wait_for(lambda: hass.states.get(running).state == STATE_ON)


async def test_fault_log_event_not_on_initial_status(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """DPS 155 fires fault_detected on a runtime change, never for the first value."""
    fjord_fake.status_dps["155"] = "ERR_24_HP"
    events = _capture(hass)
    await setup_entry(hass, fjord_entry)
    assert not [e for e in events if e.data["type"] == "fault_detected"]

    fjord_fake.push({155: "ERR_24_HP"})  # unchanged
    fjord_fake.push({155: "ERR_23_LP"})
    await wait_for(lambda: any(e.data["type"] == "fault_detected" for e in events))
    fault_events = [e for e in events if e.data["type"] == "fault_detected"]
    assert len(fault_events) == 1
    assert fault_events[0].data["code"] == "ERR_23_LP"
    assert fault_events[0].data["message"] == "Low pressure protection"
    assert fault_events[0].data["entry_id"] == fjord_entry.entry_id

    fjord_fake.push({155: "ERR_NONE"})
    await wait_for(lambda: fjord_entry.runtime_data.coordinator.get_raw(155) == "ERR_NONE")
    assert len([e for e in events if e.data["type"] == "fault_detected"]) == 1


async def test_compressor_protection_issue_lifecycle(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """Low pressure raises an error issue and an event; it clears when the compressor runs."""
    events = _capture(hass)
    await setup_entry(hass, fjord_entry)
    assert _issue(hass, "compressor_protection", fjord_entry) is None

    fjord_fake.push({114: "lp"})
    await wait_for(lambda: _issue(hass, "compressor_protection", fjord_entry) is not None)
    issue = _issue(hass, "compressor_protection", fjord_entry)
    assert issue is not None
    assert issue.severity == ir.IssueSeverity.ERROR
    assert not issue.is_fixable
    # one issue id per entry; the translation key carries the reason and its advice
    assert issue.translation_key == "compressor_protection_lp"
    assert issue.translation_placeholders == {"name": fjord_entry.title}
    event = next(e for e in events if e.data["type"] == "fault_detected")
    assert event.data["source"] == "compressor"
    assert event.data["code"] == "lp"
    assert hass.states.get(entity_id(hass, "binary_sensor", "fault_active")).state == STATE_ON

    fjord_fake.push({114: "hp"})
    await wait_for(
        lambda: (
            _issue(hass, "compressor_protection", fjord_entry).translation_key
            == "compressor_protection_hp"
        )
    )
    hp_event = [e for e in events if e.data["type"] == "fault_detected"][-1]
    assert hp_event.data["message"] == "Stopped: high pressure"

    fjord_fake.push({114: "active"})
    await wait_for(lambda: _issue(hass, "compressor_protection", fjord_entry) is None)


# ------------------------------------------------------------------ electric-only repair


def _report(fake: FakeTuya, dps: dict[int, Any]) -> None:
    """Push DPS and keep them in the status reply (timers may trigger a status refresh)."""
    fake.status_dps.update({str(dp): value for dp, value in dps.items()})
    fake.push(dps)


async def _advance(hass: HomeAssistant, minutes: float) -> None:
    """Fire the timers due within the next ``minutes`` (no real waiting)."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=minutes))
    await hass.async_block_till_done()


async def _electric_only(hass: HomeAssistant, fake: FakeTuya, entry: MockConfigEntry) -> None:
    await setup_entry(hass, entry)
    _report(fake, {111: False, 112: True})
    await wait_for(lambda: entry.runtime_data.coordinator.get_raw(111) is False)
    await _advance(hass, 31)
    assert _issue(hass, "electric_only_heating", entry) is not None


async def test_electric_only_issue_lifecycle(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """Raised after the delay, cleared when the heat pump is enabled again and on unload."""
    await _electric_only(hass, fjord_fake, fjord_entry)
    issue = _issue(hass, "electric_only_heating", fjord_entry)
    assert issue is not None
    assert issue.severity == ir.IssueSeverity.WARNING
    assert issue.is_fixable
    assert issue.translation_placeholders == {"name": fjord_entry.title}

    _report(fjord_fake, {111: True})
    await wait_for(lambda: _issue(hass, "electric_only_heating", fjord_entry) is None)

    _report(fjord_fake, {111: False})
    await wait_for(lambda: fjord_entry.runtime_data.coordinator.get_raw(111) is False)
    await _advance(hass, 31)
    assert _issue(hass, "electric_only_heating", fjord_entry) is not None
    assert await hass.config_entries.async_unload(fjord_entry.entry_id)
    await hass.async_block_till_done()
    assert _issue(hass, "electric_only_heating", fjord_entry) is None


async def test_electric_only_not_raised_before_delay(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """A short electric-only period does not raise the issue."""
    await setup_entry(hass, fjord_entry)
    _report(fjord_fake, {111: False, 112: True})
    await wait_for(lambda: fjord_entry.runtime_data.coordinator.get_raw(111) is False)
    await _advance(hass, 29)
    assert _issue(hass, "electric_only_heating", fjord_entry) is None
    _report(fjord_fake, {111: True})
    await wait_for(lambda: fjord_entry.runtime_data.coordinator.get_raw(111) is True)
    await _advance(hass, 31)
    assert _issue(hass, "electric_only_heating", fjord_entry) is None


async def _start_fix_flow(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    assert await async_setup_component(hass, "repairs", {})
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_init(
        DOMAIN, context={"issue_id": issue_id("electric_only_heating", entry.entry_id)}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "confirm"
    assert result["description_placeholders"] == {"name": entry.title}
    return dict(result)


async def test_electric_only_fix_flow(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """The fix writes DPS 111 = True and waits for the device to confirm it."""
    await _electric_only(hass, fjord_fake, fjord_entry)
    result = await _start_fix_flow(hass, fjord_entry)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    fjord_fake.writes.clear()
    task = hass.async_create_task(manager.async_configure(result["flow_id"], {}))
    await wait_for(lambda: ("111", True) in fjord_fake.writes)
    fjord_fake.push({111: True})
    result = await task
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert _issue(hass, "electric_only_heating", fjord_entry) is None


async def test_electric_only_fix_flow_not_confirmed(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """Without a device confirmation the flow aborts."""
    await _electric_only(hass, fjord_fake, fjord_entry)
    result = await _start_fix_flow(hass, fjord_entry)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    with patch("custom_components.adlar_heatpump.repairs.CONFIRM_TIMEOUT", 0.1):
        result = await manager.async_configure(result["flow_id"], {})
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "not_confirmed"


async def test_electric_only_fix_flow_unreachable(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """A disconnected device aborts the fix."""
    await _electric_only(hass, fjord_fake, fjord_entry)
    result = await _start_fix_flow(hass, fjord_entry)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    client = fjord_entry.runtime_data.client
    with patch.object(type(client), "connected", new=property(lambda _self: False)):
        result = await manager.async_configure(result["flow_id"], {})
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "device_unavailable"


# ------------------------------------------------------------------ disinfection


async def test_disinfection_button_and_last_timestamp(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """The button writes DPS 129; the end of a running disinfection is timestamped."""
    await setup_entry(hass, fjord_entry)
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: entity_id(hass, "button", "start_disinfection")},
        blocking=True,
    )
    assert fjord_fake.writes[-1] == ("129", True)

    last = entity_id(hass, "sensor", "last_disinfection")
    assert hass.states.get(last).state == STATE_UNKNOWN
    fjord_fake.push({128: "active"})
    state = entity_id(hass, "sensor", "disinfection_state")
    await wait_for(lambda: hass.states.get(state).state == "active")
    assert hass.states.get(last).state == STATE_UNKNOWN
    before = dt_util.utcnow()
    fjord_fake.push({128: "enabled"})
    await wait_for(lambda: hass.states.get(last).state != STATE_UNKNOWN)
    stamp = dt_util.parse_datetime(hass.states.get(last).state)
    assert stamp is not None and stamp >= before - timedelta(seconds=1)


async def test_raw_disinfection_switch_hidden_by_default(
    hass: HomeAssistant, fjord_fake: FakeTuya, fjord_entry
) -> None:
    """Rarely needed Fjord entities are disabled by default."""
    await setup_entry(hass, fjord_entry)
    registry = er.async_get(hass)
    for platform, key in (
        ("switch", "disinfection"),
        ("number", "compressor_differential"),
        ("number", "heater_differential"),
        ("sensor", "fan_state"),
        ("sensor", "probe_3_temperature"),
    ):
        entry_id = registry.async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}")
        assert entry_id is not None
        reg = registry.async_get(entry_id)
        assert reg is not None and reg.disabled_by is er.RegistryEntryDisabler.INTEGRATION


# ------------------------------------------------------------------ hot water estimate


async def test_hot_water_estimate(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """Mixed-tank estimate from DPS 105 with the hot water options."""
    entry = _fjord_entry({"hot_water": {"tank_volume_l": 150}})
    await setup_entry(hass, entry)
    litres = hass.states.get(entity_id(hass, "sensor", "hot_water_available"))
    # 47 °C, cold 10 °C, shower 40 °C: 150 × 37 / 30 = 185 L
    assert float(litres.state) == pytest.approx(185.0)
    assert litres.attributes["tank_volume_l"] == 150
    assert litres.attributes["model"] == "mixed_tank"
    assert hass.states.get(entity_id(hass, "sensor", "showers_available")).state == "2"
    stored = hass.states.get(entity_id(hass, "sensor", "hot_water_energy_stored"))
    assert float(stored.state) == pytest.approx(round(150 * 4.186 * 37 / 3600, 2))


# ------------------------------------------------------------------ helpers


def _fjord_entry(options: dict[str, Any]) -> MockConfigEntry:
    entry = make_entry("fjord_pro", "3.5")
    return MockConfigEntry(
        domain=entry.domain,
        title=entry.title,
        unique_id=entry.unique_id,
        data=dict(entry.data),
        options=options,
    )


def test_fixture_has_disinfection_dps() -> None:
    """The Fjord fixture reports the DPS these tests rely on."""
    assert {"114", "115", "128", "129", "155", "159", "160"} <= set(FJORD_STATUS)
