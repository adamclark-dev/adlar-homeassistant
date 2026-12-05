"""Unit tests of the heating hub native-resolution price levels and dispatch (core/hub, 0.12.0)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.hub.demand import (
    weighted_indoor,
    weighted_price_shift,
)
from custom_components.adlar_heatpump.core.hub.dispatch import (
    dispatch_windows,
    is_dispatch_entity,
    parse_planned,
    pick_dispatch_entity,
)
from custom_components.adlar_heatpump.core.hub.model import (
    HubSettings,
    HubValidationError,
    migrate_stored,
)
from custom_components.adlar_heatpump.core.hub.preheat import preheat_start_ms
from custom_components.adlar_heatpump.core.hub.price import (
    CHEAP,
    EXPENSIVE,
    NORMAL,
    SOURCE_DISPATCH,
    SOURCE_TARIFF,
    LevelSlot,
    PriceTimeline,
    classify_hours,
    classify_slots,
    hour_slots,
    price_adjustment,
)
from custom_components.adlar_heatpump.core.hub.room import RoomState

LONDON = ZoneInfo("Europe/London")
MIN = 60_000
HOUR = 3_600_000
CHEAP_P = 0.066
PEAK_P = 0.364


def _ms(value: datetime) -> float:
    return value.timestamp() * 1000


def _utc(ms: float) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def _go_slots(local_day: datetime, days: int = 1) -> list[tuple[datetime, datetime, float]]:
    """Intelligent Go half-hour slots for whole local days (6.6p 23:30-05:30, else 36.4p)."""
    start = local_day.replace(tzinfo=LONDON).astimezone(UTC)
    end = (local_day + timedelta(days=days)).replace(tzinfo=LONDON).astimezone(UTC)
    slots: list[tuple[datetime, datetime, float]] = []
    at = start
    while at < end:
        local = at.astimezone(LONDON)
        minute = local.hour * 60 + local.minute
        cheap = minute >= 23 * 60 + 30 or minute < 5 * 60 + 30
        slots.append((at, at + timedelta(minutes=30), CHEAP_P if cheap else PEAK_P))
        at += timedelta(minutes=30)
    return slots


def _cheap_local_ranges(levels: list[LevelSlot]) -> list[tuple[str, str]]:
    timeline = PriceTimeline(levels)
    return [
        (
            _utc(segment.start_ms).astimezone(LONDON).strftime("%d %H:%M"),
            _utc(segment.end_ms).astimezone(LONDON).strftime("%d %H:%M"),
        )
        for segment in timeline.segments
        if segment.level == CHEAP
    ]


# ------------------------------------------------------------------ classification


def test_intelligent_go_cheap_exactly_off_peak() -> None:
    """Half-hour slots: cheap exactly 23:30-05:30; 23:00-23:30 and 05:30-06:00 are not."""
    levels = classify_slots(_go_slots(datetime(2026, 12, 2), days=2), LONDON)
    assert len(levels) == 96
    assert _cheap_local_ranges(levels) == [
        ("02 00:00", "02 05:30"),
        ("02 23:30", "03 05:30"),
        ("03 23:30", "04 00:00"),
    ]
    timeline = PriceTimeline(levels)
    at = datetime(2026, 12, 2, 23, 15, tzinfo=UTC)
    assert timeline.level_at(_ms(at)) == EXPENSIVE
    assert timeline.level_at(_ms(at + timedelta(minutes=30))) == CHEAP
    assert timeline.level_at(_ms(datetime(2026, 12, 3, 5, 45, tzinfo=UTC))) == EXPENSIVE
    assert _utc(timeline.run_end(_ms(at)) or 0) == datetime(2026, 12, 2, 23, 30, tzinfo=UTC)
    assert _utc(timeline.run_end(_ms(at + timedelta(minutes=30))) or 0) == datetime(
        2026, 12, 3, 5, 30, tzinfo=UTC
    )
    assert timeline.level_at(_ms(datetime(2026, 12, 5, 1, 0, tzinfo=UTC))) is None


def test_hourly_averages_were_the_bug() -> None:
    """The same tariff as hourly averages makes 23:00 and 05:00 cheap (why slots matter)."""
    hours: dict[datetime, list[float]] = {}
    for start, _end, price in _go_slots(datetime(2026, 12, 2)):
        hours.setdefault(start.replace(minute=0), []).append(price)
    averaged = {hour: sum(p) / len(p) for hour, p in hours.items()}
    levels = classify_slots(hour_slots(averaged), LONDON)
    timeline = PriceTimeline(levels)
    assert timeline.level_at(_ms(datetime(2026, 12, 2, 23, 10, tzinfo=UTC))) == CHEAP


def test_dst_spring_forward_day() -> None:
    """A 23-hour day (46 slots, under a quarter cheap) is still cheap only 23:30-05:30."""
    levels = classify_slots(_go_slots(datetime(2026, 3, 29)), LONDON)
    assert len(levels) == 46
    assert _cheap_local_ranges(levels) == [("29 00:00", "29 05:30"), ("29 23:30", "30 00:00")]
    assert {slot.level for slot in levels} == {CHEAP, EXPENSIVE}


def test_dst_fall_back_day() -> None:
    """A 25-hour day: the repeated 01:00 hour is cheap both times."""
    levels = classify_slots(_go_slots(datetime(2026, 10, 25)), LONDON)
    assert len(levels) == 50
    cheap = [slot for slot in levels if slot.level == CHEAP]
    assert sum(slot.end_ms - slot.start_ms for slot in cheap) == 7 * HOUR


def test_hourly_source_unchanged() -> None:
    """One-hour slots classify exactly like classify_hours."""
    day = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    for values in (
        [float(i) for i in range(1, 25)],
        [0.25] * 24,
        [0.1, 0.5, 0.9],
        [-0.05, -0.01, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
        [0.3, 0.1, 0.1, 0.2, 0.9, 0.9, 0.4, 0.35, 0.3, 0.12],
    ):
        prices = {day + timedelta(hours=index): value for index, value in enumerate(values)}
        hourly = classify_hours(prices, LONDON)
        slots = classify_slots(hour_slots(prices), LONDON)
        assert {int(slot.start_ms): slot.level for slot in slots} == hourly


def test_mixed_durations_weighted() -> None:
    """Percentiles are weighted by slot duration; a short dip does not dominate."""
    day = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
    slots = [
        (day, day + timedelta(hours=6), 0.10),  # 6 h cheap
        (day + timedelta(hours=6), day + timedelta(hours=6, minutes=30), 0.05),
        (day + timedelta(hours=6, minutes=30), day + timedelta(hours=24), 0.30),
    ]
    levels = classify_slots(slots, LONDON)
    assert [slot.level for slot in levels] == [CHEAP, CHEAP, EXPENSIVE]
    # sparse (< 4 h of data) or bad slots: normal / ignored
    short = classify_slots(
        [
            (day, day + timedelta(hours=1), 0.1),
            (day + timedelta(hours=1), day + timedelta(hours=2), 0.9),
            (day + timedelta(hours=3), day + timedelta(hours=2), 0.5),  # end before start
        ],
        LONDON,
    )
    assert [slot.level for slot in short] == [NORMAL, NORMAL]


# ------------------------------------------------------------------ timeline and dispatch


def test_timeline_dispatch_overlay() -> None:
    """Dispatch windows are cheap on top of the tariff; runs merge across sources."""
    tariff = [
        LevelSlot(0, HOUR, EXPENSIVE),
        LevelSlot(HOUR, 2 * HOUR, CHEAP),
        LevelSlot(2 * HOUR, 3 * HOUR, NORMAL),
    ]
    timeline = PriceTimeline(tariff, [(30 * MIN, HOUR), (150 * MIN, 4 * HOUR)])
    at = timeline.at(40 * MIN)
    assert at is not None and (at.level, at.source) == (CHEAP, SOURCE_DISPATCH)
    assert timeline.at(10 * MIN) == LevelSlot(0, 30 * MIN, EXPENSIVE, SOURCE_TARIFF)
    assert timeline.run_bounds(40 * MIN) == (30 * MIN, 2 * HOUR)
    assert timeline.level_at(130 * MIN) == NORMAL
    assert timeline.level_at(200 * MIN) == CHEAP  # dispatch beyond the tariff
    assert timeline.level_at(5 * HOUR) is None
    assert timeline.next_change(10 * MIN) == 30 * MIN
    assert timeline.next_change(5 * HOUR) is None
    assert not PriceTimeline()


def test_parse_planned_dispatches() -> None:
    """Bad items are ignored; datetimes and ISO texts both work."""
    start = datetime(2026, 12, 2, 13, 0, tzinfo=UTC)
    planned = [
        {"start": start, "end": start + timedelta(minutes=30), "charge_in_kwh": 1.2},
        {"start": "2026-12-02T15:00:00+00:00", "end": "2026-12-02T16:00:00+00:00"},
        {"start": "2026-12-02T17:00:00", "end": "2026-12-02T17:30:00"},  # naive = UTC
        {"start": "nonsense", "end": "2026-12-02T16:00:00+00:00"},
        {"start": start, "end": start},  # empty
        {"end": start},
        42,
        None,
    ]
    windows = parse_planned(planned)
    assert [(_utc(a).hour, _utc(b).minute) for a, b in windows] == [(13, 30), (15, 0), (17, 30)]
    assert parse_planned(None) == [] and parse_planned("x") == []


def test_dispatch_windows_follow_entity_state() -> None:
    """A window containing now counts only while the entity is on; future ones always."""
    now = _ms(datetime(2026, 12, 2, 10, 30, tzinfo=UTC))
    attributes = {
        "planned_dispatches": [
            {"start": "2026-12-02T10:00:00+00:00", "end": "2026-12-02T11:00:00+00:00"},
            {"start": "2026-12-02T13:00:00+00:00", "end": "2026-12-02T14:00:00+00:00"},
            {"start": "2026-12-02T08:00:00+00:00", "end": "2026-12-02T09:00:00+00:00"},
        ]
    }
    off = dispatch_windows(active=False, attributes=attributes, now_ms=now)
    assert [_utc(a).hour for a, _ in off] == [13]
    on = dispatch_windows(active=True, attributes=attributes, now_ms=now)
    assert [_utc(a).hour for a, _ in on] == [10, 13]
    # on without a planned window: the current window from current_start / current_end
    current = {
        "current_start": datetime(2026, 12, 2, 10, 15, tzinfo=UTC),
        "current_end": "2026-12-02T11:15:00+00:00",
    }
    assert dispatch_windows(active=True, attributes=current, now_ms=now) == [
        (now - 15 * MIN, now + 45 * MIN)
    ]
    assert dispatch_windows(active=True, attributes={}, now_ms=now) == []


def test_dispatch_entity_choice() -> None:
    """Auto takes the single candidate; none disables; an entity id is used as is."""
    entity = "binary_sensor.octopus_energy_a_intelligent_dispatching"
    assert is_dispatch_entity(entity, "octopus_energy")
    assert not is_dispatch_entity(entity, "template")
    assert not is_dispatch_entity(entity.replace("binary_sensor.", "sensor."), "octopus_energy")
    assert pick_dispatch_entity("", [entity]) == entity
    assert pick_dispatch_entity("", []) is None
    assert pick_dispatch_entity("", [entity, "binary_sensor.b_intelligent_dispatching"]) is None
    assert pick_dispatch_entity("none", [entity]) is None
    assert pick_dispatch_entity("binary_sensor.mine", []) == "binary_sensor.mine"


# ------------------------------------------------------------------ pre-heat with slots


def test_preheat_moves_into_half_hour_cheap_run() -> None:
    """The start moves to the last hour of the latest cheap run, never into a dear slot."""
    levels = classify_slots(_go_slots(datetime(2026, 12, 2), days=2), LONDON)
    timeline = PriceTimeline(levels)
    change = _ms(datetime(2026, 12, 3, 7, 0, tzinfo=UTC))
    # needs 60 min -> 06:00 (expensive); latest cheap run ends 05:30 -> start 04:30
    start = preheat_start_ms(change, 60, 180, timeline)
    assert _utc(start) == datetime(2026, 12, 3, 4, 30, tzinfo=UTC)
    # window 07:00 - 100 min = 05:20: the start is never before the window
    start = preheat_start_ms(change, 60, 100, timeline)
    assert _utc(start) == datetime(2026, 12, 3, 5, 20, tzinfo=UTC)
    # a dispatch window 06:00-06:30 is cheap too
    dispatch = PriceTimeline(levels, [(change - 60 * MIN, change - 30 * MIN)])
    start = preheat_start_ms(change, 30, 180, dispatch)
    assert _utc(start) == datetime(2026, 12, 3, 6, 0, tzinfo=UTC)


# ------------------------------------------------------------------ adjustments and input


def _adjust(mode: str, target: float, level: str, dip: float) -> float:
    return price_adjustment(
        mode,
        target,
        level=level,
        comfort_temp=21.0,
        preheat_c=0.5,
        setback_c=1.0,
        holiday_temp=12.0,
        eco_temp=17.0,
        comfort_dip_c=dip,
    )


def test_comfort_dip() -> None:
    """Opt-in dip of comfort in expensive hours, never below eco; default 0 = none."""
    assert _adjust("comfort", 21.0, EXPENSIVE, 0.0) == 0.0
    assert _adjust("comfort", 21.0, EXPENSIVE, 0.5) == -0.5
    assert _adjust("comfort", 17.3, EXPENSIVE, 1.0) == -0.3  # floor: eco
    assert _adjust("comfort", 16.0, EXPENSIVE, 1.0) == 0.0  # already below eco
    for mode in ("preheat", "boost", "override"):
        assert _adjust(mode, 21.0, EXPENSIVE, 1.0) == 0.0
    assert _adjust("comfort", 21.0, NORMAL, 1.0) == 0.0
    assert _adjust("comfort", 21.0, CHEAP, 1.0) == 0.5


def _state(
    room_id: str, weight: float, adjust: float, temperature: float | None = 20.0
) -> RoomState:
    return RoomState(
        room_id=room_id,
        temperature=temperature,
        target=21.0 + adjust,
        effective_mode="comfort",
        calling=False,
        deficit=None,
        valve_pct=None,
        weight=weight,
        price_adjust_c=adjust,
    )


def test_weighted_price_shift() -> None:
    """Weighted like the target: rooms with a temperature and a target only."""
    states = [_state("a", 3.0, 1.0), _state("b", 1.0, 0.0), _state("c", 5.0, 2.0, None)]
    assert weighted_price_shift(states) == 0.75
    indoor = weighted_indoor(states)
    assert indoor is not None
    assert indoor.price_shift_c == 0.75 and indoor.target == 21.75
    assert weighted_price_shift([]) == 0.0


# ------------------------------------------------------------------ settings


def test_price_settings() -> None:
    """Boost up to 2 °C, dip 0-1 °C (default 0), dispatch entity auto / none / binary_sensor."""
    settings = HubSettings()
    assert settings.price_comfort_dip_c == 0.0 and settings.dispatch_entity == ""
    merged = settings.merged(
        {"price_preheat_c": 2.0, "price_comfort_dip_c": 1.0, "dispatch_entity": "none"}
    )
    assert merged.price_preheat_c == 2.0 and merged.price_comfort_dip_c == 1.0
    assert merged.dispatch_entity == "none"
    entity = "binary_sensor.octopus_energy_a_intelligent_dispatching"
    assert settings.merged({"dispatch_entity": entity}).dispatch_entity == entity
    for bad in (
        {"price_preheat_c": 2.1},
        {"price_comfort_dip_c": 1.5},
        {"dispatch_entity": "sensor.x"},
        {"dispatch_entity": 3},
    ):
        with pytest.raises(HubValidationError):
            settings.merged(bad)
    # stored values are kept (the range only widened); bad ones take the default
    restored = HubSettings.from_dict(
        {"price_preheat_c": 1.0, "price_comfort_dip_c": 7, "dispatch_entity": "x"}
    )
    assert restored.price_preheat_c == 1.0
    assert restored.price_comfort_dip_c == 0.0 and restored.dispatch_entity == ""


def test_migrate_v6_to_v7() -> None:
    """No data change: the new settings take their defaults when loaded."""
    data = {"config": {"settings": {"price_preheat_c": 0.8}}, "rooms": {}, "trv_backoff": {}}
    assert migrate_stored(6, data) == data
