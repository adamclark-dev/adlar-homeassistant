"""Parity: lib/tuya/services/adaptive-control-service.ts executeControlCycle -> AdaptiveController.

Replicates scripts/parity/adaptive_cycle.js: the closed loop with the toy house runs in Python
(indoor temperature, applied setpoint, outlet = setpoint - 2) and every cycle is compared with the
fixture: inputs (as a plant check), simulated target, internal state, events, capability writes,
the diagnostics JSON and notifications. Stubs: building model = fixed diagnostics/model plus the
scripted thermal action; no forecast (outdoor from the heat pump sensor).
"""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.adlar_heatpump.core.adaptive.adaptive_cycle import (
    AdaptiveController,
    BuildingInputs,
    CycleInputs,
    resolve_outdoor_temperature,
)
from custom_components.adlar_heatpump.core.util.jscompat import js_round

from ._ahelpers import assert_matches, load_fixture

FIXTURE = load_fixture("adaptive_control_cycle")
TZ = ZoneInfo("Europe/Amsterdam")
DEVICE_NAME = "Test heat pump"


def _default_thermal(_i: int) -> dict[str, Any]:
    return {"adjustment": 0, "reason": "thermal test", "priority": "low"}


THERMAL: dict[str, Callable[[int], dict[str, Any]]] = {
    "classic_building_model_confident_thermal": lambda i: {
        "adjustment": 0.4 if i % 6 < 3 else -0.2,
        "reason": f"thermal {i}",
        "priority": "medium",
    },
}

HEAT_PUMP_CURVE: dict[str, Callable[[float | None], float | None]] = {
    "positional_floor_heat_pump_curve": lambda o: (
        None if o is None else (10 if o > 12 else 50 - 0.6 * (o + 15))
    ),
}

# perCycle indoor overrides of the generator (exogenous disturbances of the toy house)
INDOOR_OVERRIDES: dict[str, dict[int, float]] = {"classic_coast_overshoot": {40: 20.9}}


def _state_snapshot(ctl: AdaptiveController) -> dict[str, Any]:
    s = ctl.state
    return {
        "accumulatedAdjustment": s.accumulated_adjustment,
        "lastRecommendedTemp": s.last_recommended_temp,
        "lastObservedSetpoint": s.last_observed_setpoint,
        "coastActive": s.coast_active,
        "cooldownCycleCount": s.cooldown_cycle_count,
        "coastCycleCount": s.coast_cycle_count,
        "consecutiveWatchdogExits": s.consecutive_watchdog_exits,
        "lastRawRecommendation": s.last_raw_recommendation,
        "lastTargetShift": s.last_target_shift,
        "lastFeedforward": s.last_feedforward,
        "integral": ctl.positional_pi.get_integral(),
        "flatBasis": s.flat_basis,
        "lastControlMode": s.last_control_mode,
        "lastBasis": s.last_basis,
        "piHistory": ctl.heating_controller.get_error_history(),
        "lastIndoorStaleness": s.last_indoor_staleness,
        "lastPriceCategory": s.last_price_category,
        "lastPriceTrend": s.last_price_trend,
    }


