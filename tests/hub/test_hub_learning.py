"""Integration tests of the heating hub learning, pre-heat, prices and insights (0.8.0)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.core.hub.learning import Sample
from custom_components.adlar_heatpump.hub.const import hub_store_key, room_unique_id
from custom_components.adlar_heatpump.hub.manager import HubManager

from ..conftest import DEVICE_ID, FakeTuya, make_entry, setup_entry

TRV = "climate.living_trv"
SENSOR = "sensor.living_temperature"
ALL_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _trv(hass: HomeAssistant, current: float = 19.0) -> None:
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


def _sensor(hass: HomeAssistant, value: float) -> None:
    hass.states.async_set(SENSOR, str(value), {ATTR_UNIT_OF_MEASUREMENT: "°C"})


def _hub(entry: MockConfigEntry) -> HubManager:
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    return hub


def _entity(hass: HomeAssistant, platform: str, room_id: str, kind: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, room_unique_id(DEVICE_ID, room_id, kind)
    )
    assert entity_id is not None
    return entity_id


def _schedule(start: str, end: str) -> dict[str, list[dict[str, str]]]:
    return {day: [{"start": start, "end": end}] for day in ALL_DAYS}


async def _setup(
    hass: HomeAssistant, temperature: float = 19.0
) -> tuple[MockConfigEntry, HubManager]:
    _trv(hass, temperature)
    _sensor(hass, temperature)
    await hass.config.async_set_time_zone("Europe/London")
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    return entry, _hub(entry)


async def _room(hub: HubManager, **extra: Any) -> str:
    room = await hub.async_save_room(
        {
            "name": "Living room",
            "trvs": [TRV],
            "temperature_sensor": SENSOR,
            "comfort_temp": 21,
            "eco_temp": 17,
            **extra,
        }
    )
    return room.id


async def test_store_migration_v2_to_v3(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_storage: dict[str, Any]
) -> None:
    """A v2 hub keeps rooms, schedules and runtime; learning starts empty."""
    entry = make_entry("aurora")
    key = hub_store_key(entry.entry_id)
    hass_storage[key] = {
        "version": 2,
        "minor_version": 1,
        "key": key,
        "data": {
            "config": {
                "enabled": True,
                "rooms": [
                    {
                        "id": "r1",
                        "name": "Living",
                        "mode": "auto",
                        "trvs": [TRV],
                        "schedule": _schedule("07:00", "09:00"),
                    }
                ],
                "settings": {"away_temp": 15.0},
                "holiday": {"enabled": False, "until": None},
            },
            "flow": {"heat_off_by_hub": False},
            "rooms": {"r1": {"boost_until_ms": 0, "last_on_mode": "auto"}},
        },
    }
    _trv(hass)
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    hub = _hub(entry)
    room = hub.room("r1")
    assert room is not None and room.mode == "auto" and not room.schedule.empty
    assert hub.settings.away_temp == 15.0
    assert hub.settings.preheat_enabled and not hub.settings.price_aware
    assert hub.runtime("r1").learning.samples == []
    assert hub.runtime("r1").last_on_mode == "auto"
    await hub.async_stop()
    stored = hass_storage[key]
    assert stored["version"] == 7
    assert stored["data"]["rooms"]["r1"]["learning"] == {"samples": []}
    assert stored["data"]["rooms"]["r1"]["accuracy"] == []


async def test_status_fields_and_rate_sensor(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Room learning / preheat / price / accuracy / entities and the house additions."""
    _entry, hub = await _setup(hass)
    room_id = await _room(hub)
    status = hub.status()
    assert status["price"] == {
        "enabled": False,
        "level": None,
        "source": None,
        "boost_c": 0.0,
        "until": None,
        "dispatch_entity": None,
        "dispatch_ignored_reason": None,
        "charging_entity": None,
    }
    house = status["entities"]
    assert set(house) == {
        "demand",
        "flow_adjustment",
        "flow_temp",
        "return_temp",
        "outdoor_temp",
        "energy_today",
        "cost_today",
    }
    registry = er.async_get(hass)
    assert house["demand"] == registry.async_get_entity_id(
        "sensor", DOMAIN, f"{DEVICE_ID}_hub_heat_demand"
    )
    assert house["flow_adjustment"] is not None
    assert house["flow_temp"] == registry.async_get_entity_id(
        "sensor", DOMAIN, f"{DEVICE_ID}_outlet_temperature"
    )
    room = status["rooms"][0]
    assert room["learning"] == {"rate_c_per_h": 1.0, "samples": 0, "confidence": "low"}
    assert room["preheat"] == {"active": False, "start_at": None, "for_change_at": None}
    assert room["price_adjust_c"] == 0.0
    assert room["accuracy"] == []
    assert room["entities"] == {
        "climate": _entity(hass, "climate", room_id, "climate"),
        "calling": _entity(hass, "binary_sensor", room_id, "calling"),
        "valve": _entity(hass, "sensor", room_id, "valve"),
        "rate": _entity(hass, "sensor", room_id, "rate"),
    }

    rate_id = _entity(hass, "sensor", room_id, "rate")
    entry = registry.async_get(rate_id)
    assert entry is not None and entry.entity_category is EntityCategory.DIAGNOSTIC
    state = hass.states.get(rate_id)
    assert state is not None and float(state.state) == 1.0
    assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == "°C/h"
    assert state.attributes["samples"] == 0 and state.attributes["confidence"] == "low"

    # learned samples show in the sensor and the status
    rt = hub.runtime(room_id)
    rt.learning.samples = [Sample(1.0 + i, 2.0, None) for i in range(3)]
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert hub.status()["rooms"][0]["learning"] == {
        "rate_c_per_h": 2.0,
        "samples": 3,
        "confidence": "medium",
    }
    state = hass.states.get(rate_id)
    assert state is not None and float(state.state) == 2.0
    assert state.attributes["confidence"] == "medium"


