"""Parity: setpoint-range.ts, pi-controller-settings.ts, optimizer-settings.ts (+ indoor-staleness.ts,
building-model-blocking.ts) -> core/adaptive/settings.py and core/building/{indoor_staleness,blocking}.py.
"""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.adlar_heatpump.core.adaptive import settings as st
from custom_components.adlar_heatpump.core.building import blocking, indoor_staleness

from ._ahelpers import assert_matches, load_fixture

CASES = load_fixture("adaptive_settings")["cases"]

FUNCS: dict[str, Any] = {
    "isSetpointRangeValid": st.is_setpoint_range_valid,
    "resolveMaxSetpoint": st.resolve_max_setpoint,
    "plausibleHeatingLimits": st.plausible_heating_limits,
    "resolveEffectiveRange": st.resolve_effective_range,
    "resolvePiKp": st.resolve_pi_kp,
    "resolvePiKi": st.resolve_pi_ki,
    "resolvePiDeadband": st.resolve_pi_deadband,
    "resolveCopMinAcceptable": st.resolve_cop_min_acceptable,
    "resolveCopTarget": st.resolve_cop_target,
    "resolveMaxPreHeatOffset": st.resolve_max_pre_heat_offset,
    "resolveCopStrategy": st.resolve_cop_strategy,
    "classifyIndoorStaleness": indoor_staleness.classify_indoor_staleness,
    "sameIndoorReading": indoor_staleness.same_indoor_reading,
    "isTransientBlockingKey": blocking.is_transient_blocking_key,
    "shouldShowBlocked": blocking.should_show_blocked,
}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_adaptive_settings(case: dict[str, Any]) -> None:
    fn = FUNCS[case["input"]["fn"]]
    args = list(case["input"]["args"])
    if not args:
        args = [None]  # a single `undefined` argument is serialised as an empty list
    result = fn(*args)
    assert_matches(result, case["output"])


def test_resolve_pi_controller_settings_reads_three_keys() -> None:
    values = {"adaptive_pi_kp": 2, "adaptive_pi_ki": 0.05, "adaptive_pi_deadband": 0.5}
    assert st.resolve_pi_controller_settings(values.get) == {"Kp": 2, "Ki": 1.5, "deadband": 0.5}


def test_resolve_cop_optimizer_settings_reads_three_keys() -> None:
    values = {"cop_min_acceptable": 3, "cop_target": "x", "cop_strategy": "aggressive"}
    assert st.resolve_cop_optimizer_settings(values.get) == {
        "minAcceptableCOP": 3,
        "targetCOP": 3.5,
        "strategy": "aggressive",
    }
