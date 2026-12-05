"""Unit tests of the heating hub learning, pre-heat and price logic (core/hub, 0.8.0)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.hub.learning import (
    DEFAULT_RATE,
    MAX_SAMPLES,
    RATE_MAX,
    RATE_MIN,
    RoomLearning,
    Sample,
    confidence,
    fit,
)
from custom_components.adlar_heatpump.core.hub.model import (
    HubConfig,
    HubSettings,
    HubValidationError,
    Room,
    migrate_stored,
)
from custom_components.adlar_heatpump.core.hub.override import Override
from custom_components.adlar_heatpump.core.hub.preheat import (
    AccuracyLog,
    PreheatState,
    needed_minutes,
    preheat_start_ms,
)
from custom_components.adlar_heatpump.core.hub.price import (
    CHEAP,
    EXPENSIVE,
    NORMAL,
    classify_hours,
    hour_start_ms,
    level_at,
    price_adjustment,
)
from custom_components.adlar_heatpump.core.hub.room import evaluate_room
from custom_components.adlar_heatpump.core.hub.schedule import Schedule, next_change

MIN = 60_000
HOUR = 3_600_000
T0 = 1_700_000_400_000.0  # some epoch ms
LONDON = ZoneInfo("Europe/London")


def _ms(value: datetime) -> float:
    return value.timestamp() * 1000


# ------------------------------------------------------------------ learning: episodes


def _run_episode(
    learning: RoomLearning,
    temps: list[float],
    *,
    step_min: float = 10,
    target: float = 21.0,
    outdoor: float | None = 5.0,
    start_ms: float = T0,
) -> list[Sample]:
    """Feed a calling episode: one observation per ``step_min`` (calling until the last)."""
    samples: list[Sample] = []
    was_calling = False
    for index, temp in enumerate(temps):
        calling = temp < target
        sample = learning.observe(
            start_ms + index * step_min * MIN,
            temperature=temp,
            target=target,
            calling=calling,
            was_calling=was_calling,
            outdoor=outdoor,
        )
        if sample is not None:
            samples.append(sample)
        was_calling = calling
    return samples


def test_valid_episode_until_target() -> None:
    """A heat-up from 19 to 21 °C in 60 min learns 2 °C/h with the start ΔT."""
    learning = RoomLearning()
    samples = _run_episode(learning, [19.0, 19.4, 19.8, 20.2, 20.5, 20.8, 21.0])
    assert len(samples) == 1
    assert samples[0].rate == pytest.approx(2.0)
    assert samples[0].delta_t == 14.0
    assert learning.samples == samples and learning.episode is None


def test_episode_too_short_or_too_small_is_invalid() -> None:
    """Shorter than 20 min or a rise below 0.3 °C is no sample."""
    learning = RoomLearning()
    assert _run_episode(learning, [20.5, 20.8, 21.0], step_min=5) == []  # 10 min
    assert _run_episode(learning, [20.75, 20.8, 20.85, 20.9, 21.0], step_min=10) == []  # 0.25 °C
    assert learning.samples == []


def test_episode_needs_a_call_start() -> None:
    """Already calling without a transition (e.g. after a restart) starts no episode."""
    learning = RoomLearning()
    learning.observe(T0, temperature=19.0, target=21.0, calling=True, was_calling=True, outdoor=5)
    assert learning.episode is None


def test_episode_target_change_discards() -> None:
    """A target change (window, boost, override, schedule) discards the episode."""
    learning = RoomLearning()
    learning.observe(T0, temperature=19.0, target=21.0, calling=True, was_calling=False, outdoor=5)
    assert learning.episode is not None
    sample = learning.observe(
        T0 + 30 * MIN, temperature=20.0, target=23.0, calling=True, was_calling=True, outdoor=5
    )
    assert sample is None and learning.episode is None
    learning.observe(T0, temperature=19.0, target=21.0, calling=True, was_calling=False, outdoor=5)
    learning.observe(
        T0 + 30 * MIN, temperature=20.0, target=None, calling=False, was_calling=True, outdoor=5
    )
    assert learning.episode is None and learning.samples == []


def test_episode_gap_is_invalid() -> None:
    """No observation for more than 15 min invalidates the episode."""
    learning = RoomLearning()
    learning.observe(T0, temperature=19.0, target=21.0, calling=True, was_calling=False, outdoor=5)
    learning.observe(
        T0 + 10 * MIN, temperature=19.3, target=21.0, calling=True, was_calling=True, outdoor=5
    )
    sample = learning.observe(
        T0 + 40 * MIN, temperature=21.0, target=21.0, calling=True, was_calling=True, outdoor=5
    )
    assert sample is None and learning.samples == []


def test_episode_stops_calling_and_six_hour_limit() -> None:
    """Stopping the call ends the episode; after 6 h it ends with what it reached."""
    learning = RoomLearning()
    learning.observe(T0, temperature=19.0, target=21.0, calling=True, was_calling=False, outdoor=5)
    for step in range(1, 6):
        learning.observe(
            T0 + step * 10 * MIN,
            temperature=19.0 + step * 0.05,
            target=21.0,
            calling=True,
            was_calling=True,
            outdoor=5,
        )
    sample = learning.observe(
        T0 + 60 * MIN, temperature=19.5, target=21.0, calling=False, was_calling=True, outdoor=5
    )
    assert sample is not None and sample.rate == pytest.approx(0.5)

    learning = RoomLearning()
    learning.observe(T0, temperature=17.0, target=21.0, calling=True, was_calling=False, outdoor=5)
    sample = None
    for step in range(1, 37):  # 10-minute steps, 0.05 °C each
        sample = learning.observe(
            T0 + step * 10 * MIN,
            temperature=17.0 + step * 0.05,
            target=21.0,
            calling=True,
            was_calling=True,
            outdoor=5,
        )
        if sample is not None:
            break
    assert sample is not None and step == 36  # 6 h
    assert sample.rate == pytest.approx(0.3)


def test_unknown_outdoor_gives_no_delta_t() -> None:
    """Without an outdoor temperature the sample has no ΔT."""
    learning = RoomLearning()
    samples = _run_episode(learning, [19.0, 19.5, 20.0, 20.5, 21.0], outdoor=None)
    assert samples[0].delta_t is None


# ------------------------------------------------------------------ learning: model


def _learning(points: list[tuple[float, float | None]]) -> RoomLearning:
    return RoomLearning([Sample(T0 + i, rate, dt) for i, (rate, dt) in enumerate(points)])


def test_default_rate_and_confidence() -> None:
    """Fewer than 3 samples: 1.0 °C/h, low; 3-9 medium; 10 or more high."""
    estimate = _learning([(3.0, 10.0), (3.0, 12.0)]).estimate(10.0)
    assert (estimate.rate_c_per_h, estimate.samples, estimate.confidence) == (
        DEFAULT_RATE,
        2,
        "low",
    )
    assert confidence(3) == "medium" and confidence(9) == "medium"
    assert confidence(10) == "high" and confidence(0) == "low"


def test_regression_rate_falls_with_delta_t() -> None:
    """rate = a - b·ΔT fitted by least squares."""
    learning = _learning([(3.0, 10.0), (2.0, 15.0), (1.0, 20.0)])
    a, b, mean_dt = fit(learning.samples)
    assert (a, b, mean_dt) == (pytest.approx(5.0), pytest.approx(0.2), pytest.approx(15.0))
    assert learning.estimate(12.5).rate_c_per_h == pytest.approx(2.5)
    assert learning.estimate(None).rate_c_per_h == pytest.approx(2.0)  # mean ΔT
    assert learning.estimate(12.5).confidence == "medium"


def test_regression_slope_never_negative() -> None:
    """A rate rising with ΔT is not physical: b = 0, the mean rate."""
    learning = _learning([(1.0, 10.0), (2.0, 15.0), (3.0, 20.0)])
    assert fit(learning.samples)[1] == 0
    assert learning.estimate(30.0).rate_c_per_h == pytest.approx(2.0)


def test_regression_without_spread_or_delta_t_uses_mean() -> None:
    """No ΔT spread or no ΔT at all: the mean rate."""
    assert _learning([(1.0, 10.0), (2.0, 10.0), (3.0, 10.0)]).estimate(0.0).rate_c_per_h == 2.0
    assert _learning([(1.0, None), (2.0, None), (3.0, None)]).estimate(5.0).rate_c_per_h == 2.0


def test_rate_clamped() -> None:
    """Predictions are clamped to 0.2-6 °C/h."""
    learning = _learning([(3.0, 10.0), (2.0, 15.0), (1.0, 20.0)])
    assert learning.estimate(40.0).rate_c_per_h == RATE_MIN
    assert learning.estimate(-40.0).rate_c_per_h == RATE_MAX


def test_samples_bounded_and_round_trip() -> None:
    """At most 30 samples are kept; to_dict / from_dict / reset."""
    learning = _learning([(1.0 + i / 100, 10.0) for i in range(MAX_SAMPLES)])
    assert _run_episode(learning, [19.0, 19.5, 20.0, 20.5, 21.0])
    assert len(learning.samples) == MAX_SAMPLES
    restored = RoomLearning.from_dict(learning.to_dict())
    assert restored.samples == learning.samples and restored.episode is None
    raw = {"samples": [{"rate": "x"}, None, {"at_ms": 1, "rate": 2}]}
    assert RoomLearning.from_dict(raw).samples == [Sample(1.0, 2.0, None)]
    assert RoomLearning.from_dict(None).samples == []
    learning.reset()
    assert learning.samples == []


# ------------------------------------------------------------------ pre-heat timing


def test_needed_minutes() -> None:
    """(comfort - temperature) / rate · 60 + 10 %, never negative."""
    assert needed_minutes(21.0, 19.0, 2.0) == pytest.approx(66.0)
    assert needed_minutes(21.0, 21.5, 2.0) == 0.0


def test_preheat_start_capped_by_max() -> None:
    """The start lies at most max_preheat_min before the change."""
    change = T0 + 10 * HOUR
    assert preheat_start_ms(change, 66, 180) == change - 66 * MIN
    assert preheat_start_ms(change, 400, 180) == change - 180 * MIN
    assert preheat_start_ms(change, 0, 180) == change


def test_preheat_latch() -> None:
    """Pre-heat stays on until the change once it started, even as the needed time shrinks."""
    state = PreheatState()
    change = T0 + 2 * HOUR
    assert not state.update(T0, change, change - HOUR)
    assert state.start_ms == change - HOUR
    assert state.update(T0 + HOUR, change, change - HOUR)
    assert state.update(T0 + 90 * MIN, change, change - 10 * MIN)  # latched
    assert state.start_ms == change - HOUR
    assert not state.update(change, change, change)  # change reached
    assert state.for_change_ms is None
    assert not state.update(T0, None, None)


def test_preheat_on_dst_day() -> None:
    """On the spring-forward day the start counts real minutes back from local 07:00."""
    schedule = Schedule.parse({"sun": [{"start": "07:00", "end": "09:00"}]})
    now = datetime(2026, 3, 29, 0, 30, tzinfo=UTC)  # 00:30 GMT, clocks go forward at 01:00
    change = next_change(schedule, now, LONDON)
    assert change is not None
    at, mode = change
    assert mode == "comfort" and at == datetime(2026, 3, 29, 6, 0, tzinfo=UTC)  # 07:00 BST
    start = preheat_start_ms(_ms(at), needed_minutes(21.0, 19.0, 1.0), 180)
    assert datetime.fromtimestamp(start / 1000, tz=UTC) == datetime(2026, 3, 29, 3, 48, tzinfo=UTC)


def test_preheat_price_earlier_start() -> None:
    """A start outside a cheap hour moves back to the latest cheap hour (within the window)."""
    change = 100 * HOUR  # an hour boundary
    normal = change - 40 * MIN  # 99:20, a normal hour
    levels = {98 * HOUR: CHEAP, 99 * HOUR: NORMAL, 97 * HOUR: CHEAP}
    assert preheat_start_ms(change, 40, 180, levels) == 98 * HOUR
    # the cheap hour starts before the window: start at the window's start
    assert preheat_start_ms(change, 40, 90, levels) == change - 90 * MIN
    # no cheap hour in the window, or the start already in a cheap hour: unchanged
    assert preheat_start_ms(change, 40, 50, levels) == normal
    assert preheat_start_ms(change, 40, 180, {99 * HOUR: CHEAP}) == normal
    assert preheat_start_ms(change, 40, 180, {}) == normal


def _evaluate(
    room: Room, *, scheduled: str | None, preheat: bool, house_away: bool = False
) -> tuple[str, float | None, bool]:
    state = evaluate_room(
        room,
        temperature=18.0,
        window_open=False,
        boost_active=False,
        was_calling=False,
        valve_pct=None,
        boost_delta_c=2.0,
        scheduled=scheduled,
        preheat=preheat,
        house_away=house_away,
        away_temp=16.0,
    )
    return state.effective_mode, state.target, state.calling


def test_evaluate_room_preheat() -> None:
    """Pre-heat replaces only the scheduled eco of an auto room (target comfort)."""
    room = Room(id="r", name="R", mode="auto", comfort_temp=21.0, eco_temp=17.0)
    assert _evaluate(room, scheduled="eco", preheat=True) == ("preheat", 21.0, True)
    assert _evaluate(room, scheduled="eco", preheat=False) == ("eco", 17.0, False)
    assert _evaluate(room, scheduled="comfort", preheat=True)[0] == "comfort"
    assert _evaluate(room, scheduled="eco", preheat=True, house_away=True)[0] == "away"
    manual = Room(id="m", name="M", mode="eco")
    assert _evaluate(manual, scheduled=None, preheat=True)[0] == "eco"


# ------------------------------------------------------------------ prices


def _day_prices(day: datetime, values: list[float]) -> dict[datetime, float]:
    return {day + timedelta(hours=index): value for index, value in enumerate(values)}


def test_classify_hours_quartiles() -> None:
    """Cheap at or below the day's 25th percentile, expensive at or above the 75th."""
    day = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)  # London = UTC in winter
    prices = _day_prices(day, [float(i) for i in range(1, 25)])  # 1..24
    levels = classify_hours(prices, LONDON)
    assert len(levels) == 24
    first = hour_start_ms(_ms(day))
    assert [levels[first + i * HOUR] for i in (0, 5, 6, 12, 17, 18, 23)] == [
        CHEAP,
        CHEAP,
        NORMAL,
        NORMAL,
        NORMAL,
        EXPENSIVE,
        EXPENSIVE,
    ]
    assert level_at(levels, first + 30 * MIN) == CHEAP
    assert level_at(levels, first + 30 * HOUR) is None
    assert level_at(None, first) is None


