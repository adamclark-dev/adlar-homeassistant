"""Parity: lib/shared/measured-power.ts -> core/energy/measured_power.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.energy.measured_power import (
    InternalPowerReading,
    select_measured_power,
)

from ._bhelpers import assert_matches, cases

CASES = cases("measured_power")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_select_measured_power(case: dict[str, Any]) -> None:
    external, received_at, ttl, internal, internal_ttl, now = case["input"]["args"]
    reading = InternalPowerReading(internal["value"], internal["timestamp"]) if internal else None
    result = select_measured_power(external, received_at, ttl, reading, internal_ttl, now)
    assert_matches(result, case["output"])
