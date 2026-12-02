"""Parity: lib/tuya/adaptive/energy-price-optimizer.ts -> core/adaptive/price_optimizer.py.

The fixtures were generated in a UTC process, so the parity run uses ``tz=UTC``; FIX #2 (local
hour for the hourly cost) is asserted separately with Europe/Amsterdam.
"""

from __future__ import annotations

from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.adaptive.price_optimizer import EnergyPriceOptimizer

from ._ahelpers import assert_matches, iso_ms, load_fixture, run_steps

CASES = load_fixture("energy_price_optimizer")["cases"]
HOUR = 3_600_000


def _block(result: Any) -> Any:
    if result is None:
        return None
    return {
        **result,
        "startTime": iso_ms(result["startTime"]),
        "endTime": iso_ms(result["endTime"]),
    }


def _call(opt: EnergyPriceOptimizer, name: str, args: list[Any], now: Any) -> Any:
    n = now
    simple = {
        "setFinancialComponents": lambda: opt.set_financial_components(args[0]),
        "setPriceMode": lambda: opt.set_price_mode(args[0]),
        "getCurrentPrice": lambda: opt.get_current_price(args[0]),
        "getAveragePrice": lambda: opt.get_average_price(args[0], args[1]),
        "getEffectivePrice": lambda: opt.get_effective_price(*args, now_ms=n),
        "getActiveThresholds": lambda: opt.get_active_thresholds(args[0] if args else n),
        "calculateAction": lambda: opt.calculate_action(args[0], args[1], now_ms=n),
        "getPriceStatistics": lambda: opt.get_price_statistics(*args, now_ms=n),
        "calculatePriceTrend": lambda: opt.calculate_price_trend(args[0], now_ms=n),
        "isLocalMinimum": lambda: opt.is_local_minimum(args[0], now_ms=n),
        "isLocalMaximum": lambda: opt.is_local_maximum(args[0], now_ms=n),
        "getDeviationFromAverage": lambda: opt.get_deviation_from_average(*args),
        "calculateCurrentCost": lambda: opt.calculate_current_cost(args[0], now_ms=n),
        "findCheapestBlock": lambda: _block(opt.find_cheapest_block(args[0])),
        "findMostExpensiveBlock": lambda: _block(opt.find_most_expensive_block(args[0])),
        "getState": opt.get_state,
        "setThresholdMode": lambda: opt.set_threshold_mode(args[0]),
        "getThresholdMode": opt.get_threshold_mode,
        "setExternalPrices": lambda: opt.set_external_prices(*args, now_ms=n),
        "getPriceData": opt.get_price_data,
        "setThermalCapacity": lambda: opt.set_thermal_capacity(args[0]),
        "getThermalCapacity": opt.get_thermal_capacity,
        "setMaxPreHeatOffset": lambda: opt.set_max_pre_heat_offset(args[0]),
        "accumulateCost": lambda: opt.accumulate_cost(args[0], now_ms=n),
        "accumulateHourlyCost": lambda: opt.accumulate_hourly_cost(args[0], now_ms=n),
        "getAccumulatedDailyCost": opt.get_accumulated_daily_cost,
        "getAccumulatedHourlyCost": opt.get_accumulated_hourly_cost,
        "calculateDailyCost": lambda: opt.calculate_daily_cost(*args, now_ms=n),
        "resetDailyCost": opt.reset_daily_cost,
        "getFinancialComponents": opt.get_financial_components,
        "restoreState": lambda: opt.restore_state(args[0], now_ms=n),
        "getPriceMode": opt.get_price_mode,
        "destroy": opt.destroy,
        "setThresholds": lambda: opt.set_thresholds(args[0]),
    }
    if name not in simple:
        raise AssertionError(f"unknown call {name}")
    return simple[name]()


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_energy_price_optimizer(case: dict[str, Any]) -> None:
    inp = case["input"]
    opt = EnergyPriceOptimizer(inp["config"], now_ms=inp["construct_at"], tz=UTC)
    steps = run_steps(opt, inp["steps"], _call)
    assert_matches(steps, case["output"]["steps"])


def test_fix2_hourly_cost_uses_local_hour() -> None:
    """FIX #2: currentHour (and the hour boundary) follow the configured timezone."""
    t = 1_768_202_400_000  # 2026-01-12 07:20 UTC = 08:20 Amsterdam
    opt = EnergyPriceOptimizer(None, now_ms=t, tz=ZoneInfo("Europe/Amsterdam"))
    assert opt.get_state()["currentHour"] == 8
    opt.set_external_prices({str(i): 0.1 for i in range(6)}, now_ms=t)
    opt.accumulate_hourly_cost(10.0, now_ms=t)
    assert opt.accumulate_hourly_cost(11.0, now_ms=t + 10 * 60_000) == pytest.approx(0.1)
    # Crossing into the next local hour resets the accumulator
    assert opt.accumulate_hourly_cost(11.5, now_ms=t + HOUR) == 0
    assert opt.get_state()["currentHour"] == 9


def test_fix2_restore_compares_local_hour() -> None:
    t = 1_768_202_400_000
    opt = EnergyPriceOptimizer(None, now_ms=t, tz=ZoneInfo("Europe/Amsterdam"))
    opt.restore_state(
        {
            "priceData": [],
            "lastFetch": 0,
            "accumulatedHourlyCost": 0.4,
            "hourStartEnergy": 9,
            "currentHour": 8,
        },
        now_ms=t,
    )
    assert opt.get_accumulated_hourly_cost() == 0.4
    opt.restore_state(
        {
            "priceData": [],
            "lastFetch": 0,
            "accumulatedHourlyCost": 0.4,
            "hourStartEnergy": 9,
            "currentHour": 7,
        },
        now_ms=t,
    )
    assert opt.get_accumulated_hourly_cost() == 0
