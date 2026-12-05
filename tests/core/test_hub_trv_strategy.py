"""Unit tests of the TRV limiter strategy (core/hub/trv.py, 0.13.0)."""

from __future__ import annotations

import pytest

from custom_components.adlar_heatpump.core.hub.model import HubSettings, HubValidationError
from custom_components.adlar_heatpump.core.hub.trv import (
    TrvInfo,
    plan_trv,
    trv_limiter_offset,
    trv_setpoint,
)


def _trv(**kwargs: object) -> TrvInfo:
    values: dict[str, object] = {
        "available": True,
        "hvac_mode": "heat",
        "hvac_modes": ("off", "heat"),
        "current_temperature": 20.0,
        "setpoint": 21.0,
    }
    values.update(kwargs)
    return TrvInfo("climate.trv_a", **values)  # type: ignore[arg-type]


def _setpoint(
    trv: TrvInfo, target: float | None, offset: float, room: float | None = None
) -> float | None:
    plan = plan_trv(
        trv,
        target,
        room_temperature=room,
        compensate=room is not None,
        last_write_ms=None,
        now_ms=0,
        offset=offset,
    )
    return plan.setpoint


def test_limiter_offset_only_for_heating_rooms() -> None:
    for mode in ("comfort", "eco", "preheat", "boost", "override"):
        assert trv_limiter_offset("limiter", mode, 21.0, 1.5) == 1.5
    for mode in ("off", "window", "away", "holiday"):
        assert trv_limiter_offset("limiter", mode, 16.0, 1.5) == 0.0
    # override "off" has no target
    assert trv_limiter_offset("limiter", "override", None, 1.5) == 0.0
    # regulate (the default) never offsets
    assert trv_limiter_offset("regulate", "comfort", 21.0, 1.5) == 0.0


def test_setpoints_regulate_and_limiter() -> None:
    trv = _trv()
    assert _setpoint(trv, 21.0, 0.0) == 21.0
    assert _setpoint(trv, 21.0, 1.5) == 22.5
    plan = plan_trv(
        trv,
        21.0,
        room_temperature=None,
        compensate=False,
        last_write_ms=None,
        now_ms=0,
        offset=1.5,
    )
    assert plan.command is not None and plan.command.temperature == 22.5


def test_limiter_clamped_to_trv_max() -> None:
    assert _setpoint(_trv(max_temp=22.0), 21.0, 1.5) == 22.0
    assert trv_setpoint(_trv(max_temp=30.0), 29.0, None, 4.0) == 30.0


def test_limiter_keeps_compensation() -> None:
    """TRV 2.3 °C above the room: regulate 23.5; limiter adds the offset on top (25.0)."""
    trv = _trv(current_temperature=23.0)
    assert _setpoint(trv, 21.0, 0.0, room=20.7) == 23.5
    assert _setpoint(trv, 21.0, 1.5, room=20.7) == 25.0


def test_off_and_window_unchanged() -> None:
    """No target (off / window open): the same off command in both strategies."""
    trv = _trv()
    for offset in (0.0, 1.5):
        plan = plan_trv(
            trv,
            None,
            room_temperature=None,
            compensate=False,
            last_write_ms=None,
            now_ms=0,
            offset=offset,
        )
        assert plan.command is not None and plan.command.hvac_mode == "off"


def test_strategy_settings() -> None:
    settings = HubSettings()
    assert settings.trv_strategy == "regulate" and settings.trv_limiter_offset_c == 1.5
    merged = settings.merged({"trv_strategy": "limiter", "trv_limiter_offset_c": 4.0})
    assert merged.trv_strategy == "limiter" and merged.trv_limiter_offset_c == 4.0
    for bad in (
        {"trv_strategy": "valves"},
        {"trv_limiter_offset_c": 0.4},
        {"trv_limiter_offset_c": 4.5},
    ):
        with pytest.raises(HubValidationError):
            settings.merged(bad)
    assert HubSettings.from_dict({"trv_strategy": "x"}).trv_strategy == "regulate"