def test_classify_hours_flat_or_sparse_is_normal() -> None:
    """A flat tariff or fewer than 4 known hours of a day are normal."""
    day = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    flat = classify_hours(_day_prices(day, [0.25] * 24), LONDON)
    assert set(flat.values()) == {NORMAL}
    sparse = classify_hours(_day_prices(day, [0.1, 0.5, 0.9]), LONDON)
    assert set(sparse.values()) == {NORMAL}
    # negative spot prices still classify
    spot = classify_hours(_day_prices(day, [-0.05, -0.01, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6]), LONDON)
    assert spot[hour_start_ms(_ms(day))] == CHEAP


def _adjust(
    mode: str,
    target: float | None,
    level: str | None,
    *,
    preheat_c: float = 0.5,
    holiday_temp: float = 12.0,
) -> float:
    return price_adjustment(
        mode,
        target,
        level=level,
        comfort_temp=21.0,
        preheat_c=preheat_c,
        setback_c=1.0,
        holiday_temp=holiday_temp,
    )


def test_price_adjustment_caps_and_floors() -> None:
    """+preheat_c in cheap comfort (cap comfort + 2), -setback_c in expensive eco (floor)."""
    assert _adjust("comfort", 21.0, CHEAP) == 0.5
    assert _adjust("preheat", 21.0, CHEAP) == 0.5
    assert _adjust("comfort", 21.0, CHEAP, preheat_c=3.0) == 2.0
    assert _adjust("comfort", 21.0, CHEAP, preheat_c=1.5) == 1.5
    assert _adjust("eco", 17.0, EXPENSIVE) == -1.0
    assert _adjust("away", 12.5, EXPENSIVE) == -0.5
    # already below the floor: never raised
    assert _adjust("eco", 11.0, EXPENSIVE) == 0.0
    # the holiday temperature is the floor when it is higher than 12 °C
    assert _adjust("eco", 17.0, EXPENSIVE, holiday_temp=16.5) == -0.5
    # comfort first: comfort is never reduced, eco never raised, unknown level no change
    assert _adjust("comfort", 21.0, EXPENSIVE) == 0.0
    assert _adjust("eco", 17.0, CHEAP) == 0.0
    assert _adjust("comfort", 21.0, None) == 0.0
    assert _adjust("override", 21.0, CHEAP) == 0.0
    assert _adjust("off", None, CHEAP) == 0.0


