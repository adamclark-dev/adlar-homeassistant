"""Integration tests of the compressor cycle tracker and the cycle guard (hub manager, 0.10.0)."""

from __future__ import annotations

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.adlar_heatpump.const import DOMAIN
from custom_components.adlar_heatpump.core.hub.cycling import CompressorCycles
from custom_components.adlar_heatpump.hub.const import COMPRESSOR_STARTS_KEY
from custom_components.adlar_heatpump.hub.manager import HubManager, _now_ms

from ..conftest import DEVICE_ID, FakeTuya, make_entry, setup_entry, wait_for

TRV = "climate.living_trv"
SENSOR = "sensor.living_temperature"
MIN = 60_000


def _states(hass: HomeAssistant, room_temperature: float) -> None:
    hass.states.async_set(
        TRV,
        "heat",
        {
            "hvac_modes": ["off", "heat"],
            "current_temperature": room_temperature,
            "temperature": 21.0,
            "min_temp": 5,
            "max_temp": 30,
            "target_temp_step": 0.5,
        },
    )
    hass.states.async_set(SENSOR, str(room_temperature), {ATTR_UNIT_OF_MEASUREMENT: "°C"})


def _short_runs(now: float, count: int = 3, run_min: float = 10) -> CompressorCycles:
    """``count`` runs of ``run_min``, 5 min apart, the last one stopped a minute ago."""
    runs = []
    end = now - MIN
    for _ in range(count):
        runs.insert(0, (end - run_min * MIN, end))
        end -= (run_min + 5) * MIN
    return CompressorCycles(
        runs=runs, running=False, off_since_ms=now - MIN, last_seen_ms=now - 30_000
    )


async def _setup(hass: HomeAssistant, temperature: float) -> tuple[MockConfigEntry, HubManager]:
    _states(hass, temperature)
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    async_mock_service(hass, "climate", "set_temperature")
    async_mock_service(hass, "climate", "set_hvac_mode")
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    hub._compressor_running = lambda: False  # type: ignore[method-assign]
    await hub.async_save_settings({"min_run_min": 30, "min_off_min": 0})
    await hub.async_save_room(
        {"name": "Living room", "trvs": [TRV], "temperature_sensor": SENSOR, "comfort_temp": 21}
    )
    hub.flow.heat_changed_ms = _now_ms() - 120 * MIN  # heating has run long enough
    return entry, hub


def _space_writes(fake: FakeTuya) -> list[tuple[str, object]]:
    return [write for write in fake.writes if write[0] == "2"]


