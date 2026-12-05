"""Integration tests of the daily statistics, the weekly report and its delivery (0.10.0)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import (
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.adlar_heatpump.const import DOMAIN, EVENT_ADLAR
from custom_components.adlar_heatpump.hub.manager import HubManager
from custom_components.adlar_heatpump.smart.const import OPTIONS_BY_KEY
from custom_components.adlar_heatpump.smart.manager import SmartManager, migrate_smart_state

from ..conftest import FakeTuya, entity_id, make_entry, setup_entry
from ..smart.test_smart_manager import smart_entry

# Sunday 6 December 2026, 17:59 GMT (Europe/London = UTC in winter)
SUNDAY_1759 = datetime(2026, 12, 6, 17, 59, 0, tzinfo=UTC)


async def _setup(hass: HomeAssistant) -> tuple[Any, HubManager, SmartManager]:
    await hass.config.async_set_time_zone("Europe/London")
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = entry.runtime_data.hub
    smart = entry.runtime_data.smart
    assert isinstance(hub, HubManager) and isinstance(smart, SmartManager)
    return entry, hub, smart


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, to: datetime) -> None:
    freezer.move_to(to)
    async_fire_time_changed(hass, to)
    await hass.async_block_till_done()


async def test_report_websocket_read_only(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_ws_client, hass_read_only_access_token: str
) -> None:
    """Read-only users get the report; weeks_back is validated."""
    entry, _hub, _smart = await _setup(hass)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/report", "entry_id": entry.entry_id, "weeks_back": 1}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    report = msg["result"]
    assert report["weeks_back"] == 1
    assert report["title"] == entry.title
    assert report["panel_path"] == "/adlar-heating/report"
    assert len(report["days"]) == 7
    assert report["recommendation"]["key"] == "all_good"
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/report", "entry_id": entry.entry_id, "weeks_back": 9}
    )
    assert (await client.receive_json())["error"]["code"] == "invalid_format"
    await client.send_json_auto_id({"type": "adlar_heatpump/hub/report", "entry_id": "nope"})
    assert (await client.receive_json())["error"]["code"] == "not_found"


async def test_stats_are_sampled_and_saved(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The minute tick fills today's statistics; they are saved on unload."""
    freezer.move_to(SUNDAY_1759)
    entry, hub, smart = await _setup(hass)
    cycling = hub.cycling
    assert cycling is not None
    start = SUNDAY_1759.timestamp() * 1000 - 3_600_000
    cycling.runs.append((start, start + 25 * 60_000))  # one run today, from the hub's tracker
    for minute in range(1, 4):
        await _tick(hass, freezer, SUNDAY_1759 + timedelta(minutes=minute, seconds=1))
    day = smart.stats.days["2026-12-06"]
    assert day.minutes > 0
    assert day.outdoor_minutes > 0
    assert day.cycles_source == "hub"
    assert day.starts >= 1
    assert 25 in day.runs
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}.{entry.entry_id}.stats"]["data"]
    assert stored["stats"]["days"][0]["date"] == "2026-12-06"
    smart_store = hass_storage[f"{DOMAIN}.{entry.entry_id}.smart"]
    assert smart_store["minor_version"] == 2
    assert "curve_autotune" in smart_store["data"]["adaptive"]


