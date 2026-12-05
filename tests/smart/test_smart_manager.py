"""Integration tests of the smart-features manager, entities and actions."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_HOST,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DOMAIN,
)
from custom_components.adlar_heatpump.core.adaptive.adaptive_cycle import CycleResult
from custom_components.adlar_heatpump.smart.const import EVENT_ADLAR
from custom_components.adlar_heatpump.smart.manager import SmartManager

from ..conftest import DEVICE_ID, HOST, LOCAL_KEY, FakeTuya, entity_id, setup_entry, wait_for

INDOOR = "sensor.living_room_temperature"
POWER = "sensor.heat_pump_power"
PRICE = "sensor.electricity_price"


def smart_entry(model: str = "aurora", options: dict[str, Any] | None = None) -> MockConfigEntry:
    """Config entry with smart options."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Adlar Aurora II" if model == "aurora" else "Adlar Fjord Pro",
        unique_id=DEVICE_ID,
        data={
            CONF_HOST: HOST,
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_LOCAL_KEY: LOCAL_KEY,
            CONF_MODEL: model,
            CONF_PROTOCOL_VERSION: "3.3" if model == "aurora" else "3.5",
        },
        options=options or {},
    )


def _sources(**entities: str) -> dict[str, Any]:
    return {"sources": {f"{kind}_entity": eid for kind, eid in entities.items()}}


def _manager(entry: MockConfigEntry) -> SmartManager:
    manager = entry.runtime_data.smart
    assert isinstance(manager, SmartManager)
    return manager


def _capture(hass: HomeAssistant) -> list[Event]:
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ADLAR, events.append)
    return events


async def test_aurora_entities_and_power_source(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Aurora gets the full feature set; a kW power source is converted to W."""
    hass.states.async_set(POWER, "1.5", {ATTR_UNIT_OF_MEASUREMENT: "kW"})
    entry = smart_entry(options=_sources(power=POWER))
    await setup_entry(hass, entry)
    manager = _manager(entry)
    assert manager.full
    assert {"cop", "adaptive", "report", "defrost"} <= manager.groups
    assert hass.states.get(entity_id(hass, "sensor", "measured_power")).state == "1500.0"
    for platform, key in (
        ("sensor", "cop"),
        ("sensor", "external_energy_total"),
        ("sensor", "recommended_setpoint"),
        ("number", "desired_indoor_temperature"),
        ("switch", "adaptive_control"),
        ("switch", "apply_adaptive_setpoint"),
        ("button", "reset_building_model"),
        ("button", "reset_external_energy_total"),
    ):
        entity_id(hass, platform, key)
    # building model sensors only when the option is on
    assert "building" not in manager.groups

    hass.states.async_set(POWER, "2000", {ATTR_UNIT_OF_MEASUREMENT: "W"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", "measured_power")).state == "2000.0"


async def test_fjord_energy_only(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """Fjord profiles get energy tracking and the hot water COP estimate only (no adaptive)."""
    hass.states.async_set(POWER, "800", {ATTR_UNIT_OF_MEASUREMENT: "W"})
    entry = smart_entry("fjord_pro", _sources(power=POWER))
    await setup_entry(hass, entry)
    manager = _manager(entry)
    assert not manager.full
    assert manager.controller is None and manager.sampler is None
    assert manager.groups == {"energy", "cost", "hot_water_cop", "ledger"}
    assert hass.states.get(entity_id(hass, "sensor", "measured_power")).state == "800.0"
    entity_id(hass, "sensor", "external_energy_daily")
    entity_id(hass, "button", "reset_external_energy_daily")
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    for platform, key in (("sensor", "cop"), ("number", "desired_indoor_temperature")):
        assert registry.async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}") is None
    # the Fjord interval-energy totals of the coordinator are untouched
    entity_id(hass, "sensor", "compressor_energy")


async def test_store_round_trip(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Desired indoor temperature, apply switch and energy totals survive a reload."""
    entry = smart_entry()
    await setup_entry(hass, entry)
    number = entity_id(hass, "number", "desired_indoor_temperature")
    await hass.services.async_call(
        NUMBER_DOMAIN, SERVICE_SET_VALUE, {ATTR_ENTITY_ID: number, "value": 22.5}, blocking=True
    )
    apply_switch = entity_id(hass, "switch", "apply_adaptive_setpoint")
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: apply_switch}, blocking=True
    )
    manager = _manager(entry)
    data = manager.tracker.to_dict()
    data["external_cumulative_energy_kwh"] = 12.5
    manager.tracker.load_dict(data)

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = _manager(entry)
    assert manager.desired_indoor == 22.5
    assert manager.apply_setpoint
    assert hass.states.get(number).state == "22.5"
    assert hass.states.get(apply_switch).state == STATE_ON
    assert manager.tracker.external_cumulative_energy_kwh == 12.5

    # reset button clears the external total
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: entity_id(hass, "button", "reset_external_energy_total")},
        blocking=True,
    )
    assert manager.tracker.external_cumulative_energy_kwh == 0
    assert float(hass.states.get(entity_id(hass, "sensor", "external_energy_total")).state) == 0


