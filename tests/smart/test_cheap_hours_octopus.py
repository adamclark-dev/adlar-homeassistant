"""Integration tests of the cheap-hours binary sensor and the Octopus Energy price source."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.smart.sources import octopus_rate_states

from ..conftest import DEVICE_ID, FakeTuya, entity_id, setup_entry, wait_for
from .test_smart_manager import _manager, smart_entry

PRICE = "sensor.electricity_price"
BASE = "octopus_energy_electricity_21l1234567_1900001234567"
CURRENT_RATE = f"sensor.{BASE}_current_rate"
TODAY_RATES = f"event.{BASE}_current_day_rates"
TOMORROW_RATES = f"event.{BASE}_next_day_rates"


def _freeze_local(freezer: FrozenDateTimeFactory, hour: int) -> datetime:
    """Freeze the clock at hh:30 local time on a fixed non-DST day (away from boundaries)."""
    local = datetime(2026, 12, 3, hour, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(local)
    return local


def _local_midnight() -> datetime:
    now = dt_util.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _hourly_list(prices: dict[int, float], default: float) -> list[dict[str, Any]]:
    """Generic price list for today's local hours (hour index -> price)."""
    midnight = _local_midnight()
    return [
        {"start": (midnight + timedelta(hours=h)).isoformat(), "price": prices.get(h, default)}
        for h in range(24)
    ]


def _octopus_rates(day_offset: int, value: float) -> list[dict[str, Any]]:
    start = _local_midnight() + timedelta(days=day_offset)
    return [
        {
            "start": start + timedelta(minutes=30 * i),
            "end": start + timedelta(minutes=30 * (i + 1)),
            "value_inc_vat": value,
        }
        for i in range(48)
    ]