def test_evaluate_room_price_adjust() -> None:
    """The adjustment changes the target and calling, not the effective mode."""
    room = Room(id="r", name="R", mode="comfort", comfort_temp=21.0, eco_temp=17.0)
    state = evaluate_room(
        room,
        temperature=21.1,
        window_open=False,
        boost_active=False,
        was_calling=True,
        valve_pct=None,
        boost_delta_c=2.0,
        price_level=CHEAP,
        price_preheat_c=0.5,
        price_setback_c=1.0,
        price_floor_temp=12.0,
    )
    assert (state.effective_mode, state.target, state.price_adjust_c) == ("comfort", 21.5, 0.5)
    assert state.calling


# ------------------------------------------------------------------ accuracy log


def test_accuracy_early() -> None:
    """Warm before the change: reached at the first warm moment, negative minutes late."""
    log = AccuracyLog()
    change = T0 + HOUR
    log.observe(T0, temperature=19.0, upcoming_change_ms=change, comfort=21.0, in_comfort=False)
    log.observe(
        T0 + 30 * MIN, temperature=20.9, upcoming_change_ms=change, comfort=21.0, in_comfort=False
    )
    log.observe(
        T0 + 40 * MIN, temperature=21.0, upcoming_change_ms=change, comfort=21.0, in_comfort=False
    )
    entry = log.observe(
        change, temperature=21.1, upcoming_change_ms=None, comfort=21.0, in_comfort=True
    )
    assert entry is not None
    assert (entry.change_ms, entry.reached_ms, entry.minutes_late) == (change, T0 + 30 * MIN, -30)