async def test_fault_and_defrost_events(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """DPS 15 faults fire fault_detected; DPS 33 transitions count defrosts."""
    entry = smart_entry()
    await setup_entry(hass, entry)
    events = _capture(hass)
    aurora_fake.push({15: 3})
    await wait_for(lambda: any(e.data["type"] == "fault_detected" for e in events))
    event = next(e for e in events if e.data["type"] == "fault_detected")
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, DEVICE_ID), entry.entry_id)
    assert device is not None
    assert event.data["device_id"] == device.id
    assert event.data["entry_id"] == entry.entry_id
    assert event.data["fault_code"] == 3
    assert event.data["fault_description"] == "compressor_overheating"

    count = entity_id(hass, "sensor", "defrost_count_24h")
    aurora_fake.push({33: True})
    await wait_for(lambda: _manager(entry)._last_defrost is True)
    aurora_fake.push({33: False})
    await wait_for(lambda: hass.states.get(count).state == "1")


async def test_adaptive_switch_and_apply_setpoint(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Adaptive control needs an indoor temperature; apply writes the recommendation."""
    entry = smart_entry(options=_sources(indoor_temperature=INDOOR))
    await setup_entry(hass, entry)
    manager = _manager(entry)
    adaptive = entity_id(hass, "switch", "adaptive_control")
    assert hass.states.get(adaptive).state == STATE_OFF
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: adaptive}, blocking=True
        )
    assert hass.states.get(adaptive).state == STATE_OFF

    hass.states.async_set(INDOOR, "20.4", {ATTR_UNIT_OF_MEASUREMENT: "°C"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, "sensor", "indoor_temperature")).state == "20.4"
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: adaptive}, blocking=True
    )
    assert hass.states.get(adaptive).state == STATE_ON
    assert entry.options["adaptive"]["adaptive_control_enabled"] is True
    assert manager.values["adaptive_simulated_target"] == 35

    assert manager.controller is not None
    result = CycleResult(recommended_setpoint=40.0)
    aurora_fake.writes.clear()
    with patch.object(manager.controller, "run_cycle", return_value=result):
        # simulate only: nothing written
        await manager._async_adaptive_cycle()
        assert aurora_fake.writes == []
        manager.set_apply_setpoint(True)
        await manager._async_adaptive_cycle()
    assert ("4", 40) in aurora_fake.writes
    assert hass.states.get(entity_id(hass, "sensor", "recommended_setpoint")).state == "40.0"


async def test_actions(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Integration actions feed values, load prices and return calculations."""
    entry = smart_entry(options={"pricing": {"price_optimizer_enabled": True}})
    await setup_entry(hass, entry)
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, DEVICE_ID), entry.entry_id)
    assert device is not None

    await hass.services.async_call(
        DOMAIN,
        "set_external_value",
        {"device_id": device.id, "kind": "indoor_temperature", "value": 19.5},
        blocking=True,
    )
    assert hass.states.get(entity_id(hass, "sensor", "indoor_temperature")).state == "19.5"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_external_value",
            {"device_id": device.id, "kind": "indoor_temperature", "value": 80},
            blocking=True,
        )

    await hass.services.async_call(
        DOMAIN,
        "set_energy_prices",
        {"config_entry_id": entry.entry_id, "prices": [0.05, 0.3, 0.2]},
        blocking=True,
    )
    assert _manager(entry).price_optimizer.get_price_data()
    assert hass.states.get(entity_id(hass, "sensor", "energy_price_current")).state not in (
        "unknown",
        "unavailable",
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "set_energy_prices", {"device_id": device.id, "prices": []}, blocking=True
        )

    curve = await hass.services.async_call(
        DOMAIN,
        "calculate_curve_value",
        {"input_value": "-5", "curve": "< 0 : 55, default : 35"},
        blocking=True,
        return_response=True,
    )
    assert curve == {"result_value": 55}
    linear = await hass.services.async_call(
        DOMAIN,
        "calculate_linear_heating_curve",
        {"outdoor_temp": "5", "reference_temp": 55, "slope_grade": -5},
        blocking=True,
        return_response=True,
    )
    assert linear == {"supply_temperature": 45.0, "formula": "y = -0.5x + 47.5"}
    schedule = await hass.services.async_call(
        DOMAIN,
        "calculate_time_based_value",
        {"schedule": "default: 18"},
        blocking=True,
        return_response=True,
    )
    assert schedule == {"result_value": 18}
    season = await hass.services.async_call(
        DOMAIN, "get_seasonal_mode", {}, blocking=True, return_response=True
    )
    assert season is not None and season["mode"] in ("heating", "cooling")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "calculate_curve_value",
            {"input_value": "abc", "curve": "default : 35"},
            blocking=True,
            return_response=True,
        )
    report = await hass.services.async_call(
        DOMAIN,
        "generate_performance_report",
        {"device_id": device.id},
        blocking=True,
        return_response=True,
    )
    assert report is not None and "overall_score" in report
    assert hass.states.get(entity_id(hass, "sensor", "performance_score")).state != "unknown"


