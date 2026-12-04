"""Heating hub price levels and price adjustments (new in 0.8.0, no TypeScript original).

Hourly prices (the smart manager's ``{UTC hour start: price}``, any unit, the same data as the
cheap-hours sensor) are classified per local calendar day: an hour is ``cheap`` at or below the
day's 25th percentile, ``expensive`` at or above its 75th percentile, else ``normal``. Days with
fewer than 4 known hours, or whose prices hardly differ (spread below 5 % of the mean absolute
price), are all ``normal``. Relative levels work for any currency and tariff (Octopus, spot
prices with negative hours) without thresholds.

Price adjustments of a room target (only while the hub's ``price_aware`` setting is on):

* cheap hour, effective mode ``comfort`` / ``preheat``: ``+price_preheat_c``, never above
  comfort + 1.0 °C;
* expensive hour, effective mode ``eco`` / ``away``: ``-price_setback_c``, never below the floor
  (max(12 °C, holiday temperature)), and never raising a target that is already below it;
* comfort periods are never reduced. Time is injected (epoch ms / aware datetimes).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, tzinfo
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
COMFORT_CAP_C: Final = 1.0
SETBACK_FLOOR_C: Final = 12.0


def hour_start_ms(ms: float) -> int:
    """Start of the UTC hour containing ``ms`` (epoch ms)."""
    return int(math.floor(ms / HOUR_MS) * HOUR_MS)


def _percentile(sorted_values: list[float], q: float) -> float:
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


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
) -> float:
    """Target change (°C) for the price level (0 when nothing applies; see the docstring)."""
    if target is None or level is None:
        return 0.0
    if level == CHEAP and mode in ("comfort", "preheat"):
        raised = min(target + preheat_c, comfort_temp + COMFORT_CAP_C)
        return js_round_to(max(0.0, raised - target), 2)
    if level == EXPENSIVE and mode in ("eco", "away"):
        floor = max(SETBACK_FLOOR_C, holiday_temp)
        lowered = max(target - setback_c, min(target, floor))
        return js_round_to(min(0.0, lowered - target), 2)
    return 0.0
