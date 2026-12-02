"""Parity: lib/shared/defrost-24h-counter.ts -> core/energy/defrost_counter.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.energy.defrost_counter import Defrost24hCounter

from ._bhelpers import assert_matches, cases

CASES = cases("defrost_24h_counter")
METHODS = {"getEvents": "get_events", "getStats": "get_stats", "record": "record"}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_defrost_counter(case: dict[str, Any]) -> None:
    raw, now = case["input"]["restore"]
    counter = Defrost24hCounter.restore(raw, now)
    steps = []
    for step in case["input"]["steps"]:
        result = getattr(counter, METHODS[step["call"]])(*step["args"])
        steps.append({"call": step["call"], "result": result})
    assert_matches({"steps": steps}, case["output"])