async def test_set_external_value_fjord_rejects_indoor(
    hass: HomeAssistant, fjord_fake: FakeTuya
) -> None:
    """Fjord only accepts external power."""
    entry = smart_entry("fjord_pro")
    await setup_entry(hass, entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_external_value",
            {"config_entry_id": entry.entry_id, "kind": "indoor_temperature", "value": 20},
            blocking=True,
        )
    await hass.services.async_call(
        DOMAIN,
        "set_external_value",
        {"config_entry_id": entry.entry_id, "kind": "power", "value": 950},
        blocking=True,
    )
    assert hass.states.get(entity_id(hass, "sensor", "measured_power")).state == "950.0"


async def test_options_flow_shows_profile_sections(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """The options form only contains sections relevant for the model."""
    aurora = smart_entry()
    aurora.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(aurora.entry_id)
    keys = {str(k) for k in result["data_schema"].schema}
    assert {"connection", "sources", "adaptive", "building_model", "pricing", "energy"} <= keys

    fjord = MockConfigEntry(
        domain=DOMAIN,
        unique_id="fjord",
        data={**aurora.data, CONF_MODEL: "fjord_pro"},
    )
    fjord.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(fjord.entry_id)
    keys = {str(k) for k in result["data_schema"].schema}
    assert {"connection", "sources", "pricing", "energy"} <= keys
    assert not {"adaptive", "building_model", "cop"} & keys
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"connection": {"heartbeat_interval": 10}}
    )
    assert result["type"] == "create_entry"


