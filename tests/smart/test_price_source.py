"""Tests of the price entity adapter (pure)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.smart.price_source import (
    build_hour_offsets,
    hourly_prices_from_state,
    merge_price_slots,
    octopus_base,
    octopus_rate_entity_ids,
    parse_price_payload,
    price_slots,
    price_slots_from_state,
    prices_from_state,
    rejected_price_entity,
    unit_divisor,
)

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 1, 15, 10, 20, tzinfo=UTC)  # 11:20 local


def _local(hour: int, minute: int = 0, day: int = 15) -> datetime:
    return datetime(2026, 1, day, hour, minute, tzinfo=TZ)


def test_nordpool_raw_hourly() -> None:
    """Nord Pool raw_today/raw_tomorrow become offsets from the current hour."""
    attrs = {
        "unit_of_measurement": "EUR/kWh",
        "raw_today": [
            {"start": _local(h), "end": _local(h) + timedelta(hours=1), "value": 0.1 + h / 100}
            for h in range(24)
        ],
        "raw_tomorrow": [
            {"start": _local(h, day=16).isoformat(), "value": 0.05} for h in range(24)
        ],
    }
    prices = prices_from_state("0.21", attrs, NOW, TZ)
    assert prices is not None
    # 11:00 local is the current hour: offset 0
    assert prices["0"] == pytest.approx(0.21)
    assert prices["12"] == pytest.approx(0.33)  # 23:00 today
    assert prices["13"] == pytest.approx(0.05)  # 00:00 tomorrow
    assert "-1" not in prices
    assert len(prices) == 13 + 24


def test_nordpool_quarter_hours_are_averaged() -> None:
    """15-minute prices are averaged per clock hour."""
    attrs = {
        "raw_today": [
            {"start": _local(11, m), "value": v}
            for m, v in ((0, 0.1), (15, 0.2), (30, 0.3), (45, 0.4))
        ]
    }
    assert prices_from_state(None, attrs, NOW, TZ) == {"0": pytest.approx(0.25)}


def test_entsoe_format_and_mwh_unit() -> None:
    """ENTSO-e prices_today with a per-MWh unit is converted to per kWh."""
    attrs = {
        "unit_of_measurement": "EUR/MWh",
        "prices_today": [
            {"time": _local(11).isoformat(), "price": 100.0},
            {"time": _local(12).isoformat(), "price": 200.0},
        ],
    }
    assert prices_from_state("100", attrs, NOW, TZ) == {"0": 0.1, "1": 0.2}


def test_tibber_like_and_cents() -> None:
    """Tibber-like today lists with startsAt/total; cents are divided by 100."""
    attrs = {
        "unit_of_measurement": "ct/kWh",
        "today": [
            {"startsAt": "2026-01-15T11:00:00+01:00", "total": 25.0},
            {"startsAt": "2026-01-15T12:00:00+01:00", "total": 30.0},
        ],
    }
    assert prices_from_state(None, attrs, NOW, TZ) == {"0": 0.25, "1": 0.3}


def test_number_lists_and_generic_prices() -> None:
    """Plain number lists span the local day; generic lists use start/value keys."""
    attrs = {"today": [0.1] * 11 + [0.3] + [0.2] * 12}
    prices = prices_from_state(None, attrs, NOW, TZ)
    assert prices is not None and prices["0"] == 0.3 and prices["1"] == 0.2
    generic = {"prices": [{"start_time": "2026-01-15T10:00:00Z", "price": "0.12"}]}
    assert prices_from_state(None, generic, NOW, TZ) == {"0": 0.12}


def test_state_fallback_and_empty() -> None:
    """Without attributes the state is the current price; nothing usable gives None."""
    assert prices_from_state("0.3", {}, NOW, TZ) == {"0": 0.3}
    assert prices_from_state("unknown", {}, NOW, TZ) is None


def test_unit_divisor() -> None:
    """Unit handling."""
    assert unit_divisor("EUR/kWh") == 1
    assert unit_divisor("EUR/MWh") == 1000
    assert unit_divisor("c/kWh") == 100
    assert unit_divisor(None) == 1


def test_build_hour_offsets_drops_past() -> None:
    """Ended hours are dropped."""
    points = [(NOW - timedelta(hours=2), 0.1), (NOW, 0.2)]
    assert build_hour_offsets(points, NOW) == {"0": 0.2}


def test_parse_price_payload() -> None:
    """Homey JSON formats: list, object or JSON string."""
    assert parse_price_payload([0.1, 0.2]) == {"0": 0.1, "1": 0.2}
    assert parse_price_payload({"0": 0.1, "3": "0.2"}) == {"0": 0.1, "3": 0.2}
    assert parse_price_payload("[0.1]") == {"0": 0.1}
    with pytest.raises(ValueError):
        parse_price_payload([])
    with pytest.raises(ValueError):
        parse_price_payload("{nope")
    with pytest.raises(ValueError):
        parse_price_payload(5)


# ------------------------------------------------------------------ Octopus Energy

LONDON = ZoneInfo("Europe/London")
OCTOPUS_NOW = datetime(2026, 12, 3, 10, 40, tzinfo=UTC)  # 10:40 GMT
BASE = "octopus_energy_electricity_21l1234567_1900001234567"


def _rates(day: int, values: list[float], *, iso: bool = False) -> list[dict]:
    """30-minute Octopus slots from local midnight."""
    start = datetime(2026, 12, day, tzinfo=LONDON)
    slots = []
    for index, value in enumerate(values):
        slot_start = start + timedelta(minutes=30 * index)
        slot_end = slot_start + timedelta(minutes=30)
        slots.append(
            {
                "start": slot_start.isoformat() if iso else slot_start,
                "end": slot_end.isoformat() if iso else slot_end,
                "value_inc_vat": value,
                "is_capped": False,
            }
        )
    return slots


def test_octopus_entity_ids() -> None:
    """Known suffixes are stripped; other entities are not Octopus rate entities."""
    assert octopus_base(f"sensor.{BASE}_current_rate") == BASE
    assert octopus_base(f"event.{BASE}_next_day_rates") == BASE
    assert octopus_base("sensor.octopus_energy_gas_x_y_current_rate") is None
    assert octopus_base("sensor.electricity_price") is None
    assert octopus_rate_entity_ids(BASE) == (
        f"event.{BASE}_current_day_rates",
        f"event.{BASE}_next_day_rates",
    )


def test_octopus_export_and_gas_rejected() -> None:
    """Export (id or attribute) and gas entities cannot be an import price."""
    export = "sensor.octopus_energy_electricity_21l1234567_1900009999999_export_current_rate"
    assert rejected_price_entity(export, {}) == "export"
    assert rejected_price_entity(f"sensor.{BASE}_current_rate", {"is_export": True}) == "export"
    assert rejected_price_entity("sensor.octopus_energy_gas_x_y_current_rate", {}) == "gas"
    assert rejected_price_entity(f"sensor.{BASE}_current_rate", {"is_export": False}) is None
    assert rejected_price_entity("sensor.grid_export_price", {}) is None


@pytest.mark.parametrize("iso", [False, True])
def test_octopus_current_and_next_day_half_hours(iso: bool) -> None:
    """Half hours are averaged per hour; today and tomorrow are merged; ended hours dropped."""
    today = [0.20, 0.30] * 24  # each hour averages 0.25
    today[20:22] = [0.10, 0.12]  # 10:00 and 10:30 -> 0.11
    tomorrow = [-0.02, 0.0] + [0.15] * 46  # negative prices are valid
    rate_attributes = [
        {"rates": _rates(3, today, iso=iso)},
        {"rates": _rates(4, tomorrow, iso=iso)},
    ]
    prices = prices_from_state(
        "0.10", {"unit_of_measurement": "GBP/kWh"}, OCTOPUS_NOW, LONDON, rate_attributes
    )
    assert prices is not None
    assert prices["0"] == pytest.approx(0.11)  # current hour from the rates, not the state
    assert prices["1"] == pytest.approx(0.25)
    assert prices["14"] == pytest.approx(-0.01)  # 00:00 tomorrow
    assert prices["15"] == pytest.approx(0.15)
    assert "-1" not in prices
    assert len(prices) == 14 + 24

    # the hourly map keeps today's ended hours (for the cheap hours of today)
    hourly = hourly_prices_from_state(None, {}, OCTOPUS_NOW, LONDON, rate_attributes)
    assert hourly[datetime(2026, 12, 3, 0, tzinfo=UTC)] == pytest.approx(0.25)
    assert len(hourly) == 48


def test_octopus_current_rate_state_fallback() -> None:
    """Without rate events the current rate sensor's state is the current price."""
    prices = prices_from_state("0.2451", {"unit_of_measurement": "GBP/kWh"}, OCTOPUS_NOW, LONDON)
    assert prices == {"0": 0.2451}


