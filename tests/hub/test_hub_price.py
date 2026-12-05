"""Integration tests of the heating hub load shifting and Octopus dispatch (0.12.0)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.adlar_heatpump.hub.manager import HubManager
from custom_components.adlar_heatpump.smart.manager import SmartManager

from ..conftest import FakeTuya, make_entry, setup_entry

TRV = "climate.living_trv"
SENSOR = "sensor.living_temperature"
DISPATCH = (
    "binary_sensor.octopus_energy_00000000_0002_4000_8020_0000000830f5_intelligent_dispatching"
)
DAY = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)  # Europe/London = UTC in December
CHEAP_P = 0.066
PEAK_P = 0.364


def _trv(hass: HomeAssistant, current: float) -> None:
    hass.states.async_set(
        TRV,
        "heat",
        {
            "hvac_modes": ["off", "heat"],
            "current_temperature": current,
            "temperature": 20.0,
            "min_temp": 5,
            "max_temp": 30,
            "target_temp_step": 0.5,
            "friendly_name": "Living TRV",
        },
    )


async def _setup(
    hass: HomeAssistant, temperature: float = 21.0
) -> tuple[MockConfigEntry, HubManager, SmartManager]:
    _trv(hass, temperature)
    hass.states.async_set(SENSOR, str(temperature), {ATTR_UNIT_OF_MEASUREMENT: "°C"})
    await hass.config.async_set_time_zone("Europe/London")
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    smart = entry.runtime_data.smart
    assert isinstance(smart, SmartManager)
    await hub.async_save_room(
        {
            "name": "Living room",
            "trvs": [TRV],
            "temperature_sensor": SENSOR,
            "comfort_temp": 21,
            "eco_temp": 17,
            "mode": "comfort",
        }
    )
    return entry, hub, smart


def _intelligent_go_hours() -> dict[datetime, float]:
    """Hourly prices of two days: cheap 00:00-06:00 (the hourly view of 23:30-05:30)."""
    return {DAY + timedelta(hours=hour): CHEAP_P if hour % 24 < 6 else PEAK_P for hour in range(48)}


def _intelligent_go_slots() -> list[tuple[datetime, datetime, float]]:
    """Half-hour slots of two days: 6.6p 23:30-05:30, 36.4p otherwise."""
    slots: list[tuple[datetime, datetime, float]] = []
    for index in range(96):
        start = DAY + timedelta(minutes=30 * index)
        minute = (start.hour * 60 + start.minute) % 1440
        cheap = minute >= 23 * 60 + 30 or minute < 5 * 60 + 30
        slots.append((start, start + timedelta(minutes=30), CHEAP_P if cheap else PEAK_P))
    return slots


def _use_slots(monkeypatch: pytest.MonkeyPatch, smart: SmartManager, slots: list[Any]) -> None:
    monkeypatch.setattr(type(smart), "price_slots", property(lambda _self: slots), raising=False)


async def test_half_hour_slots_and_price_shift(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """23:00-23:30 is not cheap with half-hour slots; 23:30 is; the boost goes to adaptive."""
    freezer.move_to(DAY.replace(hour=23, minute=15))
    _entry, hub, smart = await _setup(hass)
    _use_slots(monkeypatch, smart, _intelligent_go_slots())
    await hub.async_save_settings({"price_aware": True, "price_preheat_c": 1.5})
    price = hub.status()["price"]
    assert price["level"] == "expensive" and price["source"] == "tariff"
    assert price["until"] == "2026-12-02T23:30:00+00:00"
    assert hub.status()["rooms"][0]["price_adjust_c"] == 0.0  # comfort is never reduced
    assert smart.hub_input is not None and smart.hub_input.price_shift_c == 0.0

    freezer.move_to(DAY.replace(hour=23, minute=45))
    await hub.async_evaluate()
    price = hub.status()["price"]
    assert price["level"] == "cheap" and price["source"] == "tariff"
    assert price["until"] == "2026-12-03T05:30:00+00:00"  # across midnight
    assert price["boost_c"] == 1.5
    room = hub.status()["rooms"][0]
    assert room["price_adjust_c"] == 1.5 and room["target"] == 22.5
    assert smart.hub_input is not None
    assert smart.hub_input.desired_indoor == 22.5
    assert smart.hub_input.price_shift_c == 1.5


async def test_hourly_fallback(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without price slots the hourly prices are used as before."""
    freezer.move_to(DAY.replace(hour=5, minute=45))
    _entry, hub, smart = await _setup(hass)
    _use_slots(monkeypatch, smart, [])
    smart.hour_prices = _intelligent_go_hours()
    await hub.async_save_settings({"price_aware": True})
    price = hub.status()["price"]
    assert price["level"] == "cheap" and price["until"] == "2026-12-02T06:00:00+00:00"