async def test_diagnostics_include_smart(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Config-entry diagnostics contain a redacted smart summary."""
    from custom_components.adlar_heatpump.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = smart_entry(options={"weather_forecast": {"forecast_location_lat": 51.5}})
    await setup_entry(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert "cop" in diag["smart"]["groups"]
    assert diag["entry"]["options"]["weather_forecast"]["forecast_location_lat"] == "**REDACTED**"
    # no bare 51.5 value anywhere (timestamps can contain the digits "51.5", so compare values)
    assert "51.5" not in {str(leaf) for leaf in _leaf_values(diag)}


def _leaf_values(data: Any) -> list[Any]:
    """All leaf values of nested dicts/lists."""
    if isinstance(data, dict):
        return [leaf for value in data.values() for leaf in _leaf_values(value)]
    if isinstance(data, (list, tuple)):
        return [leaf for value in data for leaf in _leaf_values(value)]
    return [data]


async def test_history_store_migration_drops_scop(
    hass: HomeAssistant, aurora_fake: FakeTuya, hass_storage: dict[str, Any]
) -> None:
    """0.9.1: the v1 COP history loses its (biased) SCOP data once; rolling COP is kept."""
    from custom_components.adlar_heatpump.smart.const import history_store_key

    entry = smart_entry()
    now_ms = dt_util.utcnow().timestamp() * 1000
    point = {
        "timestamp": now_ms - 60_000,
        "cop": 3.5,
        "method": "direct_thermal",
        "confidence": "high",
    }
    hass_storage[history_store_key(entry.entry_id)] = {
        "version": 1,
        "minor_version": 1,
        "key": history_store_key(entry.entry_id),
        "data": {
            "rolling_cop": {"dataPoints": [point]},
            "scop": {
                "dailyData": [["2026-01-01", {"totalHours": 9, "measurements": []}]],
                "currentSeasonStart": 2025,
            },
            "last_rolling_sample": now_ms - 60_000,
            "last_scop_sample": now_ms - 60_000,
        },
    }
    await setup_entry(hass, entry)
    manager = _manager(entry)
    assert manager.rolling.total_points == 1
    assert manager.scop.get_seasonal_summary()["daysWithData"] == 0

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    stored = hass_storage[history_store_key(entry.entry_id)]
    assert stored["version"] == 3
    assert stored["data"]["scop"]["dailyData"] == []
    assert "last_scop_sample" not in stored["data"]
    assert "scop_hour" in stored["data"]


async def test_scop_gets_one_energy_weighted_hour(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """COP results of a clock hour become one energy-weighted SCOP measurement."""
    from custom_components.adlar_heatpump.core.cop.cop_calculator import (
        COPDataSources,
        COPResult,
    )

    entry = smart_entry()
    await setup_entry(hass, entry)
    manager = _manager(entry)
    hour = 3_600_000
    start = datetime(2026, 1, 5, 10, 0, tzinfo=UTC).timestamp() * 1000
    data = COPDataSources(electrical_power=1000, ambient_temperature=4.0)
    for step in range(40):  # 20 minutes: 1 minute at COP 1.5 (1500 W), then COP 4 (1000 W)
        low = step < 2
        result = COPResult(
            cop=1.5 if low else 4.0,
            method="direct_thermal",
            confidence="high",
            data_sources={"electricalPower": {"value": 1500 if low else 1000}},
        )
        manager._add_scop(result, data, start + step * 30_000)
    assert manager.scop.get_seasonal_summary()["totalHours"] == 0
    manager._flush_scop(start + hour + 1000)
    summary = manager.scop.get_seasonal_summary()
    assert summary["totalHours"] == 1
    measurement = manager.scop.export_data()["dailyData"][0][1]["measurements"][0]
    expected = (1.5 * 1500 + 4.0 * 1000 * 19) / (1500 + 1000 * 19)
    assert measurement["cop"] == pytest.approx(expected)
    assert measurement["timestamp"] == start
    assert measurement["ambientTemperature"] == pytest.approx(4.0)


async def test_heating_curve_repair_issue(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """A heating curve that overrides the applied adaptive setpoint raises a repair issue."""
    from homeassistant.helpers import issue_registry as ir

    hass.states.async_set(INDOOR, "20.4", {ATTR_UNIT_OF_MEASUREMENT: "°C"})
    entry = smart_entry(options=_sources(indoor_temperature=INDOOR))
    await setup_entry(hass, entry)
    manager = _manager(entry)
    issue_id = f"heating_curve_overrides_setpoint_{entry.entry_id}"
    registry = ir.async_get(hass)
    assert aurora_fake.status_dps["13"] == "H5"
    assert registry.async_get_issue(DOMAIN, issue_id) is None  # adaptive control is off

    await manager.async_set_adaptive_enabled(True)
    assert registry.async_get_issue(DOMAIN, issue_id) is None  # simulating only
    manager.set_apply_setpoint(True)
    issue = registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.severity == ir.IssueSeverity.WARNING
    assert not issue.is_fixable
    assert issue.translation_placeholders == {"name": entry.title, "curve": "H5"}
    assert manager.heating_curve_conflict == "H5"

    aurora_fake.push({13: "OFF"})
    await wait_for(lambda: registry.async_get_issue(DOMAIN, issue_id) is None)
    assert manager.heating_curve_conflict is None

    aurora_fake.push({13: "L2"})
    await wait_for(lambda: registry.async_get_issue(DOMAIN, issue_id) is not None)
    assert registry.async_get_issue(DOMAIN, issue_id).translation_placeholders["curve"] == "L2"

    manager.set_apply_setpoint(False)
    assert registry.async_get_issue(DOMAIN, issue_id) is None
    manager.set_apply_setpoint(True)
    assert registry.async_get_issue(DOMAIN, issue_id) is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is None