async def test_preheat_runs_before_comfort(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """An auto room pre-heats to comfort before its comfort period, then logs the accuracy."""
    freezer.move_to(datetime(2026, 12, 2, 4, 0, tzinfo=UTC))  # Wednesday 04:00 GMT
    _entry, hub = await _setup(hass, 19.0)
    room_id = await _room(hub, mode="auto", schedule=_schedule("07:00", "09:00"))
    room = hub.status()["rooms"][0]
    # default 1.0 °C/h: 2 °C · 66 min = 132 min before 07:00 = 04:48
    assert room["effective_mode"] == "eco"
    assert room["preheat"] == {
        "active": False,
        "start_at": "2026-12-02T04:48:00+00:00",
        "for_change_at": "2026-12-02T07:00:00+00:00",
    }

    freezer.move_to(datetime(2026, 12, 2, 5, 0, tzinfo=UTC))
    await hub.async_evaluate()
    await hass.async_block_till_done()
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "preheat" and room["target"] == 21.0
    assert room["preheat"]["active"] is True and room["calling"] is True
    climate = hass.states.get(_entity(hass, "climate", room_id, "climate"))
    assert climate is not None and climate.attributes["preheat_active"] is True
    assert climate.attributes["effective_mode"] == "preheat"

    # warm at 06:30, still pre-heating (latched); comfort starts at 07:00 -> logged 30 min early
    freezer.move_to(datetime(2026, 12, 2, 6, 30, tzinfo=UTC))
    _sensor(hass, 21.0)
    await hub.async_evaluate()
    assert hub.status()["rooms"][0]["effective_mode"] == "preheat"
    freezer.move_to(datetime(2026, 12, 2, 7, 0, 1, tzinfo=UTC))
    _sensor(hass, 21.0)
    await hub.async_evaluate()
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "comfort"
    assert room["preheat"]["active"] is False
    assert room["accuracy"] == [
        {
            "change_at": "2026-12-02T07:00:00+00:00",
            "reached_at": "2026-12-02T06:30:00+00:00",
            "minutes_late": -30,
        }
    ]
    # the heat-up from 19 to 21 °C between 05:00 and 06:30 was learned... only with an
    # observation at least every 15 min, which this test does not do: no sample
    assert hub.runtime(room_id).learning.samples == []

    # pre-heat off: no pre-heat for the next day
    await hub.async_save_settings({"preheat_enabled": False})
    freezer.move_to(datetime(2026, 12, 3, 6, 0, tzinfo=UTC))
    _sensor(hass, 18.0)
    await hub.async_evaluate()
    room = hub.status()["rooms"][0]
    assert room["effective_mode"] == "eco" and room["preheat"]["active"] is False


async def test_learning_from_live_heat_up(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """A heat-up observed every 5 min becomes a sample, kept in the Store."""
    freezer.move_to(datetime(2026, 12, 2, 10, 0, tzinfo=UTC))
    entry, hub = await _setup(hass, 20.0)
    room_id = await _room(hub, mode="comfort")
    assert hub.status()["rooms"][0]["calling"] is True
    hub.runtime(room_id).learning.episode = None
    hub.runtime(room_id).calling = False  # start a fresh call
    await hub.async_evaluate()
    start = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    for step in range(1, 13):  # 60 min, +1 °C
        freezer.move_to(start + timedelta(minutes=5 * step))
        _sensor(hass, round(20.0 + step / 12, 2))
        await hub.async_evaluate()
    samples = hub.runtime(room_id).learning.samples
    assert len(samples) == 1 and abs(samples[0].rate - 1.0) < 0.01
    assert samples[0].delta_t is not None
    await hub.async_stop()
    stored = entry.runtime_data.hub._store
    data = await stored.async_load()
    assert data is not None and len(data["rooms"][room_id]["learning"]["samples"]) == 1


async def test_price_aware(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """Without prices: warning; cheap hour raises comfort, expensive lowers eco."""
    freezer.move_to(datetime(2026, 12, 2, 10, 30, tzinfo=UTC))
    _entry, hub = await _setup(hass, 21.0)
    await _room(hub, mode="comfort")
    await hub.async_save_settings({"price_aware": True})
    status = hub.status()
    assert {"key": "no_price_data"} in status["warnings"]
    assert status["price"] == {
        "enabled": True,
        "level": None,
        "source": None,
        "boost_c": 0.0,
        "until": None,
        "dispatch_entity": None,
        "dispatch_ignored_reason": None,
        "charging_entity": None,
    }
    assert status["rooms"][0]["price_adjust_c"] == 0.0

    smart = hub.smart
    assert smart is not None
    day = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    prices = {day + timedelta(hours=hour): 0.30 for hour in range(24)}
    prices[day + timedelta(hours=10)] = 0.05  # now: cheap
    prices[day + timedelta(hours=11)] = 0.06
    prices[day + timedelta(hours=12)] = 0.07
    prices[day + timedelta(hours=13)] = 0.08
    prices[day + timedelta(hours=14)] = 0.09
    prices[day + timedelta(hours=15)] = 0.10
    smart.hour_prices = prices
    await hub.async_evaluate()
    status = hub.status()
    assert {"key": "no_price_data"} not in status["warnings"]
    assert status["price"] == {
        "enabled": True,
        "level": "cheap",
        "source": "tariff",
        "boost_c": 0.5,
        "until": "2026-12-02T16:00:00+00:00",
        "dispatch_entity": None,
        "dispatch_ignored_reason": None,
        "charging_entity": None,
    }
    room = status["rooms"][0]
    assert room["effective_mode"] == "comfort"
    assert room["price_adjust_c"] == 0.5 and room["target"] == 21.5

    # expensive hour: eco room set back by 1 °C
    prices[day + timedelta(hours=10)] = 0.90
    smart.hour_prices = prices
    await hub.async_set_mode(room["id"], "eco")
    room = hub.status()["rooms"][0]
    assert hub.status()["price"]["level"] == "expensive"
    assert hub.status()["price"]["until"] == "2026-12-02T11:00:00+00:00"
    assert hub.status()["price"]["boost_c"] == -1.0
    assert room["effective_mode"] == "eco"
    assert room["price_adjust_c"] == -1.0 and room["target"] == 16.0

    # disabled: level still reported, no adjustment
    await hub.async_save_settings({"price_aware": False})
    room = hub.status()["rooms"][0]
    assert hub.status()["price"] == {
        "enabled": False,
        "level": "expensive",
        "source": "tariff",
        "boost_c": 0.0,
        "until": "2026-12-02T11:00:00+00:00",
        "dispatch_entity": None,
        "dispatch_ignored_reason": None,
        "charging_entity": None,
    }
    assert room["price_adjust_c"] == 0.0 and room["target"] == 17.0


async def test_websocket_insights_and_reset(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client
) -> None:
    """room/insights returns learning and accuracy; learning/reset forgets the samples."""
    client = await hass_ws_client(hass)
    entry, hub = await _setup(hass)
    eid = entry.entry_id
    room_id = await _room(hub)
    rt = hub.runtime(room_id)
    rt.learning.samples = [Sample(1_764_662_400_000.0 + i, 2.0, 10.0) for i in range(3)]

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/insights", "entry_id": eid, "room_id": room_id}
    )
    msg = await client.receive_json()
    assert msg["success"]
    result = msg["result"]
    assert set(result) == {"learning", "accuracy"}
    assert result["learning"]["samples"] == 3
    assert result["learning"]["confidence"] == "medium"
    assert result["learning"]["rate_c_per_h"] == 2.0
    assert len(result["learning"]["points"]) == 3
    assert result["learning"]["points"][0]["rate_c_per_h"] == 2.0
    assert result["learning"]["points"][0]["delta_t"] == 10.0
    assert result["accuracy"] == []

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/insights", "entry_id": eid, "room_id": "nope"}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "not_found"

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/learning/reset", "entry_id": eid, "room_id": "nope"}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "not_found"

    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/learning/reset", "entry_id": eid, "room_id": room_id}
    )
    msg = await client.receive_json()
    assert msg["success"] and msg["result"] == {}
    assert rt.learning.samples == []
    assert hub.status()["rooms"][0]["learning"]["samples"] == 0

    rt.learning.samples = [Sample(1.0, 2.0, None)]
    await client.send_json_auto_id({"type": "adlar_heatpump/hub/learning/reset", "entry_id": eid})
    msg = await client.receive_json()
    assert msg["success"] and rt.learning.samples == []


async def test_learning_reset_needs_admin(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client, hass_read_only_access_token: str
) -> None:
    """Read-only users can read insights but not reset learning."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry, hub = await _setup(hass)
    room_id = await _room(hub)
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/room/insights", "entry_id": entry.entry_id, "room_id": room_id}
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/learning/reset", "entry_id": entry.entry_id}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "unauthorized"