async def test_weekly_delivery_persistent_once(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """Sunday 18:00: event + persistent notification, once."""
    freezer.move_to(SUNDAY_1759)
    _entry, hub, smart = await _setup(hass)
    await hub.async_save_settings({"report_notify": "persistent"})
    events = async_capture_events(hass, EVENT_ADLAR)
    with patch(
        "custom_components.adlar_heatpump.hub.report.persistent_notification.async_create"
    ) as create:
        await _tick(hass, freezer, SUNDAY_1759 + timedelta(seconds=30))
        assert not create.called
        await _tick(hass, freezer, SUNDAY_1759 + timedelta(minutes=1, seconds=5))
        assert create.call_count == 1
        assert "/adlar-heating/report" in create.call_args.args[1]
        await _tick(hass, freezer, SUNDAY_1759 + timedelta(minutes=3))
        assert create.call_count == 1
    reports = [e for e in events if e.data["type"] == "weekly_report"]
    assert len(reports) == 1
    assert reports[0].data["period_end"] == "2026-12-06"
    assert reports[0].data["recommendation"] == "all_good"
    assert smart.report_last_sent_ms is not None


async def test_weekly_delivery_saved_at_once_and_never_raises(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The delivery is stored right away (a restart does not resend it); errors are logged."""
    freezer.move_to(SUNDAY_1759)
    entry, _hub, smart = await _setup(hass)
    with patch(
        "custom_components.adlar_heatpump.hub.report.build_weekly_report",
        side_effect=ValueError("boom"),
    ) as build:
        await _tick(hass, freezer, SUNDAY_1759 + timedelta(minutes=1, seconds=5))
        assert build.call_count == 1
        stored = hass_storage[f"{DOMAIN}.{entry.entry_id}.stats"]["data"]
        assert stored["report"]["last_sent_ms"] == smart.report_last_sent_ms is not None
        await _tick(hass, freezer, SUNDAY_1759 + timedelta(minutes=2, seconds=5))
        assert build.call_count == 1  # not retried every minute


async def test_weekly_delivery_notify_action(
    hass: HomeAssistant, aurora_fake: FakeTuya, freezer: FrozenDateTimeFactory
) -> None:
    """A notify action gets the summary and, for the mobile app, the panel link."""
    freezer.move_to(SUNDAY_1759)
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    _entry, hub, _smart = await _setup(hass)
    await hub.async_save_settings(
        {"report_notify": "notify.mobile_app_phone", "report_day": "sun", "report_time": "18:00"}
    )
    await _tick(hass, freezer, SUNDAY_1759 + timedelta(minutes=1, seconds=5))
    assert len(calls) == 1
    assert "Recommendation:" in calls[0].data["message"]
    assert calls[0].data["data"]["url"] == "/adlar-heating/report"


async def test_autotune_option_and_store_migration() -> None:
    """The option exists (off by default); the 1.1 state gets the self-tuning curve state."""
    assert OPTIONS_BY_KEY["adaptive_curve_autotune"].default is False
    assert OPTIONS_BY_KEY["adaptive_curve_at_minus15"].step == 0.1
    migrated = migrate_smart_state(1, 1, {"adaptive": {"state": {}}, "energy": {}})
    assert migrated["adaptive"]["curve_autotune"] == {}
    assert migrated["energy"] == {}
    assert migrate_smart_state(1, 1, {"energy": {}}) == {"energy": {}}


async def test_daily_energy_is_the_device_counter_without_a_meter(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Without an external power meter the panel gets the Aurora's own daily energy."""
    _entry, hub, smart = await _setup(hass)
    assert not smart.external_power_configured
    assert smart.daily_energy_keys() == ("energy_today",)
    assert hub.status()["entities"]["energy_today"] == entity_id(hass, "sensor", "energy_today")
    assert smart.energy_today_kwh() == 12.34  # DPS 18 (scale 2)
    assert smart._stats_energy() == (12.34, "device_daily")


async def test_daily_energy_with_an_external_meter(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """With a power source configured, the External energy today sensor leads."""
    hass.states.async_set("sensor.meter", "1200", {"unit_of_measurement": "W"})
    entry = smart_entry("aurora", {"sources": {"power_entity": "sensor.meter"}})
    await setup_entry(hass, entry)
    smart = entry.runtime_data.smart
    assert smart.external_power_configured
    assert smart.daily_energy_keys() == ("external_energy_daily", "energy_today")
    status = entry.runtime_data.hub.status()
    assert status["entities"]["energy_today"] == entity_id(hass, "sensor", "external_energy_daily")
    assert smart._stats_energy()[1] == "measured"


async def test_daily_cost_has_statistics(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The daily cost is state_class total with last_reset at the daily reset."""
    _entry, _hub, smart = await _setup(hass)
    state = hass.states.get(entity_id(hass, "sensor", "energy_cost_daily"))
    assert state is not None
    assert state.attributes["state_class"] == "total"
    assert state.attributes["last_reset"] == smart.daily_reset_at.isoformat()
    # the trend charts read 5-minute / hourly mean statistics of these sensors
    for key in (
        "hub_heat_demand",
        "hub_flow_adjustment",
        "outlet_temperature",
        "inlet_temperature",
    ):
        trend = hass.states.get(entity_id(hass, "sensor", key))
        assert trend is not None and trend.attributes["state_class"] == "measurement", key
    energy = hass.states.get(entity_id(hass, "sensor", "energy_today"))
    assert energy is not None and energy.attributes["state_class"] == "total_increasing"


async def test_fjord_daily_energy_is_the_interval_total(
    hass: HomeAssistant, fjord_fake: FakeTuya
) -> None:
    """Fjord: the interval-energy total (daily change from statistics); today from the stats."""
    entry = make_entry("fjord_pro", "3.5")
    await setup_entry(hass, entry)
    smart = entry.runtime_data.smart
    assert smart.daily_energy_keys() == ("energy_total",)
    assert smart._stats_energy()[1] == "interval"
    assert smart.energy_today_kwh() is None  # nothing recorded today yet