def _normalise_writes(writes: list[Any]) -> list[Any]:
    """Parse the JSON payload of cop_optimizer_diagnostics so number formatting does not matter."""
    out = []
    for key, value in writes:
        if key == "cop_optimizer_diagnostics" and isinstance(value, str):
            out.append([key, json.loads(value)])
        else:
            out.append([key, value])
    return out


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_adaptive_control_cycle(case: dict[str, Any]) -> None:
    name = case["name"]
    inp = case["input"]
    t0 = inp["start_time"]
    model = inp["model"]
    thermal = THERMAL.get(name, _default_thermal)
    curve = HEAT_PUMP_CURVE.get(name)

    ctl = AdaptiveController(inp["settings"], now_ms=t0, tz=TZ)
    store = inp["initial_store"]
    if "adaptive_indoor_staleness" in store:
        ctl.state.stored_indoor_staleness = store["adaptive_indoor_staleness"]
    if inp["prices"]:
        po = ctl.price_optimizer
        po.set_financial_components({"storageFee": 0.02, "energyTax": 0.12, "vatPercentage": 21})
        po.set_price_mode("all_in")
        po.set_external_prices(inp["prices"], inp["prices_received_at"], now_ms=t0)

    # Device double: capabilities the cycle reads
    caps: dict[str, Any] = {
        "target_temperature": inp["start_setpoint"],
        "target_temperature.indoor": inp["desired"],
        "adlar_simulated_target": inp["start_setpoint"],
        "adlar_cop": 0,
        "adlar_cop_daily": 0,
        "measure_frequency.compressor_strength": 0,
        "adlar_external_energy_daily": 8,
    }
    diagnostics: Any = None
    indoor = inp["start_indoor"]
    gain = inp["gain"]
    overrides = INDOOR_OVERRIDES.get(name, {})

    for i, expected in enumerate(case["output"]["cycles"]):
        rec = expected["inputs"]
        now = t0 + (i + 1) * inp["cycle_ms"]
        assert rec["now"] == now

        # --- plant / harness: values before perCycle overrides
        setpoint_before = caps["target_temperature"]
        outlet = None if setpoint_before is None else setpoint_before - 2
        caps_set = rec["caps_set"] or {}
        if i in overrides:
            indoor = overrides[i]
        caps.update(caps_set)
        if rec["settings_set"]:
            ctl.settings.update(rec["settings_set"])
        indoor_available = rec["indoor_reported"] is not None
        reported = js_round(indoor * 10) / 10 if indoor_available else None

        assert_matches(reported, rec["indoor_reported"], f"{name}[{i}].indoor")
        assert_matches(setpoint_before, rec["setpoint"], f"{name}[{i}].setpoint")
        assert_matches(outlet, rec["outlet"], f"{name}[{i}].outlet")
        assert_matches(caps["target_temperature.indoor"], rec["desired"], f"{name}[{i}].desired")

        writes: list[Any] = []
        if rec["wind_received"] is not None:
            ctl.wind.receive_external_wind_speed(rec["wind_received"], now_ms=now)
            writes.append(("adlar_external_wind_speed", rec["wind_received"]))

        outdoor = resolve_outdoor_temperature(
            now_ms=now,
            flow_temp=None,
            flow_timestamp_ms=None,
            location_user_set=False,
            sensor_temp=rec["outdoor"],
            forecast_temp=None,
        )
        bm = rec["bm"]
        inputs = CycleInputs(
            indoor_temp=reported,
            current_setpoint=caps["target_temperature"],
            desired_indoor=caps["target_temperature.indoor"],
            outdoor_temp=outdoor,
            outlet_temp=outlet,
            indoor_staleness=rec["staleness"],
            pause_reason=rec["pause"],
            heat_pump_curve=curve(outdoor) if curve else None,
            cop=caps["adlar_cop"],
            cop_daily=caps["adlar_cop_daily"],
            compressor_freq=caps["measure_frequency.compressor_strength"],
            external_energy_daily=caps["adlar_external_energy_daily"],
            building=BuildingInputs(
                enabled=bm["enabled"],
                confidence=bm["confidence"],
                tau=model["tau"],
                sample_count=300,
                learned_c=model["C"],
                learned_ua=model["UA"],
            ),
            thermal_action=thermal(i),  # type: ignore[arg-type]
        )
        result = ctl.run_cycle(inputs, now)

        if result.simulated_target is not None:
            caps["adlar_simulated_target"] = result.simulated_target
        if result.diagnostics is not None:
            diagnostics = result.diagnostics
        writes.extend(result.capability_writes)

        where = f"{name}[{i}]"
        assert_matches(
            caps["adlar_simulated_target"],
            expected["simulated_target"],
            f"{where}.simulated_target",
        )
        assert_matches(_state_snapshot(ctl), expected["state"], f"{where}.state")
        assert_matches(
            [{"id": e.type, "tokens": e.tokens, "state": e.state} for e in result.events],
            expected["events"],
            f"{where}.events",
        )
        assert_matches(
            _normalise_writes(writes),
            _normalise_writes(expected["capability_writes"]),
            f"{where}.writes",
        )
        assert_matches(diagnostics, expected["diagnostics"], f"{where}.diagnostics")
        assert_matches(
            [{"excerpt": f"{DEVICE_NAME}: {key}"} for key in result.notifications],
            expected["notifications"],
            f"{where}.notifications",
        )

        # --- the user flow applies the recommendation, then the toy house reacts
        if inp["apply"] and isinstance(caps["adlar_simulated_target"], int | float):
            caps["target_temperature"] = caps["adlar_simulated_target"]
        sp = caps["target_temperature"] if caps["target_temperature"] is not None else 35
        indoor += (5 / 60) * (0.4 * (sp - indoor) - 0.25 * (indoor - rec["outdoor"]) + gain) / 1.5

    expected_store = case["output"]["store"]
    actual_store = {
        "adaptive_accumulated_adjustment": ctl.state.accumulated_adjustment,
        "adaptive_positional_integral": ctl.positional_pi.get_integral(),
        "adaptive_positional_flat_basis": ctl.state.flat_basis,
        "adaptive_control_mode_last": ctl.state.last_control_mode,
        "adaptive_indoor_staleness": ctl.state.stored_indoor_staleness,
        "external_wind_speed": ctl.wind.external_wind_speed,
    }
    for key, value in expected_store.items():
        assert_matches(actual_store[key], value, f"{name}.store.{key}")


