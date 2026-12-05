"""Heating hub price levels and price adjustments (new in 0.8.0, no TypeScript original).

Hourly prices (the smart manager's ``{UTC hour start: price}``, any unit, the same data as the
cheap-hours sensor) are classified per local calendar day: an hour is ``cheap`` at or below the
day's 25th percentile, ``expensive`` at or above its 75th percentile, else ``normal``. Days with
fewer than 4 known hours, or whose prices hardly differ (spread below 5 % of the mean absolute
price), are all ``normal``. Relative levels work for any currency and tariff (Octopus, spot
prices with negative hours) without thresholds.

Price adjustments of a room target (only while the hub's ``price_aware`` setting is on):

* cheap hour, effective mode ``comfort`` / ``preheat``: ``+price_preheat_c``, never above
  comfort + ``price_preheat_c`` (at most comfort + 2.0 °C; 0.8.0-0.11.0 capped at comfort + 1.0);
* expensive hour, effective mode ``eco`` / ``away``: ``-price_setback_c``, never below the floor
  (max(12 °C, holiday temperature)), and never raising a target that is already below it;
* expensive hour, effective mode ``comfort`` (0.12.0, opt-in ``price_comfort_dip_c``, default 0):
  ``-price_comfort_dip_c``, never below the room's eco temperature; never in boost, pre-heat or
  override (other effective modes). With the default 0 comfort periods are never reduced.

0.12.0, native resolution (:class:`PriceTimeline`): price slots of any length (the smart
manager's ``price_slots``, e.g. Octopus 30-minute rates) are classified per local day with the
same rule, the percentiles weighted by slot duration (equal slots: exactly the hourly rule) and
"at least 4 hours of data" measured in slot time. Deviation from the hourly rule (only reachable
with heavy ties): a percentile equal to the day's highest (lowest) price does not make every
slot cheap (expensive); only the slots strictly below (above) it are.
Octopus Intelligent dispatch windows (:mod:`.dispatch`) are laid over the tariff slots as
``cheap`` (source ``dispatch``).
:func:`classify_hours` / :func:`level_at` (``{UTC hour start: level}``) stay for the hourly
callers. Time is injected (epoch ms / aware datetimes).
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import pairwise
import math
from typing import Final

from ..adaptive.cheap_hours import group_by_local_day
from ..util.jscompat import js_round_to

CHEAP: Final = "cheap"
NORMAL: Final = "normal"
EXPENSIVE: Final = "expensive"
LEVELS: Final = (CHEAP, NORMAL, EXPENSIVE)
HOUR_MS: Final = 3_600_000
MIN_DAY_HOURS: Final = 4
MIN_RELATIVE_SPREAD: Final = 0.05
CHEAP_QUANTILE: Final = 0.25
EXPENSIVE_QUANTILE: Final = 0.75
COMFORT_CAP_C: Final = 2.0  # most a cheap hour raises a room above comfort (0.12.0; was 1.0)
SETBACK_FLOOR_C: Final = 12.0
SOURCE_TARIFF: Final = "tariff"
SOURCE_DISPATCH: Final = "dispatch"
MIN_DAY_MS: Final = MIN_DAY_HOURS * HOUR_MS
_HOUR: Final = timedelta(hours=1)


def hour_start_ms(ms: float) -> int:
    """Start of the UTC hour containing ``ms`` (epoch ms)."""
    return int(math.floor(ms / HOUR_MS) * HOUR_MS)


def _percentile(sorted_values: list[float], q: float) -> float:
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _weighted_percentile(items: list[tuple[float, float]], q: float) -> float:
    """Linear percentile of (value, weight) sorted by value; equal weights = :func:`_percentile`.

    Item ``i`` sits at ``(C_i - w_i) / (W - w_last)`` (``C_i`` cumulative weight), which for
    equal weights is ``i / (n - 1)``, the plain linear rule.
    """
    total = sum(weight for _, weight in items)
    denominator = total - items[-1][1]
    if len(items) == 1 or denominator <= 0:
        return items[-1][0]
    cumulative = 0.0
    positions: list[float] = []
    for _value, weight in items:
        cumulative += weight
        positions.append((cumulative - weight) / denominator)
    for index in range(1, len(items)):
        if q <= positions[index]:
            lo_pos, hi_pos = positions[index - 1], positions[index]
            lo, hi = items[index - 1][0], items[index][0]
            if hi_pos <= lo_pos:
                return lo
            return lo + (hi - lo) * (q - lo_pos) / (hi_pos - lo_pos)
    return items[-1][0]


def classify_hours(prices: Mapping[datetime, float], tz: tzinfo) -> dict[int, str]:
    """Return ``{UTC hour start (epoch ms): level}`` for every hour with a price."""
    levels: dict[int, str] = {}
    for hours in group_by_local_day(prices, tz).values():
        values = sorted(price for _, price in hours)
        mean_abs = sum(abs(price) for price in values) / len(values)
        flat = values[-1] - values[0] <= max(mean_abs * MIN_RELATIVE_SPREAD, 1e-9)
        if len(values) < MIN_DAY_HOURS or flat:
            for start, _price in hours:
                levels[_ms(start)] = NORMAL
            continue
        low = _percentile(values, CHEAP_QUANTILE)
        high = _percentile(values, EXPENSIVE_QUANTILE)
        for start, price in hours:
            if price <= low:
                level = CHEAP
            elif price >= high:
                level = EXPENSIVE
            else:
                level = NORMAL
            levels[_ms(start)] = level
    return levels


def _ms(start: datetime) -> int:
    return hour_start_ms(start.astimezone(UTC).timestamp() * 1000)


def level_at(levels: Mapping[int, str] | None, now_ms: float) -> str | None:
    """Price level of the hour containing ``now_ms`` (None without a price)."""
    if not levels:
        return None
    return levels.get(hour_start_ms(now_ms))


def price_adjustment(
    mode: str,
    target: float | None,
    *,
    level: str | None,
    comfort_temp: float,
    preheat_c: float,
    setback_c: float,
    holiday_temp: float,
    eco_temp: float | None = None,
    comfort_dip_c: float = 0.0,
) -> float:
    """Target change (°C) for the price level (0 when nothing applies; see the docstring)."""
    if target is None or level is None:
        return 0.0
    if level == CHEAP and mode in ("comfort", "preheat"):
        cap = max(0.0, min(preheat_c, COMFORT_CAP_C))
        raised = min(target + preheat_c, comfort_temp + cap)
        return js_round_to(max(0.0, raised - target), 2)
    if level == EXPENSIVE and mode in ("eco", "away"):
        floor = max(SETBACK_FLOOR_C, holiday_temp)
        lowered = max(target - setback_c, min(target, floor))
        return js_round_to(min(0.0, lowered - target), 2)
    if level == EXPENSIVE and mode == "comfort" and comfort_dip_c > 0 and eco_temp is not None:
        lowered = max(target - comfort_dip_c, min(target, eco_temp))
        return js_round_to(min(0.0, lowered - target), 2)
    return 0.0


# ------------------------------------------------------------------ native-resolution slots


@dataclass(slots=True, frozen=True)
class LevelSlot:
    """A price level over ``[start_ms, end_ms)`` (epoch ms)."""

    start_ms: float
    end_ms: float
    level: str
    source: str = SOURCE_TARIFF


def classify_slots(
    slots: Iterable[tuple[datetime, datetime, float]], tz: tzinfo
) -> list[LevelSlot]:
    """Classify price slots (UTC aware start, end, price) per local day of their start.

    Slots with ``end <= start`` are ignored; overlapping slots keep the first (sorted by start).
    """
    days: dict[date, list[tuple[float, float, float]]] = {}
    last_end = -math.inf
    for start, end, price in sorted(slots, key=lambda item: item[0]):
        start_ms = start.timestamp() * 1000
        end_ms = end.timestamp() * 1000
        if end_ms <= start_ms or start_ms < last_end or not math.isfinite(price):
            continue
        last_end = end_ms
        days.setdefault(start.astimezone(tz).date(), []).append((start_ms, end_ms, price))
    result: list[LevelSlot] = []
    for day_slots in days.values():
        durations = {end - start for start, end, _ in day_slots}
        values = sorted(price for _, _, price in day_slots)
        mean_abs = sum(abs(price) for price in values) / len(values)
        flat = values[-1] - values[0] <= max(mean_abs * MIN_RELATIVE_SPREAD, 1e-9)
        if sum(end - start for start, end, _ in day_slots) < MIN_DAY_MS or flat:
            result.extend(LevelSlot(start, end, NORMAL) for start, end, _ in day_slots)
            continue
        if len(durations) == 1:  # equal slots: the plain (hourly) rule
            low = _percentile(values, CHEAP_QUANTILE)
            high = _percentile(values, EXPENSIVE_QUANTILE)
        else:
            weighted = sorted((price, end - start) for start, end, price in day_slots)
            low = _weighted_percentile(weighted, CHEAP_QUANTILE)
            high = _weighted_percentile(weighted, EXPENSIVE_QUANTILE)
        # ties: when the 25th percentile is the day's highest price (fewer than a quarter of
        # the slots are cheaper, e.g. Intelligent Go on a 23-hour DST day) only the slots below
        # it are cheap, not the whole day; likewise for expensive at the lowest price
        cheap_max_inclusive = low < values[-1]
        expensive_min_inclusive = high > values[0]
        for slot_start, slot_end, price in day_slots:
            if price < low or (price == low and cheap_max_inclusive):
                level = CHEAP
            elif price > high or (price == high and expensive_min_inclusive):
                level = EXPENSIVE
            else:
                level = NORMAL
            result.append(LevelSlot(slot_start, slot_end, level))
    result.sort(key=lambda slot: slot.start_ms)
    return result


def hour_slots(prices: Mapping[datetime, float]) -> list[tuple[datetime, datetime, float]]:
    """``{UTC hour start: price}`` as one-hour slots (sources without native slots)."""
    return [
        (start, start + _HOUR, price)
        for start, price in sorted(prices.items(), key=lambda item: item[0])
    ]


class PriceTimeline:
    """Sorted, non-overlapping price level segments (tariff slots with dispatch windows on top).

    Gaps (no price) have no level. Adjacent segments with the same level and source are merged.
    """

    __slots__ = ("_starts", "segments")

    def __init__(
        self,
        tariff: Sequence[LevelSlot] = (),
        dispatch: Sequence[tuple[float, float]] = (),
    ) -> None:
        """Lay the ``dispatch`` windows (epoch ms) over the ``tariff`` slots as cheap."""
        windows = sorted((start, end) for start, end in dispatch if end > start)
        tariff = sorted(tariff, key=lambda slot: slot.start_ms)
        points = sorted(
            {p for slot in tariff for p in (slot.start_ms, slot.end_ms)}
            | {p for window in windows for p in window}
        )
        segments: list[LevelSlot] = []
        t_index = 0
        for a, b in pairwise(points):
            level: str | None = None
            source = SOURCE_TARIFF
            if any(start <= a and b <= end for start, end in windows):
                level, source = CHEAP, SOURCE_DISPATCH
            else:
                while t_index < len(tariff) and tariff[t_index].end_ms <= a:
                    t_index += 1
                if t_index < len(tariff) and tariff[t_index].start_ms <= a:
                    level = tariff[t_index].level
            if level is None:
                continue
            last = segments[-1] if segments else None
            if (
                last is not None
                and last.end_ms == a
                and last.level == level
                and last.source == source
            ):
                segments[-1] = LevelSlot(last.start_ms, b, level, source)
            else:
                segments.append(LevelSlot(a, b, level, source))
        self.segments: tuple[LevelSlot, ...] = tuple(segments)
        self._starts = [segment.start_ms for segment in segments]

    @classmethod
    def from_hour_levels(cls, levels: Mapping[int, str]) -> PriceTimeline:
        """Timeline of ``{UTC hour start (epoch ms): level}`` (:func:`classify_hours`)."""
        return cls(
            [
                LevelSlot(float(start), float(start + HOUR_MS), level)
                for start, level in levels.items()
            ]
        )

    def __bool__(self) -> bool:
        """Whether any price level is known."""
        return bool(self.segments)

    def _index(self, ms: float) -> int | None:
        index = bisect_right(self._starts, ms) - 1
        if index >= 0 and ms < self.segments[index].end_ms:
            return index
        return None

    def at(self, ms: float) -> LevelSlot | None:
        """Segment containing ``ms`` (None in a gap)."""
        index = self._index(ms)
        return self.segments[index] if index is not None else None

    def level_at(self, ms: float) -> str | None:
        """Price level at ``ms`` (None without a price)."""
        segment = self.at(ms)
        return segment.level if segment is not None else None

    def run_bounds(self, ms: float) -> tuple[float, float] | None:
        """Start and end of the run of contiguous segments with the level at ``ms``."""
        index = self._index(ms)
        if index is None:
            return None
        level = self.segments[index].level
        first = last = index
        while first > 0 and (
            self.segments[first - 1].level == level
            and self.segments[first - 1].end_ms == self.segments[first].start_ms
        ):
            first -= 1
        while last + 1 < len(self.segments) and (
            self.segments[last + 1].level == level
            and self.segments[last + 1].start_ms == self.segments[last].end_ms
        ):
            last += 1
        return self.segments[first].start_ms, self.segments[last].end_ms

    def run_end(self, ms: float) -> float | None:
        """When the level at ``ms`` ends (None in a gap)."""
        bounds = self.run_bounds(ms)
        return bounds[1] if bounds is not None else None

    def next_change(self, ms: float) -> float | None:
        """First time after ``ms`` at which the level changes (incl. a price starting / ending)."""
        if (end := self.run_end(ms)) is not None:
            return end
        index = bisect_right(self._starts, ms)
        return self.segments[index].start_ms if index < len(self.segments) else None

    def latest_cheap_before(self, ms: float, earliest_ms: float) -> tuple[float, float] | None:
        """Bounds of the latest cheap run ending at or before ``ms`` and after ``earliest_ms``."""
        index = bisect_right(self._starts, ms) - 1
        while index >= 0:
            segment = self.segments[index]
            if segment.end_ms <= earliest_ms:
                return None
            if segment.level == CHEAP and segment.end_ms <= ms:
                return self.run_bounds(segment.start_ms)
            index -= 1
        return None