async def test_cheap_hours_binary_sensor(
    hass: HomeAssistant, fjord_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """On while the current hour is one of today's N cheapest hours."""
    current = _freeze_local(freezer, 10).hour
    hass.states.async_set(PRICE, "0.30", {"prices": _hourly_list({current: 0.05}, 0.30)})
    entry = smart_entry(
        "fjord_pro",
        {"sources": {"electricity_price_entity": PRICE}, "pricing": {"cheap_hours_per_day": 1}},
    )
    await setup_entry(hass, entry)
    cheap = entity_id(hass, "binary_sensor", "cheap_hours")
    state = hass.states.get(cheap)
    assert state.state == STATE_ON
    assert len(state.attributes["cheap_hours_today"]) == 1
    assert datetime.fromisoformat(state.attributes["cheap_hours_today"][0]).hour == current
    assert state.attributes["cheap_hours_tomorrow"] == []

    # prices change: another hour becomes the cheapest
    other = (current + 12) % 24
    hass.states.async_set(PRICE, "0.30", {"prices": _hourly_list({other: 0.01}, 0.30)})
    await wait_for(lambda: hass.states.get(cheap).state == STATE_OFF)
    hours = hass.states.get(cheap).attributes["cheap_hours_today"]
    assert [datetime.fromisoformat(h).hour for h in hours] == [other]

    # re-evaluated at the top of the hour: on when the cheap hour starts
    start = _local_midnight() + timedelta(hours=other)
    freezer.move_to(start)
    async_fire_time_changed(hass, start)
    await hass.async_block_till_done()
    assert hass.states.get(cheap).state == STATE_ON
    freezer.move_to(start + timedelta(hours=1))
    async_fire_time_changed(hass, start + timedelta(hours=1))
    await hass.async_block_till_done()
    assert hass.states.get(cheap).state == STATE_OFF


async def test_no_cheap_hours_sensor_without_price(
    hass: HomeAssistant, fjord_fake: FakeTuya
) -> None:
    """The binary sensor exists only when a price entity is configured."""
    entry = smart_entry("fjord_pro")
    await setup_entry(hass, entry)
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("binary_sensor", DOMAIN, f"{DEVICE_ID}_cheap_hours") is None


async def test_octopus_rates_and_next_day_pickup(
    hass: HomeAssistant, fjord_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """The current rate sensor's day-rates events provide today's and tomorrow's prices."""
    _freeze_local(freezer, 15)
    attrs = {"unit_of_measurement": "GBP/kWh", "mpan": "1900001234567", "serial_number": "21l"}
    hass.states.async_set(CURRENT_RATE, "0.2451", attrs)
    hass.states.async_set(
        TODAY_RATES, dt_util.utcnow().isoformat(), {"rates": _octopus_rates(0, 0.20)}
    )
    entry = smart_entry("fjord_pro", {"sources": {"electricity_price_entity": CURRENT_RATE}})
    await setup_entry(hass, entry)
    manager = _manager(entry)
    # Octopus rates are final prices: no VAT / tax added
    assert hass.states.get(entity_id(hass, "sensor", "energy_price_current")).state == "0.2"
    assert manager.price_optimizer.get_price_mode() == "market"
    hours_today = len(manager.price_optimizer.get_price_data())
    assert hours_today == 9  # 15:00 up to midnight

    # tomorrow's rates are published later in the afternoon
    hass.states.async_set(
        TOMORROW_RATES, dt_util.utcnow().isoformat(), {"rates": _octopus_rates(1, 0.10)}
    )
    await wait_for(lambda: len(manager.price_optimizer.get_price_data()) == hours_today + 24)
    cheap = hass.states.get(entity_id(hass, "binary_sensor", "cheap_hours"))
    assert len(cheap.attributes["cheap_hours_tomorrow"]) == 3


async def test_octopus_renamed_event_fallback(hass: HomeAssistant) -> None:
    """Renamed day-rates events are found by MPAN and meter serial number."""
    attrs = {"mpan": "1900001234567", "serial_number": "21l1234567"}
    hass.states.async_set(CURRENT_RATE, "0.2451", attrs)
    stamp = "2026-12-03T00:00:00+00:00"
    hass.states.async_set("event.my_rates_today", stamp, {**attrs, "rates": []})
    hass.states.async_set("event.my_export_rates", stamp, {**attrs, "rates": [], "is_export": True})
    hass.states.async_set(
        "event.other_meter", stamp, {"mpan": "1", "serial_number": "2", "rates": []}
    )
    states = octopus_rate_states(hass, CURRENT_RATE)
    assert [state.entity_id for state in states] == ["event.my_rates_today"]
    # named siblings win when they exist
    hass.states.async_set(TODAY_RATES, stamp, {"rates": []})
    assert [state.entity_id for state in octopus_rate_states(hass, CURRENT_RATE)] == [TODAY_RATES]
    assert octopus_rate_states(hass, PRICE) == []


async def test_options_reject_octopus_export(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """The options flow rejects an Octopus export or gas entity as price."""
    export = "sensor.octopus_energy_electricity_21l1234567_1900009999999_export_current_rate"
    hass.states.async_set(export, "0.15", {"is_export": True})
    entry = smart_entry("fjord_pro")
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "connection": {"heartbeat_interval": 10},
            "sources": {"electricity_price_entity": export},
        },
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": "price_entity_export"}


async def test_price_slots_native_resolution(
    hass: HomeAssistant, fjord_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """Octopus rates stay 30-minute price slots from local midnight; the action adds hours."""
    _freeze_local(freezer, 15)
    attrs = {"unit_of_measurement": "GBP/kWh", "mpan": "1900001234567", "serial_number": "21l"}
    hass.states.async_set(CURRENT_RATE, "0.2451", attrs)
    hass.states.async_set(
        TODAY_RATES, dt_util.utcnow().isoformat(), {"rates": _octopus_rates(0, 0.20)}
    )
    entry = smart_entry("fjord_pro", {"sources": {"electricity_price_entity": CURRENT_RATE}})
    await setup_entry(hass, entry)
    manager = _manager(entry)
    midnight = _local_midnight()
    slots = manager.price_slots
    assert len(slots) == 48
    assert slots[0][0] == midnight
    assert all(end - start == timedelta(minutes=30) for start, end, _ in slots)
    assert all(price == 0.2 for _, _, price in slots)
    assert slots == sorted(slots)

    hass.states.async_set(
        TOMORROW_RATES, dt_util.utcnow().isoformat(), {"rates": _octopus_rates(1, 0.10)}
    )
    await wait_for(lambda: len(manager.price_slots) == 96)
    assert manager.price_slots[-1][1] == midnight + timedelta(days=2)

    # the set_energy_prices action gives hourly slots and replaces what it overlaps
    manager.set_external_prices({"0": 0.5})
    hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    covering = [slot for slot in manager.price_slots if slot[0] < hour + timedelta(hours=1)]
    assert covering[-1] == (hour, hour + timedelta(hours=1), 0.5)
    assert len(manager.price_slots) == 95