def test_own_rates_attribute() -> None:
    """A selected entity with its own rates attribute (e.g. a day-rates event) is read."""
    attrs = {"rates": _rates(3, [0.2] * 48, iso=True)}
    prices = prices_from_state(None, attrs, OCTOPUS_NOW, LONDON)
    assert prices is not None and prices["0"] == pytest.approx(0.2) and len(prices) == 14


def _intelligent_go_day() -> list[float]:
    """Octopus Intelligent Go: 0.066 from 00:00-05:30 and 23:30-24:00, else 0.364 (GBP/kWh)."""
    return [0.066 if index < 11 or index == 47 else 0.364 for index in range(48)]


def test_price_slots_keep_octopus_half_hours() -> None:
    """30-minute Octopus rates stay 30-minute slots (no hourly averaging)."""
    rate_attributes = [
        {"rates": _rates(3, _intelligent_go_day(), iso=True)},
        {"rates": _rates(4, _intelligent_go_day())},
    ]
    slots = price_slots_from_state(None, {}, OCTOPUS_NOW, LONDON, rate_attributes)
    assert len(slots) == 96
    assert all(end - start == timedelta(minutes=30) for start, end, _ in slots)
    assert slots == sorted(slots)
    assert all(start.tzinfo is UTC for start, _, _ in slots)
    by_start = {start: price for start, _, price in slots}
    assert by_start[datetime(2026, 12, 3, 5, 0, tzinfo=UTC)] == pytest.approx(0.066)
    assert by_start[datetime(2026, 12, 3, 5, 30, tzinfo=UTC)] == pytest.approx(0.364)
    assert by_start[datetime(2026, 12, 3, 23, 0, tzinfo=UTC)] == pytest.approx(0.364)
    assert by_start[datetime(2026, 12, 3, 23, 30, tzinfo=UTC)] == pytest.approx(0.066)
    assert slots[-1][1] == datetime(2026, 12, 5, 0, 0, tzinfo=UTC)
    # the hourly map still averages 23:00 (0.364 + 0.066) / 2
    hourly = hourly_prices_from_state(None, {}, OCTOPUS_NOW, LONDON, rate_attributes)
    assert hourly[datetime(2026, 12, 3, 23, tzinfo=UTC)] == pytest.approx(0.215)


