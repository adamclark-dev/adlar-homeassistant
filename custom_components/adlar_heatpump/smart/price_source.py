"""Turn an electricity price entity into the hourly price object of the price optimizer.

The Homey app received prices through the ``receive_external_energy_prices`` flow card as
``{"0": 0.11, "1": 0.10, ...}`` (key = hour offset from the current hour, value = EUR/kWh);
:meth:`EnergyPriceOptimizer.set_external_prices` still takes that object. This module reads a
price entity's state and attributes and builds that object.

Supported attribute formats (checked in this order; the first that yields prices wins):

1. Nord Pool (HACS custom component): ``raw_today`` / ``raw_tomorrow`` = lists of
   ``{"start": datetime|iso, "end": ..., "value": float}`` (hourly or 15-minute).
2. ENTSO-e (HACS ``entsoe``): ``prices_today`` / ``prices_tomorrow`` or ``prices`` = lists of
   ``{"time": iso, "price": float}``.
3. Tibber-like / generic: ``today`` / ``tomorrow`` or ``prices`` / ``data`` / ``forecast`` =
   lists of objects with a start key (``start``, ``startsAt``, ``starts_at``, ``start_time``,
   ``time``, ``from``, ``datetime``) and a value key (``value``, ``price``, ``total``,
   ``price_per_kwh``, ``electricity_price``).
4. Plain lists of numbers in ``today`` / ``tomorrow`` (Nord Pool style): spread evenly over the
   local day (24 values = hourly, 96 = 15 minutes, 48 = 30 minutes).
5. Fallback: the entity state as the current hour's price.

Sub-hourly prices are averaged per clock hour. Prices are converted to EUR/kWh-like units per kWh:
a ``unit_of_measurement`` (or ``unit``) containing ``MWh`` is divided by 1000, and a unit that
starts with ``c``/``ct``/``¢`` (cents) is divided by 100. Hours that already ended are dropped.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta, tzinfo
import logging
import math
from typing import Any

_LOGGER = logging.getLogger(__name__)

HOUR_MS = 3_600_000

START_KEYS = ("start", "startsAt", "starts_at", "start_time", "time", "from", "datetime")
VALUE_KEYS = ("value", "price", "total", "price_per_kwh", "electricity_price")
GENERIC_LIST_KEYS = ("prices", "data", "forecast")


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _datetime(value: Any, tz: tzinfo) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=tz)
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=tz)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        # epoch seconds or ms
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, tz=UTC)
    return None


def unit_divisor(unit: Any) -> float:
    """Divisor that converts a price unit to <currency>/kWh."""
    if not isinstance(unit, str):
        return 1.0
    text = unit.strip()
    lowered = text.lower()
    divisor = 1.0
    if "mwh" in lowered:
        divisor *= 1000
    if lowered.startswith(("c/", "ct", "cent", "¢", "c ")) or lowered == "c":
        divisor *= 100
    return divisor


def _from_dict_list(items: Iterable[Any], tz: tzinfo) -> list[tuple[datetime, float]]:
    points: list[tuple[datetime, float]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        start = next((item[k] for k in START_KEYS if k in item), None)
        value = next((item[k] for k in VALUE_KEYS if k in item), None)
        start_dt = _datetime(start, tz)
        number = _number(value)
        if start_dt is not None and number is not None:
            points.append((start_dt, number))
    return points


def _from_number_list(values: list[Any], day: date, tz: tzinfo) -> list[tuple[datetime, float]]:
    numbers = [_number(v) for v in values]
    count = len(numbers)
    if count == 0 or 1440 % count != 0:
        return []
    step = timedelta(minutes=1440 // count)
    midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
    return [
        (midnight + step * index, number)
        for index, number in enumerate(numbers)
        if number is not None
    ]


def extract_price_points(
    attributes: Mapping[str, Any], now: datetime, tz: tzinfo
) -> list[tuple[datetime, float]]:
    """Return (start, price) points from the supported attribute formats (unconverted)."""
    # 1. Nord Pool raw lists
    for keys in (("raw_today", "raw_tomorrow"), ("prices_today", "prices_tomorrow")):
        points: list[tuple[datetime, float]] = []
        for key in keys:
            value = attributes.get(key)
            if isinstance(value, list):
                points.extend(_from_dict_list(value, tz))
        if points:
            return points
    # 3. dict lists in today/tomorrow or generic list keys
    points = []
    today_local = now.astimezone(tz).date()
    for key, day in (("today", today_local), ("tomorrow", today_local + timedelta(days=1))):
        value = attributes.get(key)
        if not isinstance(value, list) or not value:
            continue
        if all(isinstance(v, Mapping) for v in value):
            points.extend(_from_dict_list(value, tz))
        else:
            # 4. plain numbers (Nord Pool "today"/"tomorrow")
            points.extend(_from_number_list(value, day, tz))
    if points:
        return points
    for key in GENERIC_LIST_KEYS:
        value = attributes.get(key)
        if isinstance(value, list):
            points = _from_dict_list(value, tz)
            if points:
                return points
    return []


def build_hour_offsets(
    points: Iterable[tuple[datetime, float]], now: datetime, divisor: float = 1.0
) -> dict[str, float]:
    """Average points per clock hour and key them by hour offset from the current hour."""
    current_hour_ms = math.floor(now.timestamp() * 1000 / HOUR_MS) * HOUR_MS
    buckets: dict[int, list[float]] = {}
    for start, value in points:
        hour_ms = math.floor(start.timestamp() * 1000 / HOUR_MS) * HOUR_MS
        offset = int((hour_ms - current_hour_ms) // HOUR_MS)
        if offset < 0:
            continue
        buckets.setdefault(offset, []).append(value / divisor)
    return {
        str(offset): round(sum(values) / len(values), 6)
        for offset, values in sorted(buckets.items())
    }


def prices_from_state(
    state_value: Any,
    attributes: Mapping[str, Any],
    now: datetime,
    tz: tzinfo,
) -> dict[str, float] | None:
    """Hour-offset price object from an entity state + attributes (None when no price)."""
    unit = attributes.get("unit_of_measurement") or attributes.get("unit")
    divisor = unit_divisor(unit)
    offsets = build_hour_offsets(extract_price_points(attributes, now, tz), now, divisor)
    current = _number(state_value)
    if "0" not in offsets and current is not None:
        offsets = {"0": round(current / divisor, 6), **offsets}
    return offsets or None


def parse_price_payload(payload: Any) -> dict[str, float]:
    """Validate the ``set_energy_prices`` action payload (Homey JSON: list or object).

    Raises ValueError for an unsupported or empty payload.
    """
    if isinstance(payload, str):
        import json  # noqa: PLC0415 - only needed for string payloads

        try:
            payload = json.loads(payload)
        except ValueError as err:
            raise ValueError(f"Invalid JSON format: {err}") from err
    prices: dict[str, float] = {}
    if isinstance(payload, list):
        for index, value in enumerate(payload):
            number = _number(value) if not isinstance(value, str) else None
            if number is not None:
                prices[str(index)] = number
    elif isinstance(payload, Mapping):
        for key, value in payload.items():
            number = _number(value)
            if number is not None:
                prices[str(key)] = number
    else:
        raise ValueError('Prices must be a list [0.11, 0.10, ...] or an object {"0": 0.11, ...}')
    if not prices:
        raise ValueError("Prices must contain at least one hour:price entry")
    return prices
