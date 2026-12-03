"""Tests of the cheap-hours selection (pure)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.adlar_heatpump.core.adaptive.cheap_hours import (
    group_by_local_day,
    select_cheap_hours,
)

LONDON = ZoneInfo("Europe/London")
HOUR = timedelta(hours=1)


def _day(year: int, month: int, day: int, prices: list[float]) -> dict[datetime, float]:
    """Hourly prices from local midnight (UTC keys), one per real hour."""
    start = datetime(year, month, day, tzinfo=LONDON).astimezone(UTC)
    return {start + HOUR * index: price for index, price in enumerate(prices)}


def _local_hours(selected: frozenset[datetime]) -> list[int]:
    return sorted(hour.astimezone(LONDON).hour for hour in selected)


def test_cheapest_separate_hours() -> None:
    """The N lowest prices of the day are selected."""
    prices = [0.30] * 24
    prices[2], prices[14], prices[23] = 0.05, 0.10, 0.07
    result = select_cheap_hours(_day(2026, 1, 15, prices), LONDON, 3)
    assert _local_hours(result[date(2026, 1, 15)]) == [2, 14, 23]


def test_ties_go_to_the_earliest_hour() -> None:
    """Equal prices: the earliest hours win."""
    prices = [0.20] * 24
    prices[5] = prices[6] = prices[20] = 0.10
    result = select_cheap_hours(_day(2026, 1, 15, prices), LONDON, 2)
    assert _local_hours(result[date(2026, 1, 15)]) == [5, 6]


def test_contiguous_block() -> None:
    """Contiguous mode picks the cheapest block of N consecutive hours."""
    prices = [0.30] * 24
    # cheapest single hours are spread out, the cheapest 3-hour block is 01-03
    prices[0] = 0.01
    prices[10] = 0.02
    prices[1:4] = [0.08, 0.08, 0.08]
    result = select_cheap_hours(_day(2026, 1, 15, prices), LONDON, 3, contiguous=True)
    assert _local_hours(result[date(2026, 1, 15)]) == [0, 1, 2]
    prices[0] = 0.30
    result = select_cheap_hours(_day(2026, 1, 15, prices), LONDON, 3, contiguous=True)
    assert _local_hours(result[date(2026, 1, 15)]) == [1, 2, 3]


def test_contiguous_tie_takes_earliest_block() -> None:
    """Two blocks with the same total: the earliest one."""
    prices = [0.30] * 24
    prices[4:6] = [0.1, 0.1]
    prices[18:20] = [0.1, 0.1]
    result = select_cheap_hours(_day(2026, 1, 15, prices), LONDON, 2, contiguous=True)
    assert _local_hours(result[date(2026, 1, 15)]) == [4, 5]


def test_contiguous_does_not_bridge_gaps() -> None:
    """A missing hour breaks a block; fewer known hours than N selects the longest run."""
    hours = _day(2026, 1, 15, [0.1, 0.1, 0.5, 0.1])
    del hours[min(hours) + 2 * HOUR]
    result = select_cheap_hours(hours, LONDON, 3, contiguous=True)
    assert len(result[date(2026, 1, 15)]) == 2


def test_fewer_known_hours_than_n() -> None:
    """Only the known prices of a day are used."""
    result = select_cheap_hours(_day(2026, 1, 15, [0.2, 0.1]), LONDON, 3)
    assert len(result[date(2026, 1, 15)]) == 2


def test_days_are_local_calendar_days() -> None:
    """Hours are grouped by their local date; tomorrow is selected separately."""
    prices = {**_day(2026, 7, 1, [0.2] * 24), **_day(2026, 7, 2, [0.3] * 24)}
    # 23:00 local on 1 July is 22:00 UTC (BST): it belongs to 1 July
    late = datetime(2026, 7, 1, 23, tzinfo=LONDON).astimezone(UTC)
    prices[late] = 0.01
    result = select_cheap_hours(prices, LONDON, 1)
    assert result[date(2026, 7, 1)] == frozenset({late})
    assert len(result[date(2026, 7, 2)]) == 1


def test_dst_short_and_long_days() -> None:
    """Spring-forward days have 23 hours, fall-back days 25; contiguous spans the change."""
    spring = _day(2026, 3, 29, [0.3] * 23)
    groups = group_by_local_day(spring, LONDON)
    assert len(groups[date(2026, 3, 29)]) == 23
    autumn = _day(2026, 10, 25, [0.3] * 25)
    groups = group_by_local_day(autumn, LONDON)
    assert len(groups[date(2026, 10, 25)]) == 25

    # the repeated 01:00 hour on 25 October: both are real, consecutive hours
    keys = sorted(autumn)
    autumn[keys[1]] = autumn[keys[2]] = 0.05
    result = select_cheap_hours(autumn, LONDON, 2, contiguous=True)
    assert result[date(2026, 10, 25)] == frozenset({keys[1], keys[2]})
    assert [h.astimezone(LONDON).hour for h in sorted(result[date(2026, 10, 25)])] == [1, 1]


def test_invalid_count() -> None:
    """N below 1 selects nothing."""
    assert select_cheap_hours(_day(2026, 1, 15, [0.1]), LONDON, 0) == {}
