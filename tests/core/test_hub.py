"""Unit tests of the pure heating hub logic (core/hub)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from custom_components.adlar_heatpump.core.hub.demand import house_demand, weighted_indoor
from custom_components.adlar_heatpump.core.hub.flow import (
    FLOW_ADJUSTMENT_LIMIT,
    FlowState,
    flow_step,
    heat_request,
    heat_wait_reason,
)
from custom_components.adlar_heatpump.core.hub.model import (
    HubConfig,
    HubSettings,
    HubValidationError,
    Room,
)
from custom_components.adlar_heatpump.core.hub.room import (
    RoomState,
    WindowState,
    calling_for_heat,
    effective_mode,
    evaluate_room,
    room_temperature,
)
from custom_components.adlar_heatpump.core.hub.trv import (
    TrvBackoff,
    TrvCommand,
    TrvInfo,
    backoff_delay_ms,
    plan_trv,
    trv_reported_change,
    trv_setpoint,
    valve_entity_rank,
    valve_from_attributes,
)

MIN = 60_000


def _room(**kwargs: object) -> Room:
    return Room.parse({"name": "Living", "trvs": ["climate.trv_a"], **kwargs}, "r1")


def _state(
    room_id: str = "r1",
    *,
    temperature: float | None = 20.0,
    target: float | None = 21.0,
    calling: bool = True,
    valve: float | None = None,
    weight: float = 1.0,
) -> RoomState:
    deficit = None if temperature is None or target is None else max(0.0, target - temperature)
    return RoomState(
        room_id=room_id,
        temperature=temperature,
        target=target,
        effective_mode="comfort" if target is not None else "off",
        calling=calling,
        deficit=deficit,
        valve_pct=valve,
        weight=weight,
    )


# ---------------------------------------------------------------- model


def test_room_parse_and_validation() -> None:
    room = _room(valve_entities={"climate.trv_a": "sensor.trv_a_valve"}, window_sensors=None)
    assert room.to_dict()["valve_entities"] == {"climate.trv_a": "sensor.trv_a_valve"}
    assert room.window_sensors == []
    with pytest.raises(HubValidationError, match="name"):
        Room.parse({"name": " "}, "x")
    with pytest.raises(HubValidationError, match="trvs"):
        Room.parse({"name": "A", "trvs": ["sensor.x"]}, "x")
    with pytest.raises(HubValidationError, match="valve_entities"):
        Room.parse({"name": "A", "valve_entities": {"climate.other": "sensor.v"}}, "x")
    with pytest.raises(HubValidationError, match="comfort_temp"):
        Room.parse({"name": "A", "comfort_temp": 40}, "x")
    with pytest.raises(HubValidationError, match="mode"):
        Room.parse({"name": "A", "mode": "away"}, "x")


def test_config_save_room_create_update_unique_trvs() -> None:
    config = HubConfig()
    room, created = config.save_room({"name": "Living", "trvs": ["climate.a"]}, "id1")
    assert created and room.id == "id1"
    updated, created = config.save_room({"id": "id1", "comfort_temp": 22}, "unused")
    assert not created and updated.comfort_temp == 22 and updated.trvs == ["climate.a"]
    with pytest.raises(HubValidationError, match="already belongs"):
        config.save_room({"name": "Kitchen", "trvs": ["climate.a"]}, "id2")
    with pytest.raises(KeyError):
        config.save_room({"id": "nope", "name": "X"}, "id3")
    restored = HubConfig.from_dict(config.to_dict())
    assert restored.to_dict() == config.to_dict()
    config.remove_room("id1")
    assert config.rooms == []


def test_settings_merge_and_lenient_restore() -> None:
    settings = HubSettings().merged({"flow_control": "deficit", "control_interval_min": 10})
    assert settings.flow_control == "deficit" and settings.control_interval_min == 10
    with pytest.raises(HubValidationError):
        HubSettings().merged({"flow_step_c": 10})
    with pytest.raises(HubValidationError):
        HubSettings().merged({"unknown": 1})
    restored = HubSettings.from_dict({"flow_step_c": 99, "min_run_min": 30})
    assert restored.flow_step_c == 1.0 and restored.min_run_min == 30


# ---------------------------------------------------------------- room


def test_effective_mode_precedence() -> None:
    # 0.7.0: an open window ranks above a room switched off (both mean no heating)
    assert effective_mode("off", window_open=True, boost_active=True) == "window"
    assert effective_mode("off", window_open=False, boost_active=True) == "off"
    assert effective_mode("eco", window_open=True, boost_active=True) == "window"
    assert effective_mode("eco", window_open=False, boost_active=True) == "boost"
    assert effective_mode("eco", window_open=False, boost_active=False) == "eco"


def test_calling_hysteresis() -> None:
    assert not calling_for_heat(20.85, 21.0, was_calling=False)
    assert calling_for_heat(20.75, 21.0, was_calling=False)
    assert calling_for_heat(21.05, 21.0, was_calling=True)
    assert not calling_for_heat(21.1, 21.0, was_calling=True)
    assert not calling_for_heat(None, 21.0, was_calling=True)
    assert not calling_for_heat(15.0, None, was_calling=True)


def test_evaluate_room_targets() -> None:
    room = _room(comfort_temp=21, eco_temp=17)
    boost = evaluate_room(
        room,
        temperature=20,
        window_open=False,
        boost_active=True,
        was_calling=False,
        valve_pct=50,
        boost_delta_c=2,
    )
    assert boost.target == 23 and boost.calling and boost.deficit == 3
    window = evaluate_room(
        room,
        temperature=20,
        window_open=True,
        boost_active=True,
        was_calling=True,
        valve_pct=None,
        boost_delta_c=2,
    )
    assert window.target is None and not window.calling and not window.heated
    assert room_temperature(None, [20.0, 21.0]) == 20.5
    assert room_temperature(19.0, [25.0]) == 19.0
    assert room_temperature(None, []) is None


def test_window_delays() -> None:
    window = WindowState()
    window.observe(True, 0)
    assert window.evaluate(10_000, 60, 120) == 60_000
    assert not window.effective
    assert window.evaluate(60_000, 60, 120) is None
    assert window.effective
    window.observe(False, 70_000)
    assert window.evaluate(100_000, 60, 120) == 190_000
    assert window.effective
    window.evaluate(190_000, 60, 120)
    assert not window.effective


# ---------------------------------------------------------------- TRV


def _trv(**kwargs: object) -> TrvInfo:
    values: dict[str, object] = {
        "available": True,
        "hvac_mode": "heat",
        "hvac_modes": ("off", "heat"),
        "current_temperature": 23.0,
        "setpoint": 21.0,
    }
    values.update(kwargs)
    return TrvInfo("climate.trv_a", **values)  # type: ignore[arg-type]


def test_trv_setpoint_compensation_rounding_and_limits() -> None:
    # TRV reads 2.3 °C above the room: setpoint 21 + 2.3 -> 23.5 (0.5 step)
    assert trv_setpoint(_trv(), 21.0, 20.7) == 23.5
    # compensation is clamped to 0..5
    assert trv_setpoint(_trv(current_temperature=30.0), 21.0, 20.0) == 26.0
    assert trv_setpoint(_trv(current_temperature=18.0), 21.0, 20.0) == 21.0
    assert trv_setpoint(_trv(max_temp=22.0), 21.0, 19.0) == 22.0
    # no room sensor: plain target
    assert trv_setpoint(_trv(), 21.0, None) == 21.0


def test_plan_trv_threshold_and_rate_limit() -> None:
    trv = _trv(setpoint=21.0, current_temperature=21.0)
    no_write = plan_trv(
        trv, 21.2, room_temperature=None, compensate=False, last_write_ms=None, now_ms=0
    )
    assert no_write.command is None
    plan = plan_trv(
        trv, 22.0, room_temperature=None, compensate=False, last_write_ms=None, now_ms=0
    )
    assert plan.command is not None and plan.command.temperature == 22.0
    limited = plan_trv(
        trv, 22.0, room_temperature=None, compensate=False, last_write_ms=0, now_ms=30_000
    )
    assert limited.command is None and limited.retry_at_ms == 60_000
    later = plan_trv(
        trv, 22.0, room_temperature=None, compensate=False, last_write_ms=0, now_ms=60_000
    )
    assert later.command is not None


def test_plan_trv_off_and_mode_transitions_ignore_rate_limit() -> None:
    off = plan_trv(_trv(), None, room_temperature=None, compensate=False, last_write_ms=0, now_ms=1)
    assert off.command is not None and off.command.hvac_mode == "off"
    no_off_mode = plan_trv(
        _trv(hvac_modes=("heat",)),
        None,
        room_temperature=None,
        compensate=False,
        last_write_ms=0,
        now_ms=1,
    )
    assert no_off_mode.command is not None and no_off_mode.command.temperature == 5.0
    back_on = plan_trv(
        _trv(hvac_mode="off"),
        21.0,
        room_temperature=None,
        compensate=False,
        last_write_ms=0,
        now_ms=1,
    )
    assert back_on.command is not None
    assert back_on.command.hvac_mode == "heat" and back_on.command.temperature == 21.0
    assert (
        plan_trv(
            _trv(available=False),
            21,
            room_temperature=None,
            compensate=False,
            last_write_ms=None,
            now_ms=0,
        ).command
        is None
    )


def test_valve_detection() -> None:
    assert valve_from_attributes({"pi_heating_demand": 40}) == 40
    assert valve_from_attributes({"position": "55"}) == 55
    assert valve_from_attributes({"valve_position": 140}) is None
    assert valve_entity_rank("sensor", ("trv_pi_heating_demand",)) == 0
    assert valve_entity_rank("number", ("valve_opening_degree",)) is None
    assert valve_entity_rank("sensor", ("trv_battery",)) is None
    sensor = valve_entity_rank("sensor", ("trv_position",))
    number = valve_entity_rank("number", ("trv_position",))
    assert sensor is not None and number is not None and sensor < number


# ---------------------------------------------------------------- demand


def test_house_demand_and_weighted_indoor() -> None:
    states = [
        _state("a", valve=80, weight=1),
        _state("b", temperature=21.5, calling=False, weight=1),
        _state("c", target=None, calling=False),
    ]
    result = house_demand(states)
    assert result.demand_pct == 40 and result.demand_room_id == "a"
    deficit_only = house_demand([_state("a", temperature=20.25, target=21.0)])
    assert deficit_only.demand_pct == 50
    assert house_demand([]).demand_room_id is None
    indoor = weighted_indoor([_state("a", weight=3), _state("b", temperature=22, target=19)])
    assert indoor is not None
    assert indoor.temperature == 20.5 and indoor.target == 20.5
    assert weighted_indoor([_state(temperature=None)]) is None


# ---------------------------------------------------------------- flow


def test_flow_steps_and_clamp() -> None:
    settings = HubSettings()
    state = FlowState()
    assert flow_step(state, [_state(valve=100)], settings, 1) == 1.0
    assert state.reason == "valve_open"
    # not due before the control interval
    assert flow_step(state, [_state(valve=100)], settings, 2 * MIN) == 0.0
    now = 1
    for _ in range(5):
        now += 5 * MIN
        flow_step(state, [_state(valve=100)], settings, now)
    assert state.adjustment_c == FLOW_ADJUSTMENT_LIMIT
    now += 5 * MIN
    assert flow_step(state, [_state(temperature=20.9, valve=30)], settings, now) == -1.0
    assert state.reason == "valves_throttled"
    now += 5 * MIN
    assert flow_step(state, [_state(temperature=20.5, valve=30)], settings, now) == 0
    assert state.reason == "hold"
    now += 5 * MIN
    assert flow_step(state, [_state(calling=False)], settings, now) == 0
    assert state.reason == "no_demand"
    now += 5 * MIN
    # no valve data: decay towards 0
    assert flow_step(state, [_state(valve=None)], settings, now) == -1.0


def test_flow_modes() -> None:
    state = FlowState(adjustment_c=2.0)
    assert flow_step(state, [], HubSettings(flow_control="deficit"), 1) == -2.0
    assert state.adjustment_c == 0 and state.reason == "deficit"
    flow_step(state, [], HubSettings(flow_control="off"), 2)
    assert state.reason == "off"
    assert FlowState.from_dict(FlowState(adjustment_c=9).to_dict()).adjustment_c == 3.0


def test_heat_requests_respect_min_run_and_min_off() -> None:
    """The rule before 0.12.1 (``heat_off_when_satisfied``): off as soon as no room calls."""
    settings = HubSettings(min_run_min=20, min_off_min=10, heat_off_when_satisfied=True)
    state = FlowState()
    state.observe_heat(True, "heat", 0)
    idle = [_state(temperature=21.5, calling=False)]
    assert heat_request(state, idle, settings, 10 * MIN, space="heat") is None
    assert heat_wait_reason(state, idle, settings, 10 * MIN, space="heat") == "min_run"
    assert heat_request(state, idle, settings, 20 * MIN, space="heat") == "off"
    assert state.request_reason == "satisfied" and state.warm_since_ms is None
    # unknown room temperature: never switch off
    assert (
        heat_request(
            state, [_state(temperature=None, calling=False)], settings, 60 * MIN, space="heat"
        )
        is None
    )
    # switched off by the hub
    state.heat_running, state.heat_changed_ms, state.heat_off_by_hub = False, 20 * MIN, True
    calling = [_state()]
    assert heat_request(state, calling, settings, 25 * MIN, space=None) is None
    assert heat_wait_reason(state, calling, settings, 25 * MIN, space=None) == "min_off"
    assert heat_request(state, calling, settings, 30 * MIN, space=None) == "on"
    assert state.request_reason == "rooms"
    # switched off by the user: the hub does not switch it on
    state.heat_off_by_hub = False
    assert heat_request(state, calling, settings, 90 * MIN, space=None) is None
    # cooling is never touched
    assert heat_request(state, idle, settings, 90 * MIN, space="cool") is None


def _running(at_ms: float = 0) -> FlowState:
    state = FlowState()
    state.observe_heat(True, "heat", at_ms)
    return state


def test_heat_stays_on_when_rooms_reach_target() -> None:
    """Default rule (0.12.1): rooms at target (not calling) keep heating on at low power."""
    settings = HubSettings(min_run_min=20)
    assert not settings.heat_off_when_satisfied
    state = _running()
    at_target = [_state(temperature=21.2, calling=False)]  # below target + 0.5 margin
    for minute in range(0, 240, 5):
        assert heat_request(state, at_target, settings, minute * MIN, space="heat") is None
        assert heat_wait_reason(state, at_target, settings, minute * MIN, space="heat") is None
    assert state.warm_since_ms is None


def test_heat_off_after_delay_with_margin() -> None:
    """Every room >= target + margin continuously for the delay -> off (``rooms_warm``)."""
    settings = HubSettings(min_run_min=20, heat_off_margin_c=0.5, heat_off_delay_min=30)
    state = _running()
    warm = [
        _state("r1", temperature=21.5, calling=False),  # exactly target + margin
        _state("r2", temperature=22.4, calling=False),
        _state("r3", temperature=None, target=21.0, calling=False),  # unknown: ignored
        _state("r4", temperature=15.0, target=None, calling=False),  # off: ignored
    ]
    assert heat_request(state, warm, settings, 10 * MIN, space="heat") is None
    assert state.warm_since_ms == 10 * MIN
    assert heat_request(state, warm, settings, 39 * MIN, space="heat") is None
    assert heat_request(state, warm, settings, 40 * MIN, space="heat") == "off"
    assert state.request_reason == "rooms_warm"


def test_warm_since_resets_when_a_room_cools() -> None:
    settings = HubSettings(min_run_min=0, heat_off_delay_min=30)
    state = _running()
    warm = [
        _state("r1", temperature=21.6, calling=False),
        _state("r2", temperature=21.8, calling=False),
    ]
    almost = [
        _state("r1", temperature=21.4, calling=False),
        _state("r2", temperature=21.8, calling=False),
    ]
    assert heat_request(state, warm, settings, 0, space="heat") is None
    assert state.warm_since_ms == 0
    assert heat_request(state, almost, settings, 20 * MIN, space="heat") is None
    assert state.warm_since_ms is None
    assert heat_request(state, warm, settings, 25 * MIN, space="heat") is None
    assert state.warm_since_ms == 25 * MIN
    assert heat_request(state, warm, settings, 54 * MIN, space="heat") is None
    assert heat_request(state, warm, settings, 55 * MIN, space="heat") == "off"
    # a calling room also breaks the warm period
    state = _running()
    heat_request(state, warm, settings, 0, space="heat")
    heat_request(state, [*warm, _state("r3", calling=True)], settings, 10 * MIN, space="heat")
    assert state.warm_since_ms is None
    # no room with a known temperature: never warm
    state = _running()
    unknown = [_state(temperature=None, calling=False)]
    assert heat_request(state, unknown, settings, 0, space="heat") is None
    assert heat_request(state, unknown, settings, 120 * MIN, space="heat") is None
    assert state.warm_since_ms is None


def test_heat_off_when_warm_outside() -> None:
    """Outdoor >= heat_off_outdoor_c and no room calling -> off at once (``outdoor_warm``)."""
    settings = HubSettings(min_run_min=20, heat_off_outdoor_c=16.0)
    state = _running()
    idle = [_state(temperature=21.0, calling=False)]
    assert heat_request(state, idle, settings, 25 * MIN, space="heat", outdoor=15.9) is None
    assert heat_request(state, idle, settings, 25 * MIN, space="heat", outdoor=None) is None
    calling = [_state(temperature=20.0, calling=True)]
    assert heat_request(state, calling, settings, 25 * MIN, space="heat", outdoor=18.0) is None
    assert heat_request(state, idle, settings, 25 * MIN, space="heat", outdoor=16.0) == "off"
    assert state.request_reason == "outdoor_warm"


def test_warm_outside_does_not_block_price_boost() -> None:
    """A cheap-hour price boost (0.12.0) keeps heating on although it is warm outside."""
    settings = HubSettings(min_run_min=0, heat_off_delay_min=30)
    state = _running()
    boosted = [replace(_state(temperature=21.3, target=21.5, calling=False), price_adjust_c=0.5)]
    for minute in (0, 30, 60):
        assert (
            heat_request(state, boosted, settings, minute * MIN, space="heat", outdoor=20.0) is None
        )
        assert (
            heat_wait_reason(state, boosted, settings, minute * MIN, space="heat", outdoor=20.0)
            is None
        )
    # a comfort dip (negative adjustment) does not hold heating on
    dipped = [replace(_state(temperature=21.3, target=21.0, calling=False), price_adjust_c=-0.5)]
    assert heat_request(state, dipped, settings, 90 * MIN, space="heat", outdoor=20.0) == "off"
    assert state.request_reason == "outdoor_warm"
    # warm by the margin above the boosted target: off after the delay
    state = _running()
    warm = [replace(_state(temperature=22.0, target=21.5, calling=False), price_adjust_c=0.5)]
    assert heat_request(state, warm, settings, 0, space="heat", outdoor=20.0) is None
    assert heat_request(state, warm, settings, 30 * MIN, space="heat", outdoor=20.0) == "off"
    assert state.request_reason == "rooms_warm"


def test_new_rule_respects_min_run() -> None:
    settings = HubSettings(min_run_min=60, heat_off_delay_min=5)
    state = _running()
    warm = [_state(temperature=22.0, calling=False)]
    assert heat_request(state, warm, settings, 0, space="heat", outdoor=20.0) is None
    assert heat_request(state, warm, settings, 30 * MIN, space="heat", outdoor=20.0) is None
    assert heat_wait_reason(state, warm, settings, 30 * MIN, space="heat", outdoor=20.0) == (
        "min_run"
    )
    assert heat_request(state, warm, settings, 60 * MIN, space="heat", outdoor=20.0) == "off"


def test_no_heated_room_switches_off_after_delay() -> None:
    settings = HubSettings(min_run_min=0, heat_off_delay_min=30)
    state = _running()
    all_off = [_state(temperature=19.0, target=None, calling=False)]
    assert heat_request(state, all_off, settings, 0, space="heat") is None
    assert heat_request(state, all_off, settings, 30 * MIN, space="heat") == "off"
    assert state.request_reason == "rooms_off"


def test_heat_on_path_unchanged_under_new_rule() -> None:
    settings = HubSettings(min_off_min=10)
    state = FlowState(heat_running=False, heat_changed_ms=0, heat_off_by_hub=True)
    calling = [_state()]
    idle = [_state(temperature=21.0, calling=False)]
    assert heat_request(state, idle, settings, 30 * MIN, space=None) is None
    assert heat_request(state, calling, settings, 5 * MIN, space=None) is None
    assert heat_wait_reason(state, calling, settings, 5 * MIN, space=None) == "min_off"
    assert heat_request(state, calling, settings, 10 * MIN, space=None) == "on"
    assert state.warm_since_ms is None
    state.heat_off_by_hub = False  # switched off by the user
    assert heat_request(state, calling, settings, 90 * MIN, space=None) is None
    # cooling: never touched, warm period not tracked
    running = _running()
    warm = [_state(temperature=23.0, calling=False)]
    assert heat_request(running, warm, settings, 0, space="cool", outdoor=25.0) is None
    assert running.warm_since_ms is None


def test_heat_off_settings_validation_and_off_reason_roundtrip() -> None:
    settings = HubSettings()
    assert (
        settings.heat_off_when_satisfied,
        settings.heat_off_margin_c,
        settings.heat_off_delay_min,
        settings.heat_off_outdoor_c,
    ) == (False, 0.5, 30, 16.0)
    merged = settings.merged(
        {
            "heat_off_when_satisfied": True,
            "heat_off_margin_c": 1.0,
            "heat_off_delay_min": 60,
            "heat_off_outdoor_c": 18,
        }
    )
    assert merged.heat_off_when_satisfied and merged.heat_off_outdoor_c == 18.0
    for bad in (
        {"heat_off_when_satisfied": "yes"},
        {"heat_off_margin_c": 0.1},
        {"heat_off_margin_c": 2.5},
        {"heat_off_delay_min": 4},
        {"heat_off_delay_min": 241},
        {"heat_off_delay_min": 30.5},
        {"heat_off_outdoor_c": 9},
        {"heat_off_outdoor_c": 26},
    ):
        with pytest.raises(HubValidationError):
            settings.merged(bad)
    restored = HubSettings.from_dict({"heat_off_margin_c": 9, "heat_off_delay_min": 45})
    assert restored.heat_off_margin_c == 0.5 and restored.heat_off_delay_min == 45
    flow = FlowState(heat_off_by_hub=True, off_reason="rooms_warm", warm_since_ms=5)
    data = flow.to_dict()
    assert data["off_reason"] == "rooms_warm" and "warm_since_ms" not in data
    assert FlowState.from_dict(data).off_reason == "rooms_warm"
    assert FlowState.from_dict({**data, "off_reason": "bogus"}).off_reason is None


def test_observe_heat_clears_hub_flag_when_running() -> None:
    state = FlowState(heat_running=False, heat_off_by_hub=True)
    state.observe_heat(True, "heat", 5)
    assert state.heat_running and not state.heat_off_by_hub and state.heat_changed_ms == 5


def test_plan_trv_does_not_repeat_the_same_command_within_the_interval() -> None:
    """A TRV slow to report (or ignoring a mode) is not sent the same command every evaluation."""
    off = TrvCommand(hvac_mode="off")
    again = plan_trv(
        _trv(),
        None,
        room_temperature=None,
        compensate=False,
        last_write_ms=0,
        now_ms=10_000,
        last_command=off,
    )
    assert again.command is None and again.retry_at_ms == 60_000
    later = plan_trv(
        _trv(),
        None,
        room_temperature=None,
        compensate=False,
        last_write_ms=0,
        now_ms=60_000,
        last_command=off,
    )
    assert later.command == off
    # a different command (window closed again: back on) is still never delayed
    back_on = plan_trv(
        _trv(hvac_mode="off"),
        21.0,
        room_temperature=None,
        compensate=False,
        last_write_ms=0,
        now_ms=10_000,
        last_command=off,
    )
    assert back_on.command == TrvCommand(hvac_mode="heat", temperature=21.0)


def test_trv_backoff_doubles_up_to_30_minutes() -> None:
    """Failed writes wait 1, 2, 4, 8, 16, 30, 30 min; success / a report resets."""
    assert [backoff_delay_ms(n) / 60_000 for n in range(8)] == [0, 1, 2, 4, 8, 16, 30, 30]
    assert backoff_delay_ms(200) == 30 * 60_000
    backoff = TrvBackoff()
    assert backoff.blocked_until("climate.a", 0) is None and not backoff.failing("climate.a")
    assert backoff.failed("climate.a", 1000) == 1
    assert backoff.blocked_until("climate.a", 1000) == 61_000
    assert backoff.blocked_until("climate.a", 61_000) is None  # may retry
    assert backoff.failed("climate.a", 61_000) == 2
    assert backoff.blocked_until("climate.a", 62_000) == 181_000
    assert backoff.failing("climate.a") and not backoff.failing("climate.b")
    assert backoff.reset("climate.a")
    assert not backoff.reset("climate.a")
    assert backoff.blocked_until("climate.a", 62_000) is None


def test_trv_backoff_round_trip() -> None:
    """0.11.0: failures, back-off end and outage start survive to_dict / from_dict."""
    backoff = TrvBackoff()
    backoff.failed("climate.a", 1000)
    backoff.failed("climate.a", 70_000)
    assert backoff.failing_since("climate.a") == 1000
    restored = TrvBackoff.from_dict(backoff.to_dict())
    assert restored == backoff
    assert restored.failed("climate.a", 200_000) == 3
    assert restored.failing_since("climate.a") == 1000
    restored.reset("climate.a")
    assert restored.failing_since("climate.a") is None
    assert restored.failed("climate.a", 300_000) == 1
    assert restored.failing_since("climate.a") == 300_000
    assert TrvBackoff.from_dict({"x": {"failures": 0}, "y": "bad", 3: {}}) == TrvBackoff()
    assert TrvBackoff.from_dict(None) == TrvBackoff()


def test_trv_reported_change() -> None:
    """A new HVAC mode / setpoint (or availability) counts, a temperature report does not."""
    old = {"temperature": 20, "current_temperature": 19}
    assert not trv_reported_change("heat", old, "heat", {**old, "current_temperature": 19.5})
    assert trv_reported_change("heat", old, "heat", {**old, "temperature": 21})
    assert trv_reported_change("heat", old, "off", old)
    assert trv_reported_change("unavailable", {}, "heat", old)