def test_accuracy_late_and_not_reached() -> None:
    """Not warm at the change: the time it got there (within 2 h), else not reached."""
    log = AccuracyLog()
    change = T0 + HOUR
    log.observe(T0, temperature=19.0, upcoming_change_ms=change, comfort=21.0, in_comfort=False)
    assert (
        log.observe(
            change, temperature=20.0, upcoming_change_ms=None, comfort=21.0, in_comfort=True
        )
        is None
    )
    entry = log.observe(
        change + 25 * MIN, temperature=20.8, upcoming_change_ms=None, comfort=21.0, in_comfort=True
    )
    assert entry is not None and entry.minutes_late == 25

    log.observe(T0, temperature=19.0, upcoming_change_ms=change, comfort=21.0, in_comfort=False)
    log.observe(change, temperature=19.5, upcoming_change_ms=None, comfort=21.0, in_comfort=True)
    entry = log.observe(
        change + 2 * HOUR, temperature=20.0, upcoming_change_ms=None, comfort=21.0, in_comfort=True
    )
    assert entry is not None and entry.reached_ms is None and entry.minutes_late is None
    assert len(log.entries) == 2


def test_accuracy_skips_changes_without_comfort_and_bounds() -> None:
    """A change that does not take effect (away, override) is not logged; max 20 entries."""
    log = AccuracyLog()
    change = T0 + HOUR
    log.observe(T0, temperature=19.0, upcoming_change_ms=change, comfort=21.0, in_comfort=False)
    assert (
        log.observe(
            change, temperature=21.0, upcoming_change_ms=None, comfort=21.0, in_comfort=False
        )
        is None
    )
    assert log.entries == [] and log.pending_ms is None
    # ineligible before the change: the watch is dropped
    log.observe(T0, temperature=19.0, upcoming_change_ms=change, comfort=21.0, in_comfort=False)
    log.observe(T0 + MIN, temperature=19.0, upcoming_change_ms=None, comfort=21.0, in_comfort=False)
    assert log.watch_ms is None
    for index in range(25):
        at = T0 + index * 24 * HOUR
        log.observe(
            at, temperature=21.0, upcoming_change_ms=at + HOUR, comfort=21.0, in_comfort=False
        )
        log.observe(
            at + HOUR, temperature=21.0, upcoming_change_ms=None, comfort=21.0, in_comfort=True
        )
    assert len(log.entries) == 20
    restored = AccuracyLog.from_list(log.to_list())
    assert restored.entries == log.entries


