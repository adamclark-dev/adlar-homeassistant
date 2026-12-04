"""Unit tests of the heating hub schedules, presence, overrides and precedence (0.7.0)."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.hub.model import (
    Holiday,
    HubConfig,
    HubSettings,
    HubValidationError,
    Room,
    migrate_stored,
)
from custom_components.adlar_heatpump.core.hub.override import (
    FALLBACK_MS,
    HOUR_MS,
    Override,
    make_override,
    override_until,
)
from custom_components.adlar_heatpump.core.hub.presence import (
    PresenceState,
    anyone_home,
    entity_home,
)
from custom_components.adlar_heatpump.core.hub.room import evaluate_room
from custom_components.adlar_heatpump.core.hub.schedule import (
    Schedule,
    next_change,
    scheduled_mode,
)

LONDON = ZoneInfo("Europe/London")
MIN = 60_000


def _utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def _local(*args: int) -> datetime:
    return datetime(*args, tzinfo=LONDON)


def _every_day(*periods: tuple[str, str]) -> Schedule:
    day = [{"start": start, "end": end} for start, end in periods]
    return Schedule.parse(dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), day))


# ---------------------------------------------------------------- validation


def test_schedule_parse_sorts_and_round_trips() -> None:
    schedule = Schedule.parse(
        {"mon": [{"start": "17:00", "end": "24:00"}, {"start": "06:30", "end": "08:00"}]}
    )
    assert schedule.to_dict()["mon"] == [
        {"start": "06:30", "end": "08:00"},
        {"start": "17:00", "end": "24:00"},
    ]
    assert schedule.to_dict()["tue"] == []
    assert Schedule.parse(schedule.to_dict()) == schedule
    assert Schedule.parse(None).empty


@pytest.mark.parametrize(
    "data",
    [
        {"mon": [{"start": "08:00", "end": "08:00"}]},  # end not after start
        {"mon": [{"start": "09:00", "end": "08:00"}]},
        {"mon": [{"start": "24:00", "end": "24:00"}]},  # 24:00 only as an end
        {"mon": [{"start": "7:00", "end": "08:00"}]},  # HH:MM
        {"mon": [{"start": "07:60", "end": "08:00"}]},
        {"mon": [{"start": "07:00", "end": "24:30"}]},
        {"mon": [{"start": "07:00", "end": "09:00"}, {"start": "08:00", "end": "10:00"}]},
        {"mon": [{"start": f"{h:02d}:00", "end": f"{h:02d}:30"} for h in range(7)]},  # > 6
        {"funday": []},
        {"mon": "07:00-09:00"},
        [],
    ],
)
def test_schedule_validation(data: object) -> None:
    with pytest.raises(HubValidationError, match="schedule"):
        Schedule.parse(data)


def test_touching_periods_are_allowed() -> None:
    schedule = Schedule.parse(
        {"mon": [{"start": "07:00", "end": "09:00"}, {"start": "09:00", "end": "10:00"}]}
    )
    # 2026-11-30 is a Monday: no change at 09:00, one at 10:00
    assert next_change(schedule, _utc(2026, 11, 30, 8, 0), LONDON) == (
        _utc(2026, 11, 30, 10, 0),
        "eco",
    )


# ---------------------------------------------------------------- evaluation


def test_scheduled_mode_uses_local_time() -> None:
    schedule = _every_day(("07:00", "22:00"))
    # summer: 06:30 UTC = 07:30 BST -> comfort; winter: 06:30 UTC = 06:30 GMT -> eco
    assert scheduled_mode(schedule, _utc(2026, 7, 1, 6, 30), LONDON) == "comfort"
    assert scheduled_mode(schedule, _utc(2026, 12, 1, 6, 30), LONDON) == "eco"
    assert scheduled_mode(schedule, _utc(2026, 12, 1, 21, 59), LONDON) == "comfort"
    assert scheduled_mode(schedule, _utc(2026, 12, 1, 22, 0), LONDON) == "eco"
    assert scheduled_mode(Schedule(), _utc(2026, 12, 1, 12, 0), LONDON) == "eco"


def test_next_change_across_days_and_week_wrap() -> None:
    schedule = Schedule.parse({"mon": [{"start": "07:00", "end": "09:00"}]})
    # Monday 2026-11-30 08:00 (GMT) -> eco at 09:00
    assert next_change(schedule, _utc(2026, 11, 30, 8, 0), LONDON) == (
        _utc(2026, 11, 30, 9, 0),
        "eco",
    )
    # after the period: the next Monday 07:00 (week wrap)
    assert next_change(schedule, _utc(2026, 11, 30, 9, 30), LONDON) == (
        _utc(2026, 12, 7, 7, 0),
        "comfort",
    )
    # exactly at a boundary: the following change
    assert next_change(schedule, _utc(2026, 11, 30, 7, 0), LONDON) == (
        _utc(2026, 11, 30, 9, 0),
        "eco",
    )
    assert next_change(Schedule(), _utc(2026, 11, 30, 7, 0), LONDON) is None
    always = _every_day(("00:00", "24:00"))
    assert next_change(always, _utc(2026, 11, 30, 7, 0), LONDON) is None


def test_next_change_midnight_spanning_comfort() -> None:
    schedule = Schedule.parse(
        {
            "mon": [{"start": "20:00", "end": "24:00"}],
            "tue": [{"start": "00:00", "end": "06:00"}],
        }
    )
    # Monday 21:00: comfort continues past midnight, ends Tuesday 06:00
    assert next_change(schedule, _utc(2026, 11, 30, 21, 0), LONDON) == (
        _utc(2026, 12, 1, 6, 0),
        "eco",
    )


def test_dst_spring_forward() -> None:
    # 2026-03-29 (last Sunday of March): 01:00 GMT -> 02:00 BST
    schedule = _every_day(("07:00", "22:00"))
    assert next_change(schedule, _local(2026, 3, 28, 23, 0), LONDON) == (
        _local(2026, 3, 29, 7, 0).astimezone(UTC),
        "comfort",
    )
    assert _local(2026, 3, 29, 7, 0).astimezone(UTC) == _utc(2026, 3, 29, 6, 0)
    # a period starting inside the gap takes effect at the transition (01:00 UTC)
    gap = _every_day(("01:30", "03:00"))
    assert next_change(gap, _utc(2026, 3, 29, 0, 0), LONDON) == (
        _utc(2026, 3, 29, 1, 0),
        "comfort",
    )
    assert scheduled_mode(gap, _utc(2026, 3, 29, 1, 0), LONDON) == "comfort"
    assert next_change(gap, _utc(2026, 3, 29, 1, 0), LONDON) == (_utc(2026, 3, 29, 2, 0), "eco")


def test_dst_fall_back() -> None:
    # 2026-10-25 (last Sunday of October): 02:00 BST -> 01:00 GMT
    schedule = _every_day(("07:00", "22:00"))
    assert next_change(schedule, _utc(2026, 10, 24, 23, 0), LONDON) == (
        _utc(2026, 10, 25, 7, 0),
        "comfort",
    )
    assert next_change(schedule, _utc(2026, 10, 24, 12, 0), LONDON) == (
        _utc(2026, 10, 24, 21, 0),
        "eco",
    )
    # a period ending in the repeated hour: wall clock 01:00 comes twice, so the room returns
    # to comfort for the repeated hour (evaluation follows the local wall clock)
    early = _every_day(("00:00", "01:30"))
    first = next_change(early, _utc(2026, 10, 24, 23, 30), LONDON)
    assert first == (_utc(2026, 10, 25, 0, 30), "eco")  # 01:30 BST
    second = next_change(early, first[0], LONDON)
    assert second == (_utc(2026, 10, 25, 1, 0), "comfort")  # the clock goes back to 01:00
    assert next_change(early, second[0], LONDON) == (_utc(2026, 10, 25, 1, 30), "eco")


# ---------------------------------------------------------------- presence


def test_entity_home_and_fail_safe() -> None:
    assert entity_home("person.anna", "home")
    assert not entity_home("person.anna", "not_home")
    assert not entity_home("person.anna", "work")
    assert entity_home("device_tracker.phone", "home")
    assert entity_home("binary_sensor.occupancy", "on")
    assert not entity_home("binary_sensor.occupancy", "off")
    for state in ("unknown", "unavailable", None):
        assert entity_home("person.anna", state)
    assert anyone_home([])
    assert anyone_home([("person.a", "not_home"), ("person.b", "home")])
    assert not anyone_home([("person.a", "not_home"), ("binary_sensor.o", "off")])


def test_presence_away_delay() -> None:
    presence = PresenceState()
    assert presence.evaluate(False, 0, 15) == 15 * MIN
    assert presence.home and presence.away_since_ms is None
    assert presence.evaluate(False, 10 * MIN, 15) == 15 * MIN
    assert presence.home
    assert presence.evaluate(False, 15 * MIN, 15) is None
    assert not presence.home and presence.away_since_ms == 0
    assert presence.evaluate(True, 20 * MIN, 15) is None
    assert presence.home and presence.away_since_ms is None
    # leaving again restarts the delay
    assert presence.evaluate(False, 30 * MIN, 15) == 45 * MIN
    assert presence.evaluate(False, 30 * MIN, 0) is None and not presence.home


# ---------------------------------------------------------------- overrides


def test_override_durations_and_expiry() -> None:
    now = 1_000 * HOUR_MS
    assert override_until("2h", now, None) == now + 2 * HOUR_MS
    assert override_until("4h", now, None) == now + 4 * HOUR_MS
    assert override_until("permanent", now, now + HOUR_MS) is None
    assert override_until("next_change", now, now + 3 * HOUR_MS) == now + 3 * HOUR_MS
    assert override_until("next_change", now, None) == now + FALLBACK_MS
    with pytest.raises(HubValidationError, match="duration"):
        override_until("1h", now, None)
    override = make_override(22, None, now + HOUR_MS)
    assert not override.expired(now) and override.expired(now + HOUR_MS)
    assert not make_override(None, "eco", None).expired(now * 10)
    assert Override.from_dict(override.to_dict()) == override
    assert Override.from_dict({"target": None, "mode": None}) is None
    for target, mode in ((None, None), (40, None), (None, "boost"), (True, None)):
        with pytest.raises(HubValidationError):
            make_override(target, mode, None)


# ---------------------------------------------------------------- precedence


def _evaluate(room: Room, **kwargs: object) -> tuple[str, float | None]:
    args: dict[str, object] = {
        "temperature": 20.0,
        "window_open": False,
        "boost_active": False,
        "was_calling": False,
        "valve_pct": None,
        "boost_delta_c": 2.0,
        "away_temp": 16.0,
    }
    args.update(kwargs)
    state = evaluate_room(room, **args)  # type: ignore[arg-type]
    return state.effective_mode, state.target


def test_precedence_table() -> None:
    auto = Room.parse({"name": "A", "mode": "auto", "comfort_temp": 21, "eco_temp": 17}, "a")
    off = Room.parse({"name": "B", "mode": "off"}, "b")
    eco = Room.parse({"name": "C", "mode": "eco", "eco_temp": 17}, "c")
    no_presence = Room.parse({"name": "D", "mode": "comfort", "use_presence": False}, "d")
    override = make_override(23.5, None, None)
    everything = {
        "window_open": True,
        "boost_active": True,
        "holiday_temp": 12.0,
        "override": override,
        "house_away": True,
        "scheduled": "comfort",
    }
    assert _evaluate(auto, **everything) == ("window", None)
    assert _evaluate(off, **{**everything, "window_open": False}) == ("off", None)
    assert _evaluate(auto, **{**everything, "window_open": False}) == ("holiday", 12.0)
    rest = {**everything, "window_open": False, "holiday_temp": None}
    assert _evaluate(auto, **rest) == ("boost", 23.0)
    assert _evaluate(auto, **{**rest, "boost_active": False}) == ("override", 23.5)
    rest = {**rest, "boost_active": False, "override": None}
    assert _evaluate(auto, **rest) == ("away", 16.0)
    assert _evaluate(no_presence, **rest) == ("comfort", 21.0)
    rest = {**rest, "house_away": False}
    assert _evaluate(auto, **rest) == ("comfort", 21.0)
    assert _evaluate(auto, **{**rest, "scheduled": "eco"}) == ("eco", 17.0)
    assert _evaluate(eco, **rest) == ("eco", 17.0)
    # override by mode: eco temperature, off = no heating
    assert _evaluate(auto, override=make_override(None, "eco", None)) == ("override", 17.0)
    assert _evaluate(auto, override=make_override(None, "off", None)) == ("override", None)
    assert _evaluate(auto, override=make_override(22, "comfort", None)) == ("override", 22.0)


def test_presence_away_never_raises_target() -> None:
    """Away uses min(away_temp, the scheduled / manual comfort or eco target)."""
    auto = Room.parse({"name": "A", "mode": "auto", "comfort_temp": 21, "eco_temp": 15}, "a")
    eco = Room.parse({"name": "B", "mode": "eco", "eco_temp": 14}, "b")
    comfort = Room.parse({"name": "C", "mode": "comfort", "comfort_temp": 21}, "c")
    away = {"house_away": True, "away_temp": 16.0}
    # schedule says comfort: away lowers 21 -> 16
    assert _evaluate(auto, scheduled="comfort", **away) == ("away", 16.0)
    # schedule says eco (15) or no schedule (eco): away must not raise it to 16
    assert _evaluate(auto, scheduled="eco", **away) == ("away", 15.0)
    assert _evaluate(auto, scheduled=None, **away) == ("away", 15.0)
    # manual modes
    assert _evaluate(eco, **away) == ("away", 14.0)
    assert _evaluate(comfort, **away) == ("away", 16.0)
    # equal temperatures
    assert _evaluate(comfort, house_away=True, away_temp=21.0) == ("away", 21.0)


# ---------------------------------------------------------------- model / migration


def test_settings_and_holiday_validation() -> None:
    settings = HubSettings().merged(
        {
            "away_temp": 15,
            "away_delay_min": 30,
            "presence_entities": ["person.anna", "binary_sensor.hall_occupancy"],
            "holiday_temp": 10,
            "override_default": "4h",
        }
    )
    assert settings.presence_configured and settings.away_temp == 15.0
    assert HubSettings.from_dict(settings.to_dict()) == settings
    for bad in (
        {"presence_entities": ["sensor.x"]},
        {"override_default": "1h"},
        {"away_temp": 40},
        {"away_delay_min": -1},
    ):
        with pytest.raises(HubValidationError):
            HubSettings().merged(bad)

    now = _utc(2026, 12, 4, 12, 0)
    holiday = Holiday.parse(True, "2026-12-24T18:00", now=now, tz=LONDON)
    assert holiday.until == _utc(2026, 12, 24, 18, 0)
    assert holiday.to_dict() == {"enabled": True, "until": "2026-12-24T18:00:00+00:00"}
    assert holiday.active(now) and not holiday.active(_utc(2026, 12, 24, 18, 0))
    assert Holiday.parse(True, None, now=now, tz=LONDON) == Holiday(True, None)
    assert Holiday.parse(False, "2020-01-01T00:00", now=now, tz=LONDON) == Holiday()
    with pytest.raises(HubValidationError, match="until"):
        Holiday.parse(True, "2026-12-01T00:00:00+00:00", now=now, tz=LONDON)
    with pytest.raises(HubValidationError, match="until"):
        Holiday.parse(True, "soon", now=now, tz=LONDON)
    assert Holiday.from_dict(holiday.to_dict()) == holiday


def test_migrate_v1_keeps_manual_modes() -> None:
    v1 = {
        "config": {
            "enabled": True,
            "rooms": [{"id": "r1", "name": "Living", "mode": "eco", "trvs": ["climate.a"]}],
            "settings": {"min_run_min": 30},
        },
        "flow": {"adjustment_c": 1.0},
        "rooms": {"r1": {"boost_until_ms": 0, "last_on_mode": "eco"}},
    }
    migrated = migrate_stored(1, v1)
    config = HubConfig.from_dict(migrated["config"])
    room = config.rooms[0]
    assert room.mode == "eco" and room.schedule.empty and room.use_presence
    assert config.holiday == Holiday()
    assert config.settings.min_run_min == 30 and config.settings.presence_entities == []
    assert migrated["flow"] == {"adjustment_c": 1.0}
    assert migrate_stored(2, migrated) == migrated
