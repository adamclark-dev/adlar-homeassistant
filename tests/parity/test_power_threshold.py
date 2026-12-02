"""Parity: lib/shared/power-threshold-monitor.ts -> core/energy/power_threshold.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.energy.power_threshold import (
    PowerThresholdMonitor,
    threshold_matches,
)

from ._bhelpers import assert_matches, cases

CASES = cases("power_threshold_monitor")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_power_threshold_monitor(case: dict[str, Any]) -> None:
    inp = case["input"]
    flow_args: list[dict[str, Any]] = list(inp["initial_thresholds"])
    monitor = PowerThresholdMonitor()
    monitor.set_thresholds(a.get("threshold") for a in flow_args)

    checks = []
    for index, expected in enumerate(case["output"]["checks"]):
        if "thresholds_changed_to" in expected:
            flow_args = list(expected["thresholds_changed_to"])
            monitor.set_thresholds(a.get("threshold") for a in flow_args)
        events = monitor.check(expected["power"], expected["now"])
        out: dict[str, Any] = {
            "power": expected["power"],
            "now": expected["now"],
            "events": [
                {
                    "tokens": e["tokens"],
                    "state": e["state"],
                    "accepted": [
                        threshold_matches(a.get("threshold"), e["state"]["threshold"])
                        for a in flow_args
                    ],
                }
                for e in events
            ],
        }
        if "thresholds_changed_to" in expected:
            out["thresholds_changed_to"] = expected["thresholds_changed_to"]
        checks.append(out)
        if index == inp["reset_after_index"]:
            monitor.reset()
    assert_matches({"checks": checks}, case["output"])