# ------------------------------------------------------------------ settings / migration


def test_settings_preheat_and_price() -> None:
    """New settings: defaults, validation, booleans."""
    settings = HubSettings()
    assert settings.preheat_enabled and settings.max_preheat_min == 180
    assert not settings.price_aware
    assert (settings.price_preheat_c, settings.price_setback_c) == (0.5, 1.0)
    merged = settings.merged({"price_aware": True, "max_preheat_min": 90, "price_preheat_c": 1})
    assert merged.price_aware and merged.max_preheat_min == 90 and merged.price_preheat_c == 1.0
    with pytest.raises(HubValidationError):
        settings.merged({"price_aware": "yes"})
    with pytest.raises(HubValidationError):
        settings.merged({"price_preheat_c": 2.5})
    with pytest.raises(HubValidationError):
        settings.merged({"max_preheat_min": 400})
    assert HubSettings.from_dict({"preheat_enabled": False}).to_dict()["preheat_enabled"] is False


def test_migrate_v2_to_v3() -> None:
    """Room runtimes get empty learning and accuracy; everything else is kept."""
    data = {
        "config": {"enabled": True, "rooms": [], "settings": {}},
        "rooms": {"r1": {"boost_until_ms": 5, "last_on_mode": "eco"}},
    }
    migrated = migrate_stored(2, data)
    assert migrated["rooms"]["r1"] == {
        "boost_until_ms": 5,
        "last_on_mode": "eco",
        "learning": {"samples": []},
        "accuracy": [],
    }
    assert migrated["config"] == data["config"]
    assert migrate_stored(1, {"config": {}})["rooms"] == {}


