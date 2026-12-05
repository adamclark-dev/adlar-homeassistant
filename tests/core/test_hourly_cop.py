"""Tests of the energy-weighted hourly COP that feeds SCOP (core/cop/hourly_cop.py, 0.9.1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.adlar_heatpump.core.cop.hourly_cop import (
    HOUR_MS,
    HourlyCopAccumulator,
    migrate_history,
)
from custom_components.adlar_heatpump.core.cop.scop import SCOPCalculator

# 2026-01-05 10:00 UTC (heating season)
T0 = datetime(2026, 1, 5, 10, 0, tzinfo=UTC).timestamp() * 1000
SEC = 1000
MIN = 60 * SEC


def _cycling_hour(acc: HourlyCopAccumulator) -> list[float]:
    """Three 15-min compressor runs: COP 1.5 in the first minute, then 4.0 (30 s results)."""
    sampled_first: list[float] = []
    for start in (0, 20 * MIN, 40 * MIN):
        for step in range(30):  # 15 min of results every 30 s
            t = T0 + start + step * 30 * SEC
            cop = 1.5 if step < 2 else 4.0
            power = 1500.0 if step < 2 else 1000.0
            assert acc.add(t, cop, power, "direct_thermal", 3.0, 0.5, "high") is None
            if step == 0:
                sampled_first.append(cop)
    return sampled_first


def test_cycling_compressor_gives_energy_weighted_cop() -> None:
    """A cycling compressor: the hour's COP is heat / electricity, not a start-up sample."""
    acc = HourlyCopAccumulator()
    first = _cycling_hour(acc)
    assert first == [1.5, 1.5, 1.5]  # what the old "first result per hour" sampling saw

    measurement = acc.flush(T0 + HOUR_MS)
    assert measurement is not None
    # per run: 1 min at 1500 W COP 1.5 + 14 min at 1000 W COP 4.0 (the first result of each
    # run counts for one 30 s interval, the gap since the previous run is not credited)
    heat = 1.5 * 1500 * 1 + 4.0 * 1000 * 14
    electricity = 1500 * 1 + 1000 * 14
    assert measurement["cop"] == pytest.approx(heat / electricity)
    assert measurement["cop"] > 3.7  # the old sampling recorded 1.5
    assert measurement["timestamp"] == T0
    assert measurement["method"] == "direct_thermal"
    assert measurement["ambientTemperature"] == pytest.approx(3.0)
    assert measurement["runningMinutes"] == pytest.approx(45)
    assert measurement["electricityKwh"] == pytest.approx(electricity * 3 / 60 / 1000)
    # the accumulator starts afresh
    assert acc.hour_start is None
    assert acc.flush(T0 + 2 * HOUR_MS) is None


def test_hour_closes_on_the_next_result() -> None:
    """The first result of a later hour returns the previous hour's measurement."""
    acc = HourlyCopAccumulator()
    _cycling_hour(acc)
    done = acc.add(T0 + HOUR_MS + 5 * MIN, 3.0, 1000.0, "direct_thermal", 2.0, 0.5)
    assert done is not None and done["timestamp"] == T0
    assert acc.hour_start == T0 + HOUR_MS


def test_short_run_below_threshold_is_dropped() -> None:
    """Less than 0.05 kWh in an hour (a short start) adds no SCOP hour."""
    acc = HourlyCopAccumulator()
    for step in range(4):  # 2 min at 1000 W = 0.033 kWh
        acc.add(T0 + step * 30 * SEC, 2.0, 1000.0, "direct_thermal", 5.0, 0.5)
    assert acc.flush(T0 + HOUR_MS) is None

    acc = HourlyCopAccumulator()
    for step in range(8):  # 4 min at 1000 W = 0.067 kWh
        acc.add(T0 + step * 30 * SEC, 2.0, 1000.0, "direct_thermal", 5.0, 0.5)
    assert acc.flush(T0 + HOUR_MS) is not None


def test_without_power_needs_ten_minutes_and_is_time_weighted() -> None:
    """Without electrical power the COP is time weighted and needs 10 min of running."""
    acc = HourlyCopAccumulator()
    for step in range(18):  # 9 min
        acc.add(T0 + step * 30 * SEC, 3.0, None, "carnot_estimation", 5.0, 0.5)
    assert acc.flush(T0 + HOUR_MS) is None

    acc = HourlyCopAccumulator()
    for step in range(24):  # 12 min: 6 at 2.0, 6 at 4.0
        acc.add(T0 + step * 30 * SEC, 2.0 if step < 12 else 4.0, None, "carnot_estimation", 5, 0.5)
    measurement = acc.flush(T0 + HOUR_MS)
    assert measurement is not None
    assert measurement["cop"] == pytest.approx(3.0)
    assert measurement["method"] == "carnot_estimation"


def test_gaps_are_capped() -> None:
    """A long gap between results counts as one COP interval, not the whole gap."""
    acc = HourlyCopAccumulator()
    acc.add(T0, 2.0, 1000.0, "direct_thermal", 5.0, 0.5)
    acc.add(T0 + 90 * SEC, 2.0, 1000.0, "direct_thermal", 5.0, 0.5)  # 90 s: counted
    acc.add(T0 + 30 * MIN, 2.0, 1000.0, "direct_thermal", 5.0, 0.5)  # gap: 30 s
    assert acc.running_ms == pytest.approx(30 * SEC + 90 * SEC + 30 * SEC)


def test_round_trip_and_scop_input() -> None:
    """The open hour survives to_dict / from_dict; its measurement feeds SCOPCalculator."""
    acc = HourlyCopAccumulator()
    _cycling_hour(acc)
    restored = HourlyCopAccumulator.from_dict(acc.to_dict())
    assert restored == acc
    assert HourlyCopAccumulator.from_dict({"hour_start": "x"}) == HourlyCopAccumulator()
    assert HourlyCopAccumulator.from_dict(None) == HourlyCopAccumulator()

    measurement = restored.flush(T0 + HOUR_MS)
    assert measurement is not None
    scop = SCOPCalculator(T0)
    scop.add_cop_measurement(measurement, T0 + HOUR_MS)
    summary = scop.get_seasonal_summary()
    assert summary["totalHours"] == 1
    assert summary["daysWithData"] == 1


def test_migrate_history_drops_scop_keeps_rolling() -> None:
    """v1 -> v2 drops the SCOP history once; the rolling COP stays."""
    old = {
        "rolling_cop": {"dataPoints": [1, 2]},
        "scop": {"dailyData": [["2026-01-01", {}]], "currentSeasonStart": 2025},
        "last_rolling_sample": 5.0,
        "last_scop_sample": 7.0,
    }
    empty_ledger = {"buckets": [], "heat_produced_kwh": 0.0}  # v3 (0.11.0)
    assert migrate_history(1, old) == {
        "rolling_cop": {"dataPoints": [1, 2]},
        "last_rolling_sample": 5.0,
        "ledger": empty_ledger,
    }
    current = {"rolling_cop": {}, "scop": {"dailyData": []}, "ledger": {"buckets": []}}
    assert migrate_history(3, current) == current
    assert migrate_history(2, {"scop": {}}) == {"scop": {}, "ledger": empty_ledger}
    assert migrate_history(1, None) == {"ledger": empty_ledger}