def test_state_round_trip() -> None:
    """to_dict/restore keeps the TS-persisted fields; runtime state starts fresh by default."""
    case = next(c for c in FIXTURE["cases"] if c["name"] == "positional_radiator_app_curve")
    inp = case["input"]
    ctl = AdaptiveController(inp["settings"], now_ms=inp["start_time"], tz=TZ)
    ctl.state.flat_basis = 35
    ctl.state.last_control_mode = "positional"
    ctl.state.coast_active = True
    ctl.positional_pi.restore_integral(1.25)
    data = json.loads(json.dumps(ctl.to_dict()))

    restored = AdaptiveController(inp["settings"], now_ms=inp["start_time"], tz=TZ)
    restored.restore(data, now_ms=inp["start_time"])
    assert restored.state.flat_basis == 35
    assert restored.state.last_control_mode == "positional"
    assert restored.state.coast_active is False
    assert restored.positional_pi.get_integral() == 1.25

    runtime = AdaptiveController(inp["settings"], now_ms=inp["start_time"], tz=TZ)
    runtime.restore(data, now_ms=inp["start_time"], restore_runtime=True)
    assert runtime.state.coast_active is True


@pytest.mark.parametrize(
    ("flow", "location_set", "sensor", "forecast", "expected"),
    [
        (None, False, 3, 8, 3),  # location not set -> heat pump sensor before Open-Meteo
        (None, True, 3, 8, 8),  # location set -> Open-Meteo first
        (None, False, None, 8, 8),  # no sensor value -> Open-Meteo
        (6, False, 3, 8, 6),  # a recent flow value stays first
        (None, True, None, None, 0),  # nothing -> 0
    ],
)
def test_outdoor_temperature_source(
    flow: float | None,
    location_set: bool,
    sensor: float | None,
    forecast: float | None,
    expected: float,
) -> None:
    now = 1_768_367_100_000
    assert (
        resolve_outdoor_temperature(
            now_ms=now,
            flow_temp=flow,
            flow_timestamp_ms=now - 10 * 60_000 if flow is not None else None,
            location_user_set=location_set,
            sensor_temp=sensor,
            forecast_temp=forecast,
        )
        == expected
    )


def test_outdoor_flow_value_expires_after_one_hour() -> None:
    now = 1_768_367_100_000
    assert (
        resolve_outdoor_temperature(
            now_ms=now,
            flow_temp=6,
            flow_timestamp_ms=now - 3_600_000,
            location_user_set=False,
            sensor_temp=3,
            forecast_temp=None,
        )
        == 3
    )
