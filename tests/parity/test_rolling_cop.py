"""Parity: lib/shared/services/rolling-cop-calculator.ts -> core/cop/rolling_cop.py."""

from __future__ import annotations

import math
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.cop.rolling_cop import (
    DEFAULT_MIN_RETENTION_MINUTES,
    RollingCOPCalculator,
)

from ._bhelpers import assert_matches, cases, to_plain

CASES = cases("rolling_cop_calculator")
MINUTE = 60_000

# FIX #1: these scenarios hit the TS 72-point cap (or 2x window retention); the port keeps all
# points of the last max(2 x window, 30 days). Parity of every output is still asserted with
# the TS limits configured explicitly (legacy mode); the corrected retention is asserted on top.
DEVIATIONS = {
    "rising_runtime_weighted_3days": "FIX #1: 144 points kept instead of 72",
    "degrading_time_weighted": "FIX #1: 96 points kept instead of 72",
    "dense_5min_buffer_cap": "FIX #1: 5-minute samples no longer capped at 72 (6 h)",
    "custom_config": "FIX #1: 6 h window no longer capped at 18 points",
    "import_then_continue": "FIX #1: imported + new points kept beyond 72",
    "trend_flip_events": "FIX #1: 120 points kept instead of 72",
}


def _run(
    case: dict[str, Any], *, legacy: bool
) -> tuple[RollingCOPCalculator, list[dict[str, Any]]]:
    inp = case["input"]
    config = inp["config"]
    events: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {}
    if legacy:
        window = config.get("timeWindow", 24 * 60)
        kwargs = {"max_points": math.ceil(window * 1.5 / 30), "min_retention_minutes": 0}
    if inp["with_device"]:
        kwargs["on_event"] = lambda event_id, tokens: events.append(
            {"id": event_id, "tokens": tokens}
        )
        kwargs["daily_cop_getter"] = lambda: 3.21
    calc = RollingCOPCalculator(config, **kwargs)

    outputs: list[dict[str, Any]] = []
    seen = 0
    for step in inp["steps"]:
        now = step["now"]
        if step["op"] == "add":
            calc.add_data_point(dict(step["point"]), now)
        elif step["op"] == "import":
            calc.import_data(step["data"], now)
        else:
            out: dict[str, Any] = {
                "now": now,
                "daily": to_plain(calc.get_daily_cop(now)),
                "idle_aware": to_plain(calc.get_daily_cop_with_idle_awareness(now)),
                "hourly": to_plain(calc.get_hourly_cop(now)),
                "weekly": to_plain(calc.get_weekly_cop(now)),
                "monthly": to_plain(calc.get_monthly_cop(now)),
                "trend24": calc.get_trend_analysis(now, 24),
                "trend168": calc.get_trend_analysis(now, 168),
                "diagnostics": calc.get_diagnostic_info(now),
                "window_count_24h": len(calc.get_data_points_in_window(24 * 60, now)),
            }
            if inp["with_device"]:
                out["events"] = events[seen:]
                seen = len(events)
            outputs.append(out)
    return calc, outputs


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_rolling_cop_parity(case: dict[str, Any]) -> None:
    calc, outputs = _run(case, legacy=True)
    exported = calc.export_data()["dataPoints"]
    assert_matches(
        {"steps": outputs, "export": exported, "total_points": len(exported)},
        case["output"],
    )


def _expected_retained(case: dict[str, Any]) -> tuple[int, int, float]:
    """Points the corrected retention keeps (total, last-24h) at the final step."""
    config = case["input"]["config"]
    window = config.get("timeWindow", 24 * 60)
    stamps: list[float] = []
    now = 0.0
    for step in case["input"]["steps"]:
        now = step["now"]
        if step["op"] == "add":
            stamps.append(step["point"]["timestamp"] or now)
        elif step["op"] == "import":
            stamps = [p["timestamp"] for p in step["data"]["dataPoints"]]
            window = step["data"].get("config", {}).get("timeWindow", window)
        else:
            continue
        cutoff = now - max(window * 2, DEFAULT_MIN_RETENTION_MINUTES) * MINUTE
        stamps = [t for t in stamps if t >= cutoff]
    in_day = sum(1 for t in stamps if t >= now - 24 * 60 * MINUTE)
    return len(stamps), in_day, now


@pytest.mark.parametrize("name", sorted(DEVIATIONS))
def test_rolling_cop_retention_fix(name: str) -> None:
    case = next(c for c in CASES if c["name"] == name)
    calc, _ = _run(case, legacy=False)
    total, in_day, now = _expected_retained(case)
    assert calc.total_points == total
    assert total > case["output"]["total_points"]
    assert len(calc.get_data_points_in_window(24 * 60, now)) == in_day
    timestamps = [p["timestamp"] for p in calc.export_data()["dataPoints"]]
    assert timestamps == sorted(timestamps, reverse=True)


def test_rolling_cop_hard_cap() -> None:
    calc = RollingCOPCalculator(max_points=50)
    for i in range(80):
        calc.add_data_point(
            {"timestamp": 1_000_000 + i * MINUTE, "cop": 3.0, "method": "x", "confidence": "high"},
            1_000_000 + i * MINUTE,
        )
    assert calc.total_points == 50
    assert calc.export_data()["dataPoints"][0]["timestamp"] == 1_000_000 + 79 * MINUTE
