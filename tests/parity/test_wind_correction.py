"""Parity: lib/tuya/services/wind-correction-service.ts -> core/adaptive/wind_correction.py.

Replays the generator script (scripts/parity/insights_report.js ``wind()``): the Homey device is
replaced by explicit settings, the received value and an emulated store (written when
``learn_alpha_from_residual`` reports a TS persist).
"""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.wind_correction import WindCorrection

from ._ahelpers import assert_matches, load_fixture

FIXTURE = load_fixture("wind_correction")
SCENARIOS = [c for c in FIXTURE["cases"] if c["name"] != "restore_from_store"]
HOUR = 3_600_000
CORRECTION_INPUTS = [(20, 15), (20, 14.9), (21, 5), (21, -5), (22, -15), (20, 25)]


@pytest.mark.parametrize("case", SCENARIOS, ids=lambda c: c["name"])
def test_wind_scenario(case: dict[str, Any]) -> None:
    settings = case["input"]["settings"]
    indoor, outdoor = case["input"]["indoor_cap"], case["input"]["outdoor_cap"]
    now = case["input"]["now"]
    forecast: float | None = None
    wind = WindCorrection()
    steps: list[dict[str, Any]] = []

    def record(label: str) -> None:
        steps.append(
            {
                "label": label,
                "now": now,
                "windSpeed": wind.get_wind_speed(now_ms=now, forecast_wind_speed=forecast),
                "alpha": wind.get_effective_alpha(settings),
                "corrections": [
                    {
                        "indoor": i,
                        "outdoor": o,
                        "result": wind.calculate_correction(
                            i, o, settings, now_ms=now, forecast_wind_speed=forecast
                        ),
                    }
                    for i, o in CORRECTION_INPUTS
                ],
                "isConfigured": wind.is_configured(
                    settings, now_ms=now, forecast_wind_speed=forecast
                ),
            }
        )

    record("initial")
    for value in (3, 4.99, 5, 25, 60, 250, -1):
        try:
            wind.receive_external_wind_speed(value, now_ms=now)
            record(f"received_{value}")
        except ValueError as err:
            record(f"received_{value}_error:{err}")
    now += HOUR + 1
    record("flow_value_expired")
    forecast = 30
    record("forecast_fallback_30")
    learning: list[dict[str, Any]] = []
    store_alpha: float | None = None
    store_count: int | None = None
    for i in range(25):
        actual = 1.5 + 0.01 * ((i % 3) + 1) + (5 if i == 7 else 0) - (1 if i == 9 else 0)
        persist = wind.learn_alpha_from_residual(
            1.5,
            actual,
            0.3,
            indoor_temp=indoor,
            outdoor_temp=outdoor,
            now_ms=now,
            forecast_wind_speed=forecast,
        )
        if persist:
            store_alpha, store_count = wind.learned_alpha, wind.learning_count
        learning.append(
            {
                "alpha": wind.get_effective_alpha(settings),
                "store_alpha": store_alpha,
                "store_count": store_count,
            }
        )
    record("after_learning")

    expected_labels = [s["label"] for s in case["output"]["steps"]]
    assert [s["label"] for s in steps] == expected_labels
    assert_matches(steps, case["output"]["steps"])
    assert_matches(learning, case["output"]["learning"])
    assert_matches(wind.get_lookup_table(settings), case["output"]["lookup_table"])


def test_restore_from_store() -> None:
    case = next(c for c in FIXTURE["cases"] if c["name"] == "restore_from_store")
    store = case["input"]["store"]
    now = case["input"]["now"]
    settings = {"wind_correction_enabled": True}
    wind = WindCorrection.from_dict(
        {**store, "external_wind_speed": case["input"]["capabilities"]["adlar_external_wind_speed"]}
    )
    assert_matches(wind.get_effective_alpha(settings), case["output"]["alpha"])
    assert_matches(wind.get_wind_speed(now_ms=now), case["output"]["windSpeed"])
    assert_matches(
        wind.calculate_correction(20, 0, settings, now_ms=now), case["output"]["correction"]
    )


def test_round_trip() -> None:
    wind = WindCorrection()
    wind.receive_external_wind_speed(12, now_ms=1000)
    wind.learned_alpha = 0.008
    wind.learning_count = 12
    restored = WindCorrection.from_dict(wind.to_dict())
    assert restored.to_dict() == wind.to_dict()
