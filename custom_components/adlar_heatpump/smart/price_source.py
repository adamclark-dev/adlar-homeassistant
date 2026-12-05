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
3. Tibber-like / generic: ``today`` / ``tomorrow`` or ``prices`` / ``data`` / ``forecast`` /
   ``rates`` = lists of objects with a start key (``start``, ``startsAt``, ``starts_at``,
   ``start_time``, ``time``, ``from``, ``datetime``) and a value key (``value``, ``price``,
   ``total``, ``price_per_kwh``, ``electricity_price``, ``value_inc_vat``).
4. Plain lists of numbers in ``today`` / ``tomorrow`` (Nord Pool style): spread evenly over the
   local day (24 values = hourly, 96 = 15 minutes, 48 = 30 minutes).
5. Fallback: the entity state as the current hour's price.

Octopus Energy (BottlecapDave): the selected ``octopus_energy_electricity_*`` entity (current
rate sensor or a day-rates event) is mapped to its ``event.<base>_current_day_rates`` and
``event.<base>_next_day_rates`` siblings, whose ``rates`` attribute lists 30-minute slots
``{start, end, value_inc_vat}`` in GBP/kWh (the event state is a timestamp, never a price). The
Home Assistant glue resolves the siblings (:mod:`.sources`) and passes their attributes as
``rate_attributes``; the selected entity's state is only used for the current hour. Export and
gas entities are rejected (:func:`rejected_price_entity`).

Sub-hourly prices are averaged per clock hour. Prices are converted to EUR/kWh-like units per kWh:
a ``unit_of_measurement`` (or ``unit``) containing ``MWh`` is divided by 1000, and a unit that
starts with ``c``/``ct``/``¢`` (cents) is divided by 100. Hours that already ended are dropped.

Price slots (0.12.0): :func:`price_slots` keeps the source's native resolution (30-minute
Octopus rates, 15-minute Nord Pool, hourly sources) as ``(start_utc, end_utc, price)`` tuples;
the heating hub classifies cheap / expensive periods from them, so a half-hour cheap window is not
averaged into a whole hour. A slot ends at the next point's start, at most one hour later; the
last slot gets the length of the one before it (one hour when there is a single point).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta, tzinfo
import logging
import math
from typing import Any

_LOGGER = logging.getLogger(__name__)

HOUR_MS = 3_600_000
MAX_SLOT = timedelta(hours=1)

type PriceSlot = tuple[datetime, datetime, float]

START_KEYS = ("start", "startsAt", "starts_at", "start_time", "time", "from", "datetime")
VALUE_KEYS = ("value", "price", "total", "price_per_kwh", "electricity_price", "value_inc_vat")
GENERIC_LIST_KEYS = ("prices", "data", "forecast", "rates")

OCTOPUS_ELECTRICITY_PREFIX = "octopus_energy_electricity_"
OCTOPUS_GAS_PREFIX = "octopus_energy_gas_"
OCTOPUS_SUFFIXES = (
    "_current_rate",
    "_next_rate",
    "_previous_rate",
    "_current_day_rates",
    "_next_day_rates",
    "_previous_day_rates",
)
REJECT_EXPORT = "export"
REJECT_GAS = "gas"


def _object_id(entity_id: str) -> str:
    return entity_id.split(".", 1)[-1]


def octopus_base(entity_id: str) -> str | None:
    """``octopus_energy_electricity_{serial}_{mpan}`` of an Octopus rate entity, else None."""
    object_id = _object_id(entity_id)
    if not object_id.startswith(OCTOPUS_ELECTRICITY_PREFIX):
        return None
    for suffix in OCTOPUS_SUFFIXES:
        if object_id.endswith(suffix):
            return object_id.removesuffix(suffix)
    return None


def octopus_rate_entity_ids(base: str) -> tuple[str, str]:
    """Entity ids of the current-day and next-day rates events of an Octopus meter."""
    return f"event.{base}_current_day_rates", f"event.{base}_next_day_rates"


def rejected_price_entity(entity_id: str, attributes: Mapping[str, Any]) -> str | None:
    """``"export"`` / ``"gas"`` for entities that cannot be an import electricity price."""
    object_id = _object_id(entity_id)
    if object_id.startswith(OCTOPUS_GAS_PREFIX):
        return REJECT_GAS
    if attributes.get("is_export") is True or (
        object_id.startswith("octopus_energy") and "_export_" in object_id
    ):
        return REJECT_EXPORT
    return None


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


def _hour_floor(moment: datetime) -> datetime:
    hour_ms = math.floor(moment.timestamp() * 1000 / HOUR_MS) * HOUR_MS
    return datetime.fromtimestamp(hour_ms / 1000, tz=UTC)


def hourly_prices(
    points: Iterable[tuple[datetime, float]], divisor: float = 1.0
) -> dict[datetime, float]:
    """Average points per clock hour, keyed by the UTC hour start (past hours included)."""
    buckets: dict[datetime, list[float]] = {}
    for start, value in points:
        buckets.setdefault(_hour_floor(start), []).append(value / divisor)
    return {hour: round(sum(values) / len(values), 6) for hour, values in sorted(buckets.items())}


