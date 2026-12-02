"""Unit tests for core/adaptive/price_optimizer.py (from test/unit/energy-price-auto-thresholds,
energy-price-negative and energy-price-blocks tests)."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.price_optimizer import EnergyPriceOptimizer

HOUR = 3_600_000
CONFIG = {
    "thresholds": {"veryLow": 0.04, "low": 0.06, "normal": 0.1, "high": 0.12},
    "lookAheadHours": 4,
    "maxPreHeatOffset": 1.5,
    "maxReduceOffset": -1,
}


def _ms(*args: int) -> int:
    return int(datetime(*args, tzinfo=UTC).timestamp() * 1000)


def _iso(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _offsets(prices: list[float]) -> dict[str, float]:
    return {str(i): p for i, p in enumerate(prices)}


def _optimizer(now: float) -> EnergyPriceOptimizer:
    return EnergyPriceOptimizer(json.loads(json.dumps(CONFIG)), now_ms=now)


# ---------------------------------------------------------------- auto thresholds
AUTO_PRICES = [
    0.1928, 0.18755, 0.17548, 0.17175, 0.1689, 0.17763, 0.21203, 0.2437,
    0.25893, 0.2199, 0.19585, 0.15, 0.1062, 0.08715, 0.09093, 0.1214,
    0.173, 0.22908, 0.25123, 0.24218, 0.2142, 0.2107, 0.20493, 0.19445,
]  # fmt: skip
RECEIVED_AT = _ms(2026, 10, 14, 22, 0, 2)
DAY_START = _ms(2026, 10, 14, 22, 0, 0)


def _at_local_hour(hour: int) -> int:
    return DAY_START + hour * HOUR + 30 * 60_000


def _receive_day(opt: EnergyPriceOptimizer) -> None:
    opt.set_external_prices(_offsets(AUTO_PRICES), now_ms=RECEIVED_AT)


def _category(opt: EnergyPriceOptimizer, hour: int) -> str:
    price = opt.get_current_price(_at_local_hour(hour))
    assert price is not None
    return price["category"]  # type: ignore[typeddict-item]


def test_fixed_mode_keeps_2024_thresholds() -> None:
    opt = _optimizer(RECEIVED_AT)
    _receive_day(opt)
    assert opt.get_threshold_mode() == "fixed"
    assert _category(opt, 13) == "normal"
    assert sum(1 for h in range(24) if _category(opt, h) == "very_high") == 21


def test_auto_mode_uses_percentiles() -> None:
    opt = _optimizer(RECEIVED_AT)
    opt.set_threshold_mode("auto")
    _receive_day(opt)
    active = opt.get_active_thresholds(_at_local_hour(13))
    assert active["source"] == "auto"
    assert active["sampleSize"] == 23
    assert active["thresholds"]["veryLow"] == pytest.approx(0.10924)
    assert _category(opt, 13) == "very_low"
    assert _category(opt, 8) == "very_high"
    assert {_category(opt, h) for h in range(24)} == {
        "very_low",
        "low",
        "normal",
        "high",
        "very_high",
    }
    opt.set_threshold_mode("fixed")
    assert _category(opt, 13) == "normal"


def test_auto_mode_fallback_and_flat() -> None:
    opt = _optimizer(RECEIVED_AT)
    opt.set_threshold_mode("auto")
    opt.set_external_prices(_offsets(AUTO_PRICES[:6]), now_ms=RECEIVED_AT)
    active = opt.get_active_thresholds(_at_local_hour(2))
    assert (active["source"], active["sampleSize"], active["thresholds"]["high"]) == (
        "fallback",
        6,
        0.12,
    )

    flat = _optimizer(RECEIVED_AT)
    flat.set_threshold_mode("auto")
    flat.set_external_prices(
        _offsets([0.1 + (h % 3) * 0.005 for h in range(24)]), now_ms=RECEIVED_AT
    )
    assert flat.get_active_thresholds(_at_local_hour(12))["source"] == "flat"
    assert all(_category(flat, h) == "normal" for h in range(24))


def test_ended_hours_survive_a_restart() -> None:
    opt = _optimizer(RECEIVED_AT)
    opt.set_threshold_mode("auto")
    _receive_day(opt)
    noon = DAY_START + 12 * HOUR + 2000
    opt.set_external_prices(_offsets(AUTO_PRICES[12:]), now_ms=noon)
    assert len(opt.get_price_data()) == 12
    assert opt.get_active_thresholds(_at_local_hour(12))["sampleSize"] == 24
    state = json.loads(json.dumps(opt.get_state()))
    assert len(state["recentPrices"]) == 12
    restored = _optimizer(noon)
    restored.set_threshold_mode("auto")
    restored.restore_state(state, now_ms=noon)
    assert restored.get_active_thresholds(_at_local_hour(12))["sampleSize"] == 24
    assert _category(restored, 13) == "very_low"

    old_state = {k: v for k, v in state.items() if k != "recentPrices"}
    legacy = _optimizer(noon)
    legacy.restore_state(old_state, now_ms=noon)
    assert legacy.get_state()["recentPrices"] == []


def test_average_category_uses_raw_price() -> None:
    opt = _optimizer(RECEIVED_AT)
    opt.set_financial_components({"storageFee": 0.0182, "energyTax": 0.11085, "vatPercentage": 21})
    opt.set_price_mode("all_in")
    _receive_day(opt)
    avg = opt.get_average_price(_at_local_hour(12), 4)
    assert avg is not None
    assert avg["category"] == "high"  # type: ignore[typeddict-item]
    assert avg["price"] > 0.25


# ---------------------------------------------------------------- negative prices
NEG_RECEIVED_AT = _ms(2026, 10, 25, 0, 0, 2)
PRICES_UTC = [
    -0.0018, -0.00293, -0.00165, -0.00095, -0.0016, -0.0012, 0.00013, -0.00025,
    -0.0016, -0.0028, -0.0031, -0.00385, -0.0045, -0.00158, 0.00155, 0.0178,
    0.088, 0.13405, 0.1082, 0.0886, 0.07513, 0.05348, 0.03318,
]  # fmt: skip


def test_negative_prices_are_kept() -> None:
    opt = _optimizer(NEG_RECEIVED_AT)
    opt.set_external_prices(_offsets(PRICES_UTC), now_ms=NEG_RECEIVED_AT)
    data = opt.get_price_data()
    assert len(data) == 23
    assert sum(1 for p in data if p["price"] < 0) == 13
    block = opt.find_cheapest_block(4)
    assert block is not None
    assert (_iso(block["startTime"]), _iso(block["endTime"])) == (
        "2026-10-25T09:00:00Z",
        "2026-10-25T13:00:00Z",
    )
    assert block["avgPrice"] < 0


def test_restored_prices_keep_clock_times() -> None:
    restart = _ms(2026, 10, 25, 9, 30)
    opt = _optimizer(restart)
    opt.set_external_prices(_offsets(PRICES_UTC), NEG_RECEIVED_AT, now_ms=restart)
    data = opt.get_price_data()
    assert _iso(data[0]["timestamp"]) == "2026-10-25T09:00:00Z"
    assert len(data) == 14
    current = opt.get_current_price(restart)
    assert current is not None and current["price"] == -0.0028
    cheapest = opt.find_cheapest_block(4)
    expensive = opt.find_most_expensive_block(2)
    assert cheapest is not None and _iso(cheapest["startTime"]) == "2026-10-25T09:00:00Z"
    assert expensive is not None and _iso(expensive["startTime"]) == "2026-10-25T17:00:00Z"


def test_out_of_range_prices_are_skipped() -> None:
    opt = _optimizer(NEG_RECEIVED_AT)
    opt.set_external_prices({"0": -2, "1": 10, "2": 0.1, "3": -0.5}, now_ms=NEG_RECEIVED_AT)
    assert [p["price"] for p in opt.get_price_data()] == [0.1, -0.5]
    with pytest.raises(ValueError, match="No valid price entries"):
        opt.set_external_prices({"0": 9}, now_ms=NEG_RECEIVED_AT)
    with pytest.raises(ValueError, match="at least one price entry"):
        opt.set_external_prices({}, now_ms=NEG_RECEIVED_AT)
    with pytest.raises(ValueError, match="must be an object"):
        opt.set_external_prices(None, now_ms=NEG_RECEIVED_AT)


def test_deviation_from_average_is_finite_around_zero() -> None:
    opt = _optimizer(NEG_RECEIVED_AT)
    opt.set_external_prices(_offsets(PRICES_UTC), now_ms=NEG_RECEIVED_AT)
    at = _ms(2026, 10, 25, 12, 30)
    deviation = opt.get_deviation_from_average(at, 6)
    assert deviation is not None
    assert deviation["current"] < deviation["average"]
    assert deviation["deviationPercent"] < 0
    flat = _optimizer(NEG_RECEIVED_AT)
    flat.set_external_prices(_offsets([0.002, -0.002] * 3), now_ms=NEG_RECEIVED_AT)
    d0 = flat.get_deviation_from_average(NEG_RECEIVED_AT, 6)
    assert d0 is not None
    assert abs(d0["average"]) < 1e-12
    assert d0["deviationPercent"] == pytest.approx(40, abs=1e-6)
    assert flat.get_deviation_from_average(NEG_RECEIVED_AT + 10 * HOUR, 6) is None


# ---------------------------------------------------------------- blocks with gaps
def _market(now: float) -> EnergyPriceOptimizer:
    opt = _optimizer(now)
    opt.set_price_mode("market")
    return opt


def _offset_of(opt: EnergyPriceOptimizer, ms: float) -> int:
    return round((ms - opt.get_price_data()[0]["timestamp"]) / HOUR)


@pytest.mark.parametrize(
    ("prices", "hours", "cheapest", "start_offset", "avg"),
    [
        (
            {
                "0": 0.10,
                "1": 0.01,
                "8": 0.01,
                "16": 0.01,
                "17": 0.01,
                "18": 0.2,
                "19": 0.2,
                "20": 0.2,
            },
            4,
            True,
            16,
            0.105,
        ),
        ({"0": 0.5, "1": 0.05, "2": 0.05, "5": 0.5, "9": 0.3, "10": 0.3}, 2, False, 9, 0.3),
    ],
)
def test_blocks_never_bridge_gaps(
    prices: dict[str, float], hours: int, cheapest: bool, start_offset: int, avg: float
) -> None:
    now = _ms(2026, 1, 12, 7, 20)
    opt = _market(now)
    opt.set_external_prices(prices, now_ms=now)
    block: Any = (
        opt.find_cheapest_block(hours) if cheapest else opt.find_most_expensive_block(hours)
    )
    assert block is not None
    assert _offset_of(opt, block["startTime"]) == start_offset
    assert block["endTime"] - block["startTime"] == hours * HOUR
    assert block["avgPrice"] == pytest.approx(avg)


def test_duplicate_hours_and_gaps_give_no_block() -> None:
    now = _ms(2026, 1, 12, 7, 20)
    opt = _market(now)
    opt.set_external_prices({"0": 0.01, "1": 0.01, "01": 0.01, "3": 0.01}, now_ms=now)
    assert opt.find_cheapest_block(4) is None
    assert opt.find_most_expensive_block(4) is None
    gaps = _market(now)
    gaps.set_external_prices({"0": 0.1, "2": 0.05, "4": 0.2, "6": 0.01}, now_ms=now)
    assert gaps.find_cheapest_block(2) is None
    assert gaps.find_cheapest_block(1) is not None


def test_array_input_and_contiguous_block() -> None:
    now = _ms(2026, 1, 12, 7, 20)
    opt = _market(now)
    opt.set_external_prices([0.20, 0.15, 0.05, 0.04, 0.06, 0.03, 0.25], now_ms=now)
    block = opt.find_cheapest_block(4)
    assert block is not None
    assert _offset_of(opt, block["startTime"]) == 2
