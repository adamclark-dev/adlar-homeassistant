"""Unit tests of the Fjord hot water schedule planner (core/hub/dhw.py, 0.13.0)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.hub.dhw import (
    KEY_HEAT_PUMP,
    KEY_HEATER,
    KEY_HEATER_SETPOINT,
    KEY_SETPOINT,
    RETRY_MS,
    DhwDevice,
    DhwPlan,
    DhwRuntime,
    DhwSettings,
    next_cheap_start,
    plan_dhw,
)
from custom_components.adlar_heatpump.core.hub.model import HubSettings, HubValidationError
from custom_components.adlar_heatpump.core.hub.price import (
    CHEAP,
    EXPENSIVE,
    LevelSlot,
    PriceTimeline,
)

LONDON = ZoneInfo("Europe/London")  # = UTC in December
MIN = 60_000
CHEAP_ON = DhwSettings(mode="cheap")


def _ms(day: int, hour: int, minute: int = 0) -> float:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC).timestamp() * 1000


def _go_timeline(dispatch: list[tuple[float, float]] | None = None) -> PriceTimeline:
    """Intelligent Go: cheap 23:30-05:30 every night of 1-10 December 2026."""
    slots: list[LevelSlot] = []
    start = datetime(2026, 12, 1, 5, 30, tzinfo=UTC)
    for _ in range(10):
        evening = start.replace(hour=23, minute=30)
        morning = start + timedelta(days=1)
        slots.append(LevelSlot(start.timestamp() * 1000, evening.timestamp() * 1000, EXPENSIVE))
        slots.append(LevelSlot(evening.timestamp() * 1000, morning.timestamp() * 1000, CHEAP))
        start = morning
    return PriceTimeline(slots, dispatch or [])


TIMELINE = _go_timeline()


def _device(**kwargs: object) -> DhwDevice:
    values: dict[str, object] = {
        "available": True,
        "water_temp": 45.0,
        "heat_pump_enabled": True,
        "heater_enabled": False,
        "setpoint": 52.0,
        "heater_setpoint": 60.0,
    }
    values.update(kwargs)
    return DhwDevice(**values)  # type: ignore[arg-type]


def _apply(device: DhwDevice, writes: dict[str, object]) -> DhwDevice:
    """The unit after the writes (as the coordinator applies them)."""
    fields = {
        KEY_HEAT_PUMP: "heat_pump_enabled",
        KEY_HEATER: "heater_enabled",
        KEY_SETPOINT: "setpoint",
        KEY_HEATER_SETPOINT: "heater_setpoint",
    }
    return replace(device, **{fields[key]: value for key, value in writes.items()})


def _plan(
    rt: DhwRuntime,
    device: DhwDevice,
    now: float,
    settings: DhwSettings = CHEAP_ON,
    *,
    timeline: PriceTimeline = TIMELINE,
    cheap_now: bool | None = None,
) -> DhwPlan:
    return plan_dhw(
        settings,
        rt,
        device,
        cheap_now=timeline.level_at(now) == CHEAP if cheap_now is None else cheap_now,
        timeline=timeline,
        now_ms=now,
        tz=LONDON,
    )


def test_off_writes_nothing_and_clears() -> None:
    rt = DhwRuntime(phase="cheap", applied=True)
    plan = _plan(rt, _device(), _ms(2, 23, 45), DhwSettings())
    assert plan.state == "off" and plan.writes == {} and plan.target is None
    assert rt.phase is None


def test_transitions_through_a_night() -> None:
    """Wednesday: waiting -> cheap at 23:30 -> off at 05:30; writes only at transitions."""
    rt = DhwRuntime()
    device = _device()
    plan = _plan(rt, device, _ms(2, 22, 0))
    assert plan.state == "waiting" and plan.target == 50.0
    assert plan.next_start_ms == _ms(2, 23, 30)
    assert plan.writes == {KEY_HEAT_PUMP: False}  # heater already off
    assert plan.due_ms == _ms(2, 23, 30)
    device = _apply(device, plan.writes)
    assert _plan(rt, device, _ms(2, 23, 0)).writes == {}

    plan = _plan(rt, device, _ms(2, 23, 30))
    assert plan.state == "cheap_heating" and plan.target == 50.0
    assert plan.next_start_ms is None
    assert plan.writes == {KEY_HEAT_PUMP: True, KEY_SETPOINT: 50}
    assert rt.period_start_ms == _ms(2, 23, 30) and rt.period_end_ms == _ms(3, 5, 30)
    assert plan.log == ("cheap period starts: heating",)
    device = _apply(device, plan.writes)
    plan = _plan(rt, device, _ms(3, 1, 0))
    assert plan.writes == {} and rt.confirmed

    plan = _plan(rt, device, _ms(3, 5, 30))
    assert plan.state == "waiting" and plan.next_start_ms == _ms(3, 23, 30)
    assert plan.writes == {KEY_HEAT_PUMP: False}
    assert "cheap period ended" in plan.log[0]


def test_allow_heater() -> None:
    rt = DhwRuntime()
    settings = replace(CHEAP_ON, allow_heater=True, target_c=55.0)
    plan = _plan(rt, _device(heat_pump_enabled=False), _ms(2, 23, 45), settings)
    assert plan.writes == {
        KEY_HEAT_PUMP: True,
        KEY_SETPOINT: 55,
        KEY_HEATER: True,
        KEY_HEATER_SETPOINT: 55,
    }


def test_user_override_respected_until_next_transition() -> None:
    rt = DhwRuntime()
    device = _device(heat_pump_enabled=False)
    plan = _plan(rt, device, _ms(2, 23, 45))
    device = _apply(device, plan.writes)
    _plan(rt, device, _ms(2, 23, 46))
    assert rt.confirmed
    # the user (or an automation) switches the heat pump off mid-period
    device = replace(device, heat_pump_enabled=False)
    plan = _plan(rt, device, _ms(3, 0, 30))
    assert plan.writes == {} and rt.user_override
    assert len(plan.log) == 1 and "respected" in plan.log[0]
    plan = _plan(rt, device, _ms(3, 1, 0))
    assert plan.writes == {} and plan.log == ()
    # next transitions are written again
    plan = _plan(rt, device, _ms(3, 5, 30))
    assert not rt.user_override and plan.writes == {}  # already off
    plan = _plan(rt, device, _ms(3, 23, 30))
    assert plan.writes[KEY_HEAT_PUMP] is True


def test_written_values_not_reported_yet_are_not_an_override() -> None:
    rt = DhwRuntime()
    device = _device(heat_pump_enabled=False)
    _plan(rt, device, _ms(2, 23, 45))
    plan = _plan(rt, device, _ms(2, 23, 46))  # the unit has not confirmed yet
    assert plan.writes == {} and not rt.user_override and not rt.confirmed


def test_legionella_night() -> None:
    """Sunday 6 December: legionella temperature with the electric heater, once."""
    rt = DhwRuntime()
    device = _device()
    plan = _plan(rt, device, _ms(6, 20, 0))
    assert plan.state == "waiting" and plan.target == 60.0  # the next period is the legionella one
    plan = _plan(rt, device, _ms(6, 23, 30))
    assert plan.state == "legionella" and plan.target == 60.0
    assert plan.writes == {KEY_SETPOINT: 60, KEY_HEATER: True}  # heater setpoint already 60
    device = _apply(device, plan.writes)
    plan = _plan(rt, replace(device, water_temp=59.2), _ms(7, 2, 0))
    assert rt.legionella_done_ms == _ms(7, 2, 0)
    assert "legionella heat-up reached" in plan.log[0]
    # the end of the period switches the heater off again
    plan = _plan(rt, device, _ms(7, 5, 30))
    assert plan.writes == {KEY_HEAT_PUMP: False, KEY_HEATER: False}
    # Monday night is a normal night
    plan = _plan(rt, _apply(device, plan.writes), _ms(7, 23, 30))
    assert plan.state == "cheap_heating"
    assert plan.writes == {KEY_HEAT_PUMP: True, KEY_SETPOINT: 50}  # heater already off


def test_legionella_above_heat_pump_range_and_only_once_a_week() -> None:
    settings = replace(CHEAP_ON, legionella_c=65.0)
    # a dispatch on Sunday afternoon is the first cheap period of the day
    timeline = _go_timeline([(_ms(6, 14, 0), _ms(6, 15, 0))])
    rt = DhwRuntime()
    device = _device()
    plan = _plan(rt, device, _ms(6, 14, 0), settings, timeline=timeline)
    assert plan.state == "legionella" and plan.target == 65.0
    assert plan.writes == {
        KEY_SETPOINT: 63,  # the compressor's highest setpoint
        KEY_HEATER: True,
        KEY_HEATER_SETPOINT: 65,
    }
    device = replace(_apply(device, plan.writes), water_temp=64.0)
    _plan(rt, device, _ms(6, 14, 30), settings, timeline=timeline)
    assert rt.legionella_done_ms is not None
    _plan(rt, device, _ms(6, 15, 0), settings, timeline=timeline)
    plan = _plan(rt, device, _ms(6, 23, 30), settings, timeline=timeline)
    assert plan.state == "cheap_heating"  # done this week


def test_legionella_not_reached_is_retried_that_day_and_logged() -> None:
    timeline = _go_timeline([(_ms(6, 14, 0), _ms(6, 15, 0))])
    rt = DhwRuntime()
    _plan(rt, _device(), _ms(6, 14, 0), timeline=timeline)
    plan = _plan(rt, _device(), _ms(6, 15, 0), timeline=timeline)
    assert "not reached" in plan.log[0]
    plan = _plan(rt, _device(), _ms(6, 23, 30), timeline=timeline)
    assert plan.state == "legionella"


def test_legionella_off() -> None:
    rt = DhwRuntime()
    plan = _plan(rt, _device(), _ms(6, 23, 30), replace(CHEAP_ON, legionella=False))
    assert plan.state == "cheap_heating"


def test_topup_hysteresis() -> None:
    settings = replace(CHEAP_ON, topup_below_c=40.0)
    rt = DhwRuntime()
    device = _device(heat_pump_enabled=False, water_temp=41.0)
    plan = _plan(rt, device, _ms(2, 12, 0), settings)
    assert plan.state == "waiting" and plan.writes == {}
    plan = _plan(rt, replace(device, water_temp=39.0), _ms(2, 13, 0), settings)
    assert plan.state == "topup" and plan.target == 45.0
    assert plan.writes == {KEY_HEAT_PUMP: True, KEY_SETPOINT: 45}
    device = _apply(device, plan.writes)
    plan = _plan(rt, replace(device, water_temp=43.0), _ms(2, 13, 30), settings)
    assert plan.state == "topup" and plan.writes == {}
    plan = _plan(rt, replace(device, water_temp=45.0), _ms(2, 14, 0), settings)
    assert plan.state == "waiting" and plan.writes == {KEY_HEAT_PUMP: False}
    assert plan.log == ("top-up done: heat pump off",)
    # cheap period during a top-up: heats to the normal target
    rt = DhwRuntime()
    _plan(rt, replace(device, water_temp=30.0), _ms(2, 23, 0), settings)
    assert rt.phase == "topup"
    plan = _plan(rt, replace(device, water_temp=33.0), _ms(2, 23, 30), settings)
    assert plan.state == "cheap_heating" and plan.writes == {KEY_SETPOINT: 50}


def test_dispatch_makes_it_cheap() -> None:
    """A dispatch window (overlay) or an active dispatch (cheap_now) starts a cheap period."""
    timeline = _go_timeline([(_ms(2, 13, 0), _ms(2, 14, 0))])
    rt = DhwRuntime()
    device = _device(heat_pump_enabled=False)
    plan = _plan(rt, device, _ms(2, 12, 0), timeline=timeline)
    assert plan.next_start_ms == _ms(2, 13, 0)
    plan = _plan(rt, device, _ms(2, 13, 0), timeline=timeline)
    assert plan.state == "cheap_heating" and plan.writes[KEY_HEAT_PUMP] is True
    assert rt.period_end_ms == _ms(2, 14, 0)
    # the dispatching entity on while the timeline knows no window
    rt = DhwRuntime()
    plan = _plan(rt, device, _ms(2, 16, 0), cheap_now=True)
    assert plan.state == "cheap_heating" and rt.period_start_ms == _ms(2, 16, 0)


def test_failed_write_retried_after_a_minute() -> None:
    rt = DhwRuntime()
    device = _device(heat_pump_enabled=False)
    plan = _plan(rt, device, _ms(2, 23, 30))
    assert plan.writes
    rt.write_failed(_ms(2, 23, 30))
    plan = _plan(rt, device, _ms(2, 23, 30) + 30_000)
    assert plan.writes == {} and plan.due_ms == _ms(2, 23, 30) + RETRY_MS
    plan = _plan(rt, device, _ms(2, 23, 31))
    assert plan.writes == {KEY_HEAT_PUMP: True, KEY_SETPOINT: 50}


def test_unavailable_unit_written_when_back() -> None:
    rt = DhwRuntime()
    plan = _plan(rt, _device(available=False), _ms(2, 23, 30))
    assert plan.state == "cheap_heating" and plan.writes == {} and not rt.applied
    plan = _plan(rt, _device(heat_pump_enabled=False), _ms(2, 23, 40))
    assert plan.writes == {KEY_HEAT_PUMP: True, KEY_SETPOINT: 50}


def test_running_disinfection_is_not_cut_short() -> None:
    rt = DhwRuntime()
    device = _device(heater_enabled=True)
    _plan(rt, device, _ms(2, 23, 30))
    plan = _plan(rt, replace(device, disinfection_active=True), _ms(3, 5, 30))
    assert plan.state == "waiting" and plan.writes == {} and not rt.applied
    plan = _plan(rt, device, _ms(3, 5, 45))
    assert plan.writes == {KEY_HEAT_PUMP: False, KEY_HEATER: False}


def test_no_heater_switch() -> None:
    rt = DhwRuntime()
    device = _device(has_heater=False, heater_enabled=None, heat_pump_enabled=False)
    plan = _plan(rt, device, _ms(6, 23, 30))
    assert plan.writes == {KEY_HEAT_PUMP: True, KEY_SETPOINT: 60}


def test_next_cheap_start() -> None:
    assert next_cheap_start(TIMELINE, _ms(2, 12, 0)) == _ms(2, 23, 30)
    assert next_cheap_start(TIMELINE, _ms(3, 1, 0)) == _ms(3, 23, 30)  # after the running run
    assert next_cheap_start(PriceTimeline(), _ms(2, 12, 0)) is None


def test_runtime_round_trip() -> None:
    rt = DhwRuntime(
        phase="cheap",
        period_start_ms=1.0,
        period_end_ms=2.0,
        legionella=True,
        applied=True,
        confirmed=True,
        user_override=True,
        legionella_done_ms=3.0,
    )
    assert DhwRuntime.from_dict(rt.to_dict()) == rt
    assert DhwRuntime.from_dict({"phase": "boiling", "applied": True}) == DhwRuntime()
    assert DhwRuntime.from_dict(None) == DhwRuntime()
    rt.reset()
    assert rt == DhwRuntime(legionella_done_ms=3.0)


def test_dhw_settings() -> None:
    settings = HubSettings()
    assert settings.dhw_schedule == "off"
    dhw = DhwSettings.from_settings(settings)
    assert dhw == DhwSettings()
    merged = settings.merged(
        {
            "dhw_schedule": "cheap",
            "dhw_target_c": 55,
            "dhw_allow_heater": True,
            "dhw_topup_below_c": 30,
            "dhw_legionella": False,
            "dhw_legionella_day": "sat",
            "dhw_legionella_c": 65,
        }
    )
    assert DhwSettings.from_settings(merged) == DhwSettings(
        mode="cheap",
        target_c=55.0,
        allow_heater=True,
        topup_below_c=30.0,
        legionella=False,
        legionella_day="sat",
        legionella_c=65.0,
    )
    assert settings.merged({"dhw_topup_below_c": 0}).dhw_topup_below_c == 0.0
    for bad in (
        {"dhw_schedule": "always"},
        {"dhw_target_c": 61},
        {"dhw_target_c": 39},
        {"dhw_topup_below_c": 20},
        {"dhw_topup_below_c": 46},
        {"dhw_topup_below_c": True},
        {"dhw_legionella_day": "sunday"},
        {"dhw_legionella_c": 54},
        {"dhw_allow_heater": "yes"},
    ):
        with pytest.raises(HubValidationError):
            settings.merged(bad)