def build_hour_offsets(
    points: Iterable[tuple[datetime, float]], now: datetime, divisor: float = 1.0
) -> dict[str, float]:
    """Average points per clock hour and key them by hour offset from the current hour."""
    current = _hour_floor(now)
    return {
        str(int((hour - current) // timedelta(hours=1))): price
        for hour, price in hourly_prices(points, divisor).items()
        if hour >= current
    }


def collect_price_points(
    attributes: Mapping[str, Any],
    now: datetime,
    tz: tzinfo,
    rate_attributes: Iterable[Mapping[str, Any]] = (),
) -> list[tuple[datetime, float]]:
    """Points of the Octopus rate entities, else of the selected entity's attributes."""
    points: list[tuple[datetime, float]] = []
    for attrs in rate_attributes:
        rates = attrs.get("rates")
        if isinstance(rates, list):
            points.extend(_from_dict_list(rates, tz))
    return points or extract_price_points(attributes, now, tz)


def _divisor(attributes: Mapping[str, Any]) -> float:
    return unit_divisor(attributes.get("unit_of_measurement") or attributes.get("unit"))


def prices_from_state(
    state_value: Any,
    attributes: Mapping[str, Any],
    now: datetime,
    tz: tzinfo,
    rate_attributes: Iterable[Mapping[str, Any]] = (),
) -> dict[str, float] | None:
    """Hour-offset price object from an entity state + attributes (None when no price)."""
    divisor = _divisor(attributes)
    points = collect_price_points(attributes, now, tz, rate_attributes)
    offsets = build_hour_offsets(points, now, divisor)
    current = _number(state_value)
    if "0" not in offsets and current is not None:
        offsets = {"0": round(current / divisor, 6), **offsets}
    return offsets or None


def hourly_prices_from_state(
    state_value: Any,
    attributes: Mapping[str, Any],
    now: datetime,
    tz: tzinfo,
    rate_attributes: Iterable[Mapping[str, Any]] = (),
) -> dict[datetime, float]:
    """Hourly prices keyed by UTC hour start, including the hours of today that ended."""
    divisor = _divisor(attributes)
    prices = hourly_prices(collect_price_points(attributes, now, tz, rate_attributes), divisor)
    current = _number(state_value)
    if current is not None:
        prices.setdefault(_hour_floor(now), round(current / divisor, 6))
    return prices


def price_slots(points: Iterable[tuple[datetime, float]], divisor: float = 1.0) -> list[PriceSlot]:
    """Points as sorted UTC ``(start, end, price)`` slots at their native resolution.

    Points with the same start are averaged. A slot ends at the next start (at most
    :data:`MAX_SLOT` later); the last slot keeps the length of the previous one.
    """
    buckets: dict[datetime, list[float]] = {}
    for start, value in points:
        buckets.setdefault(start.astimezone(UTC), []).append(value / divisor)
    starts = sorted(buckets)
    slots: list[PriceSlot] = []
    length = MAX_SLOT
    for index, start in enumerate(starts):
        if index + 1 < len(starts):
            length = min(starts[index + 1] - start, MAX_SLOT)
        values = buckets[start]
        slots.append((start, start + length, round(sum(values) / len(values), 6)))
    return slots


def merge_price_slots(
    existing: Iterable[PriceSlot], new: Iterable[PriceSlot], since: datetime | None = None
) -> list[PriceSlot]:
    """Merge slots: new ones replace the existing slots they overlap; slots before ``since`` are dropped."""
    added = sorted(new)
    kept = [
        slot
        for slot in existing
        if not any(slot[0] < end and start < slot[1] for start, end, _ in added)
    ]
    merged = sorted([*kept, *added])
    if since is not None:
        merged = [slot for slot in merged if slot[0] >= since]
    return merged


def price_slots_from_state(
    state_value: Any,
    attributes: Mapping[str, Any],
    now: datetime,
    tz: tzinfo,
    rate_attributes: Iterable[Mapping[str, Any]] = (),
) -> list[PriceSlot]:
    """Native-resolution slots of an entity; its state fills the current hour when uncovered.

    A current-price entity without forecast attributes yields one slot: the current clock hour
    (cut off at the next known slot).
    """
    divisor = _divisor(attributes)
    slots = price_slots(collect_price_points(attributes, now, tz, rate_attributes), divisor)
    current = _number(state_value)
    if current is None or any(start <= now < end for start, end, _ in slots):
        return slots
    start = _hour_floor(now)
    end = start + MAX_SLOT
    end = min([end, *(slot_start for slot_start, _, _ in slots if now < slot_start < end)])
    start = max([start, *(e for _, e, _ in slots if start < e <= now)])
    return sorted([*slots, (start, end, round(current / divisor, 6))])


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
