"""Parity: lib/shared/services/weather-forecast-service.ts -> core/forecast/weather_advice.py."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive.defrost_learner import DefrostLearner
from custom_components.adlar_heatpump.core.forecast import weather_advice as wa

from ._bhelpers import assert_matches, cases

CASES = cases("weather_forecast")
NOW = 1_768_942_800_000  # 2026-01-20T21:00Z
HOUR = 3_600_000


def _rising_below_threshold(advice: dict[str, Any] | None) -> bool:
    return (
        advice is not None
        and advice["trend"] == "rising"
        and (1 - advice["currentCop"] / advice["expectedCop"]) * 100 < wa.SAVINGS_THRESHOLD_PCT
    )


DEVIATIONS = {
    c["name"]: "FIX #6: waiting advised although the saving at the chosen hour is below 5 %"
    for c in CASES
    if c["name"].startswith("advice_")
    and (
        _rising_below_threshold(c["output"]["advice12"])
        or _rising_below_threshold(c["output"]["advice6"])
    )
}


def _learned_lookup(t: float) -> float | None:
    return None if t < -20 else 2.5 + 0.1 * t


def _learned_defrost() -> DefrostLearner:
    """Same events as the generator (12 alternating -1.2/0.4 °C, then 6 at 4.1 °C)."""
    learner = DefrostLearner()
    ts = NOW
    for i in range(12):
        ts += 30 * 60_000
        learner.record_event(-1.2 if i % 2 else 0.4, 240, now_ms=ts)
    for _ in range(6):
        ts += 40 * 60_000
        learner.record_event(4.1, 120, now_ms=ts)
    return learner


def _advisor(lookup: str, defrost: str, tau: float | None = None) -> wa.WeatherAdvisor:
    return wa.WeatherAdvisor(
        cop_lookup=_learned_lookup if lookup == "learned" else None,
        defrost_learner=_learned_defrost() if defrost == "learned" else None,
        building_tau=tau,
    )


def _stable_expected(advice: dict[str, Any]) -> dict[str, Any]:
    text = advice["adviceText"]
    suffix = text[text.index(" (") :] if " (❄️" in text else ""
    return {
        "delayHours": 0,
        "expectedCop": advice["currentCop"],
        "currentCop": advice["currentCop"],
        "expectedTemp": advice["currentTemp"],
        "currentTemp": advice["currentTemp"],
        "pctSavings": 0,
        "trend": "stable",
        "adviceText": f"Geen forecast-voordeel{suffix}",
    }


ADVICE_CASES = [c for c in CASES if c["name"].startswith("advice_")]


@pytest.mark.parametrize("case", ADVICE_CASES, ids=lambda c: c["name"])
def test_advice(case: dict[str, Any]) -> None:
    inp = case["input"]
    advisor = _advisor(inp["cop_lookup"], inp["defrost_learner"], inp["building_tau"])
    forecast = wa.WeatherForecast.from_dict(inp["forecast"])
    advisor.set_forecast(forecast)
    first = forecast.hourly[0].temperature

    expected = dict(case["output"])
    for key in ("advice12", "advice6"):
        if _rising_below_threshold(expected[key]):
            assert case["name"] in DEVIATIONS
            expected[key] = _stable_expected(expected[key])

    actual = {
        "advice12": advisor.calculate_advice(first + 0.3),
        "advice6": advisor.calculate_advice(first, 6),
        "correction_pct": advisor.get_current_cop_correction_pct(),
        "current_wind": advisor.get_current_wind_speed(),
        "current_solar": advisor.get_current_solar_radiation(),
        "temp_at": [advisor.get_temp_at(h) for h in (0, 1, 5, 23, 24, -1)],
        "fresh": advisor.has_fresh_forecast(inp["now"]),
    }
    assert_matches(actual, expected)


def test_estimate_cop_grid() -> None:
    case = next(c for c in CASES if c["name"] == "estimate_cop_grid")
    linear = _advisor("linear", "static")
    learned = _advisor("learned", "learned")
    actual = []
    for row in case["output"]:
        t, h, w = row["t"], row.get("h"), row.get("w")
        entry: dict[str, Any] = {"t": t}
        if h is not None:
            entry["h"] = h
        if w is not None:
            entry["w"] = w
        entry["linear"] = linear.estimate_cop(t, h, w)
        entry["learned"] = learned.estimate_cop(t, h, w)
        actual.append(entry)
    assert_matches(actual, case["output"])


@pytest.mark.parametrize(
    "case",
    [c for c in CASES if c["name"].startswith("location_user_set_")],
    ids=lambda c: c["name"],
)
def test_is_location_user_set(case: dict[str, Any]) -> None:
    inp = case["input"]
    assert wa.is_location_user_set(inp.get("lat"), inp.get("lon")) is case["output"]


def test_update_forecast_parse_and_cache() -> None:
    case = next(c for c in CASES if c["name"] == "update_forecast_parse_and_cache")
    inp, out = case["input"], case["output"]
    settings = inp["settings"]

    # FIX #3: the request asks for UTC times instead of timezone=auto.
    url = wa.build_open_meteo_url(
        settings["forecast_location_lat"], settings["forecast_location_lon"]
    )
    assert url == out["url"].replace("timezone=auto", "timezone=UTC")

    forecast = wa.parse_open_meteo_response(inp["response"], inp["now"])
    assert_matches(forecast, out["forecast"])
    summary = wa.format_last_fetch_summary(forecast, inp["now"], inp["homey_timezone"])
    assert summary == out["last_fetch_capability"]
    assert (wa.cached_forecast_fallback(forecast, inp["now"] + 2 * HOUR) is not None) is out[
        "cached_after_error_2h"
    ]
    assert wa.cached_forecast_fallback(forecast, inp["now"] + 7 * HOUR) is out["after_error_7h"]


def test_open_meteo_offset_applied() -> None:
    """FIX #3: local times with ``utc_offset_seconds`` are converted to UTC."""
    body = {
        "latitude": 52.36,
        "longitude": 4.88,
        "utc_offset_seconds": 3600,
        "hourly": {"time": ["2026-01-20T23:00"], "temperature_2m": [2.0]},
    }
    forecast = wa.parse_open_meteo_response(body, NOW)
    assert forecast.hourly[0].timestamp == NOW + HOUR
