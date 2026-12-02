"""Tests of the price entity adapter (pure)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.smart.price_source import (
    build_hour_offsets,
    parse_price_payload,
    prices_from_state,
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
