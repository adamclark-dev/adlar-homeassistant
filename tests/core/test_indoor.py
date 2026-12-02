"""Ports of test/unit/indoor-staleness.test.js and indoor-target.test.js (pure parts)."""

from __future__ import annotations

import math

import pytest

from custom_components.adlar_heatpump.core.building.indoor_staleness import (
    classify_indoor_staleness,
    same_indoor_reading,
)
from custom_components.adlar_heatpump.core.util.external_value_age import is_external_value_fresh
from custom_components.adlar_heatpump.core.util.indoor_target import (
    ClampedIndoorTarget,
    clamp_indoor_target,
)

HOUR = 60 * 60 * 1000


def test_classify_indoor_staleness() -> None:
    assert classify_indoor_staleness(None) == "fresh"
    assert classify_indoor_staleness(0) == "fresh"
    assert classify_indoor_staleness(12 * HOUR - 1) == "fresh"
    assert classify_indoor_staleness(12 * HOUR) == "warn"
    assert classify_indoor_staleness(24 * HOUR - 1) == "warn"
    assert classify_indoor_staleness(24 * HOUR) == "stale"
    assert classify_indoor_staleness(math.nan) == "fresh"


def test_same_indoor_reading() -> None:
    assert same_indoor_reading(21.4, 21.4) is True
    assert same_indoor_reading(21.4, 21.5) is False
    assert same_indoor_reading(None, 21.4) is False


def test_clamp_keeps_values_in_range() -> None:
    assert clamp_indoor_target(20.5) == ClampedIndoorTarget(20.5, False)
    assert clamp_indoor_target(15) == ClampedIndoorTarget(15, False)
    assert clamp_indoor_target(25) == ClampedIndoorTarget(25, False)


def test_clamp_limits_out_of_range() -> None:
    assert clamp_indoor_target(7) == ClampedIndoorTarget(15, True)
    assert clamp_indoor_target(28) == ClampedIndoorTarget(25, True)


def test_clamp_rejects_nan() -> None:
    with pytest.raises(ValueError, match="Invalid desired indoor temperature"):
        clamp_indoor_target(math.nan)


def test_external_value_age() -> None:
    assert is_external_value_fresh(1000, 2000, 1000) is True
    assert is_external_value_fresh(1000, 2001, 1000) is False
    assert is_external_value_fresh(None, 2000, 1000) is False
    assert is_external_value_fresh(math.nan, 2000, 1000) is False
    assert is_external_value_fresh("1000", 2000, 1000) is False