async def test_comfort_dip(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opt-in: comfort rooms drop in expensive hours, never below eco; default 0 = no change."""
    freezer.move_to(DAY.replace(hour=10, minute=30))
    _entry, hub, smart = await _setup(hass)
    _use_slots(monkeypatch, smart, _intelligent_go_slots())
    await hub.async_save_settings({"price_aware": True})
    assert hub.settings.price_comfort_dip_c == 0.0
    assert hub.status()["rooms"][0]["target"] == 21.0
    await hub.async_save_settings({"price_comfort_dip_c": 0.5})
    room = hub.status()["rooms"][0]
    assert room["target"] == 20.5 and room["price_adjust_c"] == -0.5
    assert smart.hub_input is not None and smart.hub_input.price_shift_c == -0.5
    # boost is never dipped
    await hub.async_set_boost(room["id"], 30)
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "boost" and room["price_adjust_c"] == 0.0


async def test_octopus_dispatch(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """While the dispatching entity is on the level is cheap (source dispatch)."""
    now = DAY.replace(hour=10, minute=30)
    freezer.move_to(now)
    er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "octopus_energy",
        "dispatching-1",
        suggested_object_id=DISPATCH.split(".", 1)[1],
    )
    planned = [
        {
            "start": now - timedelta(minutes=30),
            "end": now + timedelta(minutes=30),
            "source": "smart-charge",
        },
        {
            "start": (now + timedelta(hours=3)).isoformat(),
            "end": (now + timedelta(hours=4)).isoformat(),
        },
        {"start": "garbage", "end": None},
        "not a dict",
    ]
    hass.states.async_set(DISPATCH, "off", {"planned_dispatches": planned})
    _entry, hub, smart = await _setup(hass)
    _use_slots(monkeypatch, smart, _intelligent_go_slots())
    await hub.async_save_settings({"price_aware": True})
    price = hub.status()["price"]
    assert price["dispatch_entity"] == DISPATCH
    # off: a planned window containing now is ignored (the entity state is the truth)
    assert price["level"] == "expensive" and price["source"] == "tariff"

    hass.states.async_set(
        DISPATCH,
        "on",
        {
            "planned_dispatches": planned,
            "current_start": now - timedelta(minutes=30),
            "current_end": now + timedelta(minutes=30),
        },
    )
    await hub.async_evaluate()
    price = hub.status()["price"]
    assert price["level"] == "cheap" and price["source"] == "dispatch"
    assert price["until"] == "2026-12-02T11:00:00+00:00"
    room = hub.status()["rooms"][0]
    assert room["price_adjust_c"] == 0.5 and room["target"] == 21.5

    # "none" switches the dispatch off
    await hub.async_save_settings({"dispatch_entity": "none"})
    price = hub.status()["price"]
    assert price["dispatch_entity"] is None and price["level"] == "expensive"
    # an explicit entity id works too
    await hub.async_save_settings({"dispatch_entity": DISPATCH})
    assert hub.status()["price"]["source"] == "dispatch"


CHARGER = "binary_sensor.infrastructure_tesla_wall_connector_contactor_closed"


async def test_dispatch_only_when_really_cheap(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """0.13.0: a bump charge, or the car not charging, keeps the tariff level."""
    now = DAY.replace(hour=10, minute=30)
    freezer.move_to(now)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "binary_sensor",
        "octopus_energy",
        "dispatching-1",
        suggested_object_id=DISPATCH.split(".", 1)[1],
    )
    registry.async_get_or_create(
        "binary_sensor",
        "tesla_wall_connector",
        "wall-1",
        suggested_object_id=CHARGER.split(".", 1)[1],
        original_device_class="battery_charging",
    )

    def dispatching(source: str) -> None:
        hass.states.async_set(
            DISPATCH,
            "on",
            {
                "planned_dispatches": [
                    {
                        "start": now - timedelta(minutes=30),
                        "end": now + timedelta(minutes=30),
                        "source": source,
                    }
                ]
            },
        )

    dispatching("bump-charge")
    hass.states.async_set(CHARGER, "on", {"device_class": "battery_charging"})
    _entry, hub, smart = await _setup(hass)
    _use_slots(monkeypatch, smart, _intelligent_go_slots())
    await hub.async_save_settings({"price_aware": True})
    price = hub.status()["price"]
    assert price["charging_entity"] == CHARGER
    assert price["level"] == "expensive" and price["dispatch_ignored_reason"] == "boost"

    # smart charge, but the car is not charging
    dispatching("smart-charge")
    hass.states.async_set(CHARGER, "off", {"device_class": "battery_charging"})
    await hub.async_evaluate()
    price = hub.status()["price"]
    assert price["level"] == "expensive" and price["dispatch_ignored_reason"] == "not_charging"

    # charging: cheap
    hass.states.async_set(CHARGER, "on", {"device_class": "battery_charging"})
    await hub.async_evaluate()
    price = hub.status()["price"]
    assert price["level"] == "cheap" and price["source"] == "dispatch"
    assert price["dispatch_ignored_reason"] is None

    # "none": charging is not required
    hass.states.async_set(CHARGER, "off", {"device_class": "battery_charging"})
    await hub.async_save_settings({"dispatch_charging_entity": "none"})
    price = hub.status()["price"]
    assert price["charging_entity"] is None and price["level"] == "cheap"


async def test_trv_limiter_strategy(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
) -> None:
    """0.13.0: limiter writes target + offset to heating rooms; regulate stays the default."""
    freezer.move_to(DAY.replace(hour=10, minute=30))
    _entry, hub, _smart = await _setup(hass)
    calls = async_mock_service(hass, "climate", "set_temperature")
    room = hub.status()["rooms"][0]
    assert room["trv_strategy"] == "regulate"
    hub._trv_writes.clear()  # skip the 60 s rate limit after the room was saved
    await hub.async_save_settings({"trv_strategy": "limiter"})
    await hass.async_block_till_done()
    room = hub.status()["rooms"][0]
    assert room["trv_strategy"] == "limiter"
    assert calls[-1].data["entity_id"] == TRV and calls[-1].data["temperature"] == 22.5

    # a room that is off is not limited
    hub._trv_writes.clear()  # skip the 60 s rate limit
    await hub.async_set_mode(room["id"], "off")
    await hass.async_block_till_done()
    assert hub.status()["rooms"][0]["trv_strategy"] == "regulate"