# A Store v2 payload as v0.7.0 saved it (generated with the v0.7.0 HubConfig / FlowState /
# manager._data_to_save): auto room with a schedule and an override, presence, active holiday.
V07_SETTINGS = {
    "flow_control": "valve_led",
    "valve_target_pct": 80,
    "flow_step_c": 1.0,
    "control_interval_min": 5,
    "min_run_min": 20,
    "min_off_min": 10,
    "window_open_delay_s": 60,
    "window_close_delay_s": 120,
    "boost_minutes": 60,
    "boost_delta_c": 2.0,
    "away_temp": 15.5,
    "away_delay_min": 30,
    "presence_entities": ["person.adam"],
    "holiday_temp": 13.0,
    "override_default": "2h",
}
V07_ROOM = {
    "id": "r1",
    "name": "Living",
    "area_id": None,
    "trvs": ["climate.living"],
    "temperature_sensor": "sensor.living_t",
    "valve_entities": {},
    "window_sensors": ["binary_sensor.w1"],
    "comfort_temp": 21.5,
    "eco_temp": 17.0,
    "mode": "auto",
    "weight": 1.0,
    "trv_compensation": True,
    "schedule": {
        "mon": [{"start": "07:00", "end": "09:00"}, {"start": "17:00", "end": "22:30"}],
        "tue": [],
        "wed": [],
        "thu": [],
        "fri": [],
        "sat": [{"start": "08:00", "end": "23:00"}],
        "sun": [],
    },
    "use_presence": True,
}
V07_PAYLOAD = {
    "config": {
        "enabled": True,
        "rooms": [V07_ROOM],
        "settings": V07_SETTINGS,
        "holiday": {"enabled": True, "until": "2026-12-24T10:00:00+00:00"},
    },
    "flow": {
        "adjustment_c": 0.0,
        "reason": "hold",
        "last_step_ms": 0,
        "heat_running": None,
        "heat_changed_ms": 0,
        "heat_off_by_hub": False,
        "space_before_off": None,
    },
    "rooms": {
        "r1": {
            "boost_until_ms": 0,
            "last_on_mode": "auto",
            "last_manual_mode": "comfort",
            "override": {"target": 22.0, "mode": None, "until_ms": 1_900_000_000_000},
        }
    },
}