async def test_cycle_guard_holds_heating_off_until_a_room_cools(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Short runs + comfortable rooms -> heating held off; a cold room ends the hold."""
    events: list[Event] = []
    hass.bus.async_listen("adlar_heatpump_event", events.append)
    # 20.75 °C: calling for heat (below 20.8) but within 0.3 °C of the 21 °C target
    _entry, hub = await _setup(hass, 20.75)
    hub.cycles = _short_runs(_now_ms())
    await hub.async_evaluate()
    await hass.async_block_till_done()

    assert _space_writes(aurora_fake)[-1] == ("2", "hot_water")
    assert hub.guard.active
    status = hub.status()
    assert status["flow"]["reason"] == "cycle_guard"
    assert status["cycling"]["guard_active"] and status["cycling"]["guard_until"]
    assert status["cycling"]["median_run_min"] == 10.0
    assert [e.data for e in events if e.data.get("type") == "hub_heat_off"][-1]["reason"] == (
        "cycle_guard"
    )

    # the room calls and min_off is 0, but the guard keeps heating off
    writes = len(_space_writes(aurora_fake))
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert len(_space_writes(aurora_fake)) == writes
    assert hub.guard.active

    # comfort wins: more than 0.3 °C below target -> released, heating back on
    _states(hass, 20.6)
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert not hub.guard.active
    assert _space_writes(aurora_fake)[-1] == ("2", "heating_and_hot_water")


async def test_cycle_guard_max_off(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """The guard ends after cycle_guard_max_off_min; heating resumes normally."""
    _entry, hub = await _setup(hass, 20.75)
    await hub.async_save_settings({"cycle_guard_max_off_min": 30})
    hub.cycles = _short_runs(_now_ms())
    await hub.async_evaluate()
    assert hub.guard.active
    assert hub.guard.until_ms - hub.guard.since_ms == 30 * MIN

    hub.guard.until_ms = _now_ms() - 1
    await hub.async_evaluate()
    await hass.async_block_till_done()
    assert not hub.guard.active
    # the room still calls -> normal path switches heating on (min_off 0)
    assert _space_writes(aurora_fake)[-1] == ("2", "heating_and_hot_water")


async def test_cycle_guard_conditions(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """No hold: long runs, a cold room, min_run not reached, a boost, or the guard off."""
    _entry, hub = await _setup(hass, 20.75)
    hub.cycles = _short_runs(_now_ms(), run_min=40)  # runs long enough
    await hub.async_evaluate()
    assert not hub.guard.active

    hub.cycles = _short_runs(_now_ms())
    hub.flow.heat_changed_ms = _now_ms() - 10 * MIN  # heating on for less than min_run
    await hub.async_evaluate()
    assert not hub.guard.active

    hub.flow.heat_changed_ms = _now_ms() - 120 * MIN
    room_id = hub.config.rooms[0].id
    await hub.async_set_boost(room_id, 30)
    assert not hub.guard.active
    await hub.async_set_boost(room_id, 0)
    assert hub.guard.active  # boost over: the guard may hold
    # switching the guard off releases it; heating comes back (the room calls)
    await hub.async_save_settings({"cycle_guard": False})
    await hass.async_block_till_done()
    assert not hub.guard.active
    assert _space_writes(aurora_fake)[-1] == ("2", "heating_and_hot_water")

    # guard off: no hold
    hub.flow.heat_changed_ms = _now_ms() - 120 * MIN
    await hub.async_evaluate()
    assert not hub.guard.active

    await hub.async_save_settings({"cycle_guard": True})
    _states(hass, 20.6)  # comfort first
    await hub.async_evaluate()
    assert not hub.guard.active


async def test_cycle_guard_released_when_user_switches_heating_on(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Heating switched on outside the hub ends the hold (no fight with the user)."""
    _entry, hub = await _setup(hass, 20.75)
    hub.cycles = _short_runs(_now_ms())
    await hub.async_evaluate()
    assert hub.guard.active
    hub._heat_pump_mode = lambda: (True, "heat", True)  # type: ignore[method-assign]
    writes = len(_space_writes(aurora_fake))
    await hub.async_evaluate()
    assert not hub.guard.active
    assert len(_space_writes(aurora_fake)) == writes  # not switched off again


async def test_compressor_starts_sensor_and_tracking(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """Coordinator updates feed the tracker; the diagnostic sensor shows starts (24 h)."""
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    assert hub.cycling is hub.cycles
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{DEVICE_ID}_{COMPRESSOR_STARTS_KEY}"
    )
    assert entity_id is not None
    running = [False]
    hub._compressor_running = lambda: running[0]  # type: ignore[method-assign]
    hub._on_coordinator_update()
    running[0] = True
    hub._on_coordinator_update()
    await hass.async_block_till_done()
    assert hub.cycles.starts_between(_now_ms() - 60_000, _now_ms() + 1) == 1
    state = hass.states.get(entity_id)
    assert state is not None and state.state == "1"
    assert state.attributes["guard_active"] is False
    assert hub.status()["cycling"]["starts_24h"] == 1

    # persisted
    assert hub._data_to_save()["cycles"]["running"] is True


async def test_compressor_frequency_wins_over_stuck_dps_27(
    hass: HomeAssistant, aurora_fake: FakeTuya
) -> None:
    """DPS 27 stays on (live Aurora): starts / stops come from the frequency (0.11.0 fix)."""
    entry = make_entry("aurora")
    await setup_entry(hass, entry)
    hub = entry.runtime_data.hub
    assert isinstance(hub, HubManager)
    coordinator = hub.coordinator
    smart = entry.runtime_data.smart
    assert smart is not None

    for frequency in (0, 45, 0, 52, 0):
        aurora_fake.push({20: frequency, 27: True})
        await wait_for(lambda f=frequency: coordinator.get_raw(20) == f)
        await hass.async_block_till_done()
        assert coordinator.compressor_running() is (frequency > 0)
        assert hub._compressor_running() is (frequency > 0)
        assert smart.stats.running is (frequency > 0)  # daily statistics observe the same
    assert hub.cycles.starts_between(_now_ms() - 60_000, _now_ms() + 1) == 2

    # no frequency reported: DPS 27 is the fallback
    coordinator.data.pop(20)
    assert coordinator.compressor_running() is True
    coordinator.data[27] = False
    assert coordinator.compressor_running() is False
