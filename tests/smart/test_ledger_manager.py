"""Energy ledger in the smart manager: samples, sensors, system COP, report and websocket (0.11.0)."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DOMAIN,
)
from custom_components.adlar_heatpump.core.energy.hot_water_cop import CycleOutcome, HotWaterCycle
from custom_components.adlar_heatpump.core.energy.ledger import LedgerSample, heat_power_w
from custom_components.adlar_heatpump.hub.report import build_report
from custom_components.adlar_heatpump.smart.manager import SmartManager, system_entry_id

from ..conftest import (
    AURORA_STATUS,
    DEVICE_ID,
    FJORD_STATUS,
    LOCAL_KEY,
    FakeTuya,
    FakeTuyaDevice,
    entity_id,
    make_entry,
    setup_entry,
    wait_for,
)
from .test_smart_manager import smart_entry

FJORD_ID = "bf0000000000fjordabc"
PUMP = "sensor.circulation_pump_power"
STEP = 30_000
MANAGER = "custom_components.adlar_heatpump.smart.manager"


def _manager(entry: MockConfigEntry) -> SmartManager:
    manager = entry.runtime_data.smart
    assert isinstance(manager, SmartManager)
    return manager


def _feed(manager: SmartManager, sample: LedgerSample | None, start: float, minutes: int) -> None:
    for i in range(minutes * 2 + 1):
        manager.ledger.sample(start + i * STEP, manager.tz, sample)


def _now_ms() -> float:
    from homeassistant.util import dt as dt_util

    return dt_util.utcnow().timestamp() * 1000


async def _publish(hass: HomeAssistant, manager: SmartManager) -> None:
    manager._publish_ledger(_now_ms())
    manager._notify()
    await hass.async_block_till_done()


async def test_aurora_sample_sensors_and_heat_produced(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Flow × ΔT heat and power module electricity become the COP / heat produced sensors."""
    entry = smart_entry()
    await setup_entry(hass, entry)
    manager = _manager(entry)
    assert {"ledger", "ledger_split", "heat_produced", "system_cop"} <= manager.groups
    cop_24h = entity_id(hass, "sensor", "cop_24h")
    assert hass.states.get(cop_24h).state == STATE_UNAVAILABLE  # nothing measured yet
    for key in ("cop_7d", "cop_30d", "space_heating_cop_7d", "dhw_cop_7d", "system_cop_7d"):
        entity_id(hass, "sensor", key)

    sample = manager._ledger_sample(_now_ms())
    assert sample is not None
    assert sample.use == "space_heating"  # heating_and_hot_water: no signal which side runs
    assert sample.running and sample.power_w == pytest.approx(1045)
    assert sample.heat_w == pytest.approx(heat_power_w(18, 30, 34))
    assert not sample.heat_estimated

    _feed(manager, sample, _now_ms() - 61 * 60_000, 60)
    await _publish(hass, manager)
    state = hass.states.get(cop_24h)
    expected = heat_power_w(18, 30, 34) / 1045
    assert float(state.state) == pytest.approx(expected, abs=0.01)
    assert state.attributes["electricity_kwh"] == pytest.approx(1.045, abs=0.001)
    assert state.attributes["standby_kwh"] == 0
    heat = float(hass.states.get(entity_id(hass, "sensor", "heat_produced")).state)
    assert heat == pytest.approx(heat_power_w(18, 30, 34) / 1000, abs=0.01)
    system = hass.states.get(entity_id(hass, "sensor", "system_cop_24h"))
    assert float(system.state) == pytest.approx(expected, abs=0.01)
    assert system.attributes["devices"] == [entry.title]
    diagnostics = manager.diagnostics()
    assert diagnostics["ledger"]["hours_stored"] >= 1
    assert diagnostics["system_cop"]["devices"] == [entry.title]