def test_migrate_real_v07_payload() -> None:
    """A real v0.7.0 Store keeps its configuration and runtime and gains the 0.8.0 defaults."""
    migrated = migrate_stored(2, V07_PAYLOAD)
    assert "learning" not in V07_PAYLOAD["rooms"]["r1"]  # input not mutated
    config = HubConfig.from_dict(migrated["config"]).to_dict()
    assert config["rooms"] == [
        {
            **V07_ROOM,
            "follow_area": False,
            "auto_created": False,
            "area_name": None,
            "trv_external_sensor": "auto",
        }
    ]
    assert config["holiday"] == V07_PAYLOAD["config"]["holiday"]
    assert config["settings"] == {
        **V07_SETTINGS,
        "preheat_enabled": True,
        "max_preheat_min": 180,
        "price_aware": False,
        "price_preheat_c": 0.5,
        "price_setback_c": 1.0,
        "price_comfort_dip_c": 0.0,
        "dispatch_entity": "",
        "auto_rooms": True,
        "cycle_guard": True,
        "cycle_guard_max_off_min": 60,
        "heat_off_when_satisfied": False,
        "heat_off_margin_c": 0.5,
        "heat_off_delay_min": 30,
        "heat_off_outdoor_c": 16.0,
        "trv_strategy": "regulate",
        "trv_limiter_offset_c": 1.5,
        "dispatch_charging_entity": "",
        "dhw_schedule": "off",
        "dhw_target_c": 50.0,
        "dhw_allow_heater": False,
        "dhw_topup_below_c": 0.0,
        "dhw_legionella": True,
        "dhw_legionella_day": "sun",
        "dhw_legionella_c": 60.0,
        "report_notify": "",
        "report_day": "sun",
        "report_time": "18:00",
    }
    assert migrated["flow"] == V07_PAYLOAD["flow"]
    runtime = migrated["rooms"]["r1"]
    assert Override.from_dict(runtime["override"]) == Override(22.0, None, 1_900_000_000_000)
    assert runtime["last_manual_mode"] == "comfort"
    assert RoomLearning.from_dict(runtime["learning"]).samples == []
    assert AccuracyLog.from_list(runtime["accuracy"]).entries == []