def test_price_slots_hourly_source_and_units() -> None:
    """Hourly sources give one-hour slots; MWh prices are converted like the hourly map."""
    attrs = {
        "unit_of_measurement": "EUR/MWh",
        "prices_today": [
            {"time": _local(hour).isoformat(), "price": 100 + hour} for hour in range(24)
        ],
    }
    slots = price_slots_from_state(None, attrs, NOW, TZ)
    assert len(slots) == 24
    assert all(end - start == timedelta(hours=1) for start, end, _ in slots)
    assert slots[0] == (
        _local(0).astimezone(UTC),
        _local(1).astimezone(UTC),
        pytest.approx(0.1),
    )
    assert slots[-1][2] == pytest.approx(0.123)


def test_price_slots_quarter_hours_and_gaps() -> None:
    """15-minute slots stay 15 minutes; a gap is capped at one hour; duplicates averaged."""
    start = _local(0).astimezone(UTC)
    points = [
        (start, 0.1),
        (start, 0.3),
        (start + timedelta(minutes=15), 0.4),
        (start + timedelta(hours=5), 0.5),
    ]
    slots = price_slots(points, divisor=1.0)
    assert slots == [
        (start, start + timedelta(minutes=15), pytest.approx(0.2)),
        (start + timedelta(minutes=15), start + timedelta(minutes=75), 0.4),
        (start + timedelta(hours=5), start + timedelta(hours=6), 0.5),
    ]
    assert price_slots([]) == []


def test_price_slots_current_price_only() -> None:
    """A plain current-price entity yields the current clock hour."""
    slots = price_slots_from_state("0.2451", {}, OCTOPUS_NOW, LONDON)
    assert slots == [
        (
            datetime(2026, 12, 3, 10, tzinfo=UTC),
            datetime(2026, 12, 3, 11, tzinfo=UTC),
            0.2451,
        )
    ]
    assert price_slots_from_state(None, {}, OCTOPUS_NOW, LONDON) == []
    assert price_slots_from_state("unknown", {}, OCTOPUS_NOW, LONDON) == []


def test_price_slots_state_ignored_when_covered() -> None:
    """The state does not override a slot that covers now."""
    attrs = {"rates": _rates(3, [0.2] * 48, iso=True)}
    slots = price_slots_from_state("0.9", attrs, OCTOPUS_NOW, LONDON)
    assert len(slots) == 48
    assert all(price == pytest.approx(0.2) for _, _, price in slots)


def test_merge_price_slots_replaces_overlap_and_trims() -> None:
    """New slots replace overlapping old ones; slots before ``since`` are dropped."""
    t0 = datetime(2026, 12, 3, 0, tzinfo=UTC)
    hour = timedelta(hours=1)
    half = timedelta(minutes=30)
    existing = [(t0, t0 + hour, 0.3), (t0 + hour, t0 + 2 * hour, 0.3)]
    new = [(t0 + hour, t0 + hour + half, 0.1), (t0 + hour + half, t0 + 2 * hour, 0.2)]
    merged = merge_price_slots(existing, new)
    assert merged == [existing[0], *new]
    assert merge_price_slots(merged, [], since=t0 + hour) == new
