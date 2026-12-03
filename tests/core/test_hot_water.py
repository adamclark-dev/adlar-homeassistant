"""Tests of the hot water estimate (pure)."""

from __future__ import annotations

import math

import pytest

from custom_components.adlar_heatpump.core.energy.hot_water import estimate_hot_water


def test_mixed_tank_model() -> None:
    """200 L at 55 °C, cold 10 °C, shower 40 °C at 8 L/min for 8 min."""
    estimate = estimate_hot_water(55, 200, 10, 40, 8, 8)
    assert estimate is not None
    assert estimate.litres == pytest.approx(200 * 45 / 30)  # 300 L
    assert estimate.showers == math.floor(300 / 64)  # 4
    assert estimate.stored_kwh == pytest.approx(200 * 4.186 * 45 / 3600)  # ~10.47 kWh


def test_tank_not_hotter_than_shower() -> None:
    """At or below the shower temperature no hot water is available; energy still counts."""
    estimate = estimate_hot_water(40, 200, 10, 40, 8, 8)
    assert estimate is not None
    assert estimate.litres == 0
    assert estimate.showers == 0
    assert estimate.stored_kwh == pytest.approx(200 * 4.186 * 30 / 3600)


def test_tank_colder_than_mains() -> None:
    """Stored energy never goes negative."""
    estimate = estimate_hot_water(5, 200, 10, 40, 8, 8)
    assert estimate is not None
    assert estimate.stored_kwh == 0


@pytest.mark.parametrize(
    "args",
    [
        (float("nan"), 200, 10, 40, 8, 8),
        (55, 0, 10, 40, 8, 8),
        (55, 200, 10, 40, 0, 8),
        (55, 200, 10, 40, 8, 0),
        (55, 200, 40, 40, 8, 8),
    ],
)
def test_invalid_input(args: tuple[float, ...]) -> None:
    """Invalid inputs give no estimate."""
    assert estimate_hot_water(*args) is None