async def test_aurora_sample_classification(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Hot-water-only, cooling, no flow (estimate), no power module and disconnected."""
    entry = smart_entry()
    await setup_entry(hass, entry)
    manager = _manager(entry)
    coordinator = manager.coordinator
    now = _now_ms()

    coordinator._apply({2: "hot_water"}, full=False, optimistic=False)
    assert manager._ledger_sample(now).use == "hot_water"
    coordinator._apply({2: "cold"}, full=False, optimistic=False)
    cooling = manager._ledger_sample(now)
    assert cooling.use == "cooling" and cooling.heat_w is None
    coordinator._apply({2: "heating", 27: False, 20: 0}, full=False, optimistic=False)
    idle = manager._ledger_sample(now)
    assert not idle.running and idle.heat_w is None
    # DPS 27 stuck on while the compressor stopped (live Aurora): the frequency decides
    coordinator._apply({27: True, 20: 0}, full=False, optimistic=False)
    stuck = manager._ledger_sample(now)
    assert not stuck.running and stuck.heat_w is None
    coordinator._apply({27: True, 33: True}, full=False, optimistic=False)
    assert manager._ledger_sample(now).defrost

    coordinator.data.pop(39)  # no flow known: COP × power estimate
    manager.values["cop"] = 4.0
    estimate = manager._ledger_sample(now)
    assert estimate.heat_estimated and estimate.heat_w == pytest.approx(4.0 * 1045)

    coordinator._apply({106: 0}, full=False, optimistic=False)  # no power module
    assert manager._ledger_sample(now).power_w is None

    with patch.object(type(coordinator), "connected", new=False):
        assert manager._ledger_sample(now) is None


async def test_extra_power_in_system_cop(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Extra power sensors (kW converted) add to the system COP electricity only."""
    hass.states.async_set(PUMP, "0.06", {ATTR_UNIT_OF_MEASUREMENT: "kW"})
    entry = smart_entry(options={"sources": {"system_extra_power_entities": [PUMP]}})
    await setup_entry(hass, entry)
    manager = _manager(entry)
    assert manager.extra_ledger is not None
    start = _now_ms() - 61 * 60_000
    with patch(f"{MANAGER}._now_ms") as now:
        for i in range(121):
            now.return_value = start + i * STEP
            manager._ledger_tick()
    await hass.async_block_till_done()
    assert manager.extra_ledger.totals(_now_ms(), manager.tz, 24).elec_idle == pytest.approx(0.06)
    own = hass.states.get(entity_id(hass, "sensor", "cop_24h"))
    system = hass.states.get(entity_id(hass, "sensor", "system_cop_24h"))
    assert system.attributes["extra_electricity_kwh"] == pytest.approx(0.06, abs=0.001)
    assert system.attributes["electricity_kwh"] == pytest.approx(
        own.attributes["electricity_kwh"] + 0.06, abs=0.002
    )
    assert float(system.state) < float(own.state)


@pytest.fixture
def fakes() -> Generator[dict[str, FakeTuya]]:
    """Fake Aurora and Fjord Pro devices, chosen by device id."""
    devices = {DEVICE_ID: FakeTuya(AURORA_STATUS), FJORD_ID: FakeTuya(FJORD_STATUS)}
    devices[FJORD_ID].accepted_versions = {3.5}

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


async def test_fjord_ledger_and_system_cop(
    hass: HomeAssistant, fakes: dict[str, FakeTuya], hass_ws_client: Any
) -> None:
    """Fjord interval energy + accepted cycles feed its ledger and the Aurora's system COP."""
    aurora = make_entry("aurora")
    await setup_entry(hass, aurora)
    fjord = _fjord_entry()
    await setup_entry(hass, fjord)
    assert system_entry_id(hass) == aurora.entry_id
    aurora_smart, fjord_smart = _manager(aurora), _manager(fjord)
    assert "system_cop" in aurora_smart.groups and "system_cop" not in fjord_smart.groups
    assert "ledger" in fjord_smart.groups and "heat_produced" not in fjord_smart.groups

    fakes[FJORD_ID].push({160: 250})  # 0.25 kWh compressor energy of the last interval
    await wait_for(lambda: fjord_smart.ledger.totals(_now_ms(), fjord_smart.tz, 2).elec_dhw > 0)
    assert fjord_smart.ledger.totals(_now_ms(), fjord_smart.tz, 2).elec_dhw == pytest.approx(0.25)
    end = _now_ms() - 60_000
    cycle = HotWaterCycle(end - 3_600_000, end, 45, 50, 1.0, 0.25, 4.0)
    fjord_smart._hot_water_outcomes([CycleOutcome(end_ms=end, cycle=cycle)], _now_ms())
    assert fjord_smart.ledger.heat_produced_kwh == pytest.approx(1.0)
    fjord_smart._notify()  # the real callers (DPS update, energy tick) notify
    await hass.async_block_till_done()
    fjord_cop = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{FJORD_ID}_cop_24h")
    assert fjord_cop is not None
    assert float(hass.states.get(fjord_cop).state) == pytest.approx(4.0)

    sample = aurora_smart._ledger_sample(_now_ms())
    _feed(aurora_smart, sample, _now_ms() - 61 * 60_000, 60)
    titles = [title for title, _ledger in aurora_smart.system_ledgers()[0]]
    assert titles == [aurora.title, fjord.title]
    system = aurora_smart.system_totals(_now_ms(), 24)
    own = aurora_smart.ledger.totals(_now_ms(), aurora_smart.tz, 24)
    assert system.heat == pytest.approx(own.heat + 1.0)
    assert system.electricity == pytest.approx(own.electricity + 0.25)

    report = build_report(aurora.runtime_data.hub)
    assert report["current"]["system_cop"] == pytest.approx(system.cop, abs=0.01)
    assert report["water_heaters"][0]["current"]["ledger_cop"] == pytest.approx(4.0)

    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/cop", "entry_id": aurora.entry_id, "days": 7}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    result = msg["result"]
    assert result["split"] is True
    assert len(result["days"]) == 7
    assert result["days"][-1]["electricity_kwh"] > 0
    assert result["windows"]["24h"]["cop"] == pytest.approx(own.cop, abs=0.01)
    assert result["system"]["devices"] == [aurora.title, fjord.title]
    assert result["system"]["windows"]["24h"]["cop"] == pytest.approx(system.cop, abs=0.01)
    await client.send_json_auto_id(
        {"type": "adlar_heatpump/hub/cop", "entry_id": aurora.entry_id, "days": 99}
    )
    assert not (await client.receive_json())["success"]


async def test_ledger_survives_reload(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The ledger is saved in the history Store and restored."""
    entry = smart_entry()
    await setup_entry(hass, entry)
    manager = _manager(entry)
    _feed(manager, manager._ledger_sample(_now_ms()), _now_ms() - 31 * 60_000, 30)
    produced = manager.ledger.heat_produced_kwh
    assert produced > 0
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _manager(entry).ledger.heat_produced_kwh == pytest.approx(produced)
    assert _manager(entry).ledger.buckets == manager.ledger.buckets


async def test_ledger_tick_publishes_every_five_minutes(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """The 30 s tick integrates every time but republishes the sensors only every 5 minutes."""
    entry = smart_entry()
    await setup_entry(hass, entry)
    manager = _manager(entry)
    start = _now_ms() - 61 * 60_000
    with (
        patch(f"{MANAGER}._now_ms") as now,
        patch.object(manager, "_publish_ledger", wraps=manager._publish_ledger) as publish,
    ):
        for i in range(21):  # 10 minutes of 30 s ticks
            now.return_value = start + i * STEP
            manager._ledger_tick()
    assert publish.call_count == 3  # 0, 5 and 10 minutes
    assert manager.ledger.totals(start + 20 * STEP, manager.tz, 24).electricity > 0
