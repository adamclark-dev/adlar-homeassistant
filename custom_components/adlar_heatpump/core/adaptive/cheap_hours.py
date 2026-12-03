"""Select the N cheapest hours of each local calendar day.

Input: ``{hour_start_utc: price}`` (tz-aware hour starts, any tz; prices in any unit), the
local time zone, N and whether the hours must form one contiguous block. Output: the selected
hour starts (UTC) per local date. Only the prices that are known for a day are used, so a day
with fewer than N known hours selects all of them (or, contiguous, the longest available run's
cheapest N-or-fewer block).

* Non-contiguous: the N lowest prices; ties go to the earliest hour.
* Contiguous: the block of N consecutive hours (one hour apart in real time) with the lowest
  total; ties go to the earliest block.
* DST days have 23 or 25 hours; hours are grouped by the local date of their start, and
  "consecutive" is measured in real (UTC) time, so the repeated / skipped hour is handled.

Pure logic, no Home Assistant imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta, tzinfo

HOUR = timedelta(hours=1)


def _utc_hour(start: datetime) -> datetime:
    utc = start.astimezone(UTC)
    return utc.replace(minute=0, second=0, microsecond=0)


def group_by_local_day(
    prices: Mapping[datetime, float], tz: tzinfo
) -> dict[date, list[tuple[datetime, float]]]:
    """Group UTC hour starts by local date, sorted by time."""
    days: dict[date, list[tuple[datetime, float]]] = {}
    for start, price in prices.items():
        hour = _utc_hour(start)
        days.setdefault(hour.astimezone(tz).date(), []).append((hour, price))
    for hours in days.values():
        hours.sort(key=lambda item: item[0])
    return days


def _cheapest(hours: list[tuple[datetime, float]], count: int) -> frozenset[datetime]:
    # sort by price, then time: ties go to the earliest hour
    ranked = sorted(hours, key=lambda item: (item[1], item[0]))
    return frozenset(start for start, _ in ranked[:count])


def _runs(hours: list[tuple[datetime, float]]) -> list[list[tuple[datetime, float]]]:
    """Split time-sorted hours into runs of consecutive hours."""
    runs: list[list[tuple[datetime, float]]] = []
    for item in hours:
        if runs and item[0] - runs[-1][-1][0] == HOUR:
            runs[-1].append(item)
        else:
            runs.append([item])
    return runs


def _cheapest_block(hours: list[tuple[datetime, float]], count: int) -> frozenset[datetime]:
    runs = _runs(hours)
    size = min(count, max(len(run) for run in runs))
    best: tuple[float, datetime] | None = None
    best_block: list[tuple[datetime, float]] = []
    for run in runs:
        for index in range(len(run) - size + 1):
            block = run[index : index + size]
            key = (sum(price for _, price in block), block[0][0])
            if best is None or key < best:
                best, best_block = key, block
    return frozenset(start for start, _ in best_block)


def select_cheap_hours(
    prices: Mapping[datetime, float],
    tz: tzinfo,
    count: int,
    *,
    contiguous: bool = False,
) -> dict[date, frozenset[datetime]]:
    """Return the selected UTC hour starts per local date."""
    if count < 1:
        return {}
    selected: dict[date, frozenset[datetime]] = {}
    for day, hours in group_by_local_day(prices, tz).items():
        if not hours:
            continue
        selected[day] = _cheapest_block(hours, count) if contiguous else _cheapest(hours, count)
    return selected
