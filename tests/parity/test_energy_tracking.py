"""Parity: lib/tuya/services/energy-tracking-service.ts -> core/energy/energy_tracker.py.

Like the fixture generator, the real price optimizer port accumulates the costs. It runs with
``tz=UTC`` (the Homey process zone) so its ``currentHour`` matches the fixture; hour boundaries
are the same instants for Europe/Amsterdam (FIX #2 only changes the zone of the hour number).
"""

from __future__ import annotations

from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.adaptive.price_optimizer import EnergyPriceOptimizer
from custom_components.adlar_heatpump.core.energy.energy_tracker import EnergyTracker
from custom_components.adlar_heatpump.core.energy.measured_power import InternalPowerReading

from ._bhelpers import assert_matches, cases

CASES = cases("energy_tracking")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_energy_tracking(case: dict[str, Any]) -> None:
    inp = case["input"]
    script = inp["script"]
    start = script[0]["t"]

    optimizer = EnergyPriceOptimizer(
        {
            "thresholds": {"veryLow": 0.04, "low": 0.06, "normal": 0.1, "high": 0.12},
            "maxPreHeatOffset": 1.5,
            "maxReduceOffset": -1,
            "lookAheadHours": 4,
        },
        now_ms=start,
        tz=UTC,
    )
    if inp["prices"]:
        fin = inp["financial"]
        optimizer.set_financial_components(
            {
                "storageFee": fin["storageFee"],
                "energyTax": fin["energyTax"],
                "vatPercentage": fin["vatPercentage"],
            }
        )
        optimizer.set_external_prices(inp["prices"], inp["prices_received_at"], now_ms=start)

    tracker = EnergyTracker.from_dict(
        inp["initial_store"],
        time_zone=ZoneInfo(inp["homey_timezone"]),
        cost_accumulator=optimizer,
        daily_consumption_threshold_kwh=inp["settings"]["daily_consumption_threshold_kwh"],
    )
    tracker.initialize(start)

    internal: InternalPowerReading | None = None
    expected_ticks = case["output"]["ticks"]
    assert len(expected_ticks) == len(script)
    for step, expected in zip(script, expected_ticks, strict=True):
        t = step["t"]
        op = step["op"]
        events: list[dict[str, Any]] = []
        if op == "internal":
            value = step["value"]
            internal = None if value is None else InternalPowerReading(value, t)
        elif op == "external":
            events = tracker.receive_external_power(step["value"], t, internal)
        elif op == "tick":
            events = tracker.tick(t, internal)
        elif op == "connect":
            events = tracker.set_connection_state(step["value"], t, internal)
        elif op == "daily_reset":
            events = tracker.reset_daily(t)

        actual = {
            "t": t,
            "op": op,
            "measurement": tracker.current_measurement,
            "store": {k: tracker.store_value(k) for k in expected["store"]},
            "caps": {k: tracker.capabilities.get(k) for k in expected["caps"]},
            "events": events,
        }
        assert_matches(actual, expected, f"$[t={t},op={op}]")

    expected_state = case["output"]["optimizer_state"]
    state = optimizer.get_state()
    for key in ("accumulatedDailyCost", "accumulatedHourlyCost", "hourStartEnergy", "currentHour"):
        assert_matches(state[key], expected_state[key], f"optimizer_state.{key}")


def test_energy_tracker_round_trip() -> None:
    tracker = EnergyTracker(time_zone=ZoneInfo("Europe/Amsterdam"))
    tracker.initialize(1_768_430_400_000)
    tracker.set_connection_state(True, 1_768_430_400_000, None)
    for k in range(1, 7):
        t = 1_768_430_400_000 + k * 10_000
        tracker.tick(t, InternalPowerReading(1200, t))
    data = tracker.to_dict()
    restored = EnergyTracker.from_dict(data, time_zone=ZoneInfo("Europe/Amsterdam"))
    assert restored.to_dict() == data
    assert data["cumulative_energy_kwh"] == pytest.approx(1.2 * 50 / 3600)


def test_daily_threshold_not_refired_after_restart() -> None:
    """A daily threshold crossed before a restart does not fire again the same day."""
    start = 1_768_430_400_000
    events: list[dict[str, Any]] = []
    tracker = EnergyTracker(
        time_zone=ZoneInfo("Europe/Amsterdam"), daily_consumption_threshold_kwh=0.01
    )
    tracker.initialize(start)
    tracker.set_connection_state(True, start, None)
    for k in range(1, 7):
        t = start + k * 10_000
        events.extend(tracker.tick(t, InternalPowerReading(6000, t)))
    assert [e["id"] for e in events].count("daily_consumption_threshold") == 1

    restarted = EnergyTracker.from_dict(
        tracker.to_dict(),
        time_zone=ZoneInfo("Europe/Amsterdam"),
        daily_consumption_threshold_kwh=0.01,
    )
    later = start + 120_000
    events = restarted.initialize(later)
    events += restarted.set_connection_state(True, later, None)
    for k in range(1, 4):
        t = later + k * 10_000
        events.extend(restarted.tick(t, InternalPowerReading(6000, t)))
    assert restarted.daily_consumption_kwh > 0.01
    assert not [e for e in events if e["id"] == "daily_consumption_threshold"]
