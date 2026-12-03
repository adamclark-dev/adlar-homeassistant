"""Tests of the hot water COP estimate per heating cycle (pure)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from custom_components.adlar_heatpump.core.energy.hot_water_cop import (
    DAY_MS,
    MINUTE_MS,
    REASON_COP_RANGE,
    REASON_GAP,
    REASON_HEATER,
    REASON_LOW_ENERGY,
    REASON_MISSING,
    REASON_OVERLAP,
    REASON_SHORT,
    REASON_SMALL_RISE,
    CycleOutcome,
    HotWaterCopTracker,
)

# 12:00 UTC: the start of a 15-minute window
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC).timestamp() * 1000
VOLUME = 200.0


def _heat(rise: float, volume: float = VOLUME) -> float:
    return volume * 4.186 * rise / 3600


def _at(minute: float, base: float = T0) -> float:
    return base + minute * MINUTE_MS


def _sample(  # noqa: PLR0917 - compact test helper
    tracker: HotWaterCopTracker,
    minute: float,
    on: bool | None,
    tank: float | None,
    compressor: float | None,
    heater: float | None,
    *,
    base: float = T0,
    counted: tuple[bool, bool] = (False, False),
) -> list[CycleOutcome]:
    return tracker.update(
        _at(minute, base),
        compressor_on=on,
        tank_temp=tank,
        compressor_kwh=compressor,
        heater_kwh=heater,
        compressor_counted=counted[0],
        heater_counted=counted[1],
    )


def _cycle(
    tracker: HotWaterCopTracker,
    *,
    base: float = T0,
    minutes: float = 60,
    temps: tuple[float | None, float | None] = (45, 55),
    compressor_kwh: float = 0.8,
    heater_kwh: float = 0.0,
) -> list[CycleOutcome]:
    """Idle sample, start at +2 min, stop after ``minutes``, energy counted in the next window."""
    assert _sample(tracker, 0, False, temps[0], 10.0, 5.0, base=base) == []
    assert _sample(tracker, 2, True, temps[0], 10.0, 5.0, base=base) == []
    end = 2 + minutes
    outcomes = _sample(tracker, end, False, temps[1], 10.0, 5.0, base=base)
    if outcomes:  # rejected at the end already (missing data)
        return outcomes
    # the deltas of the window containing the end arrive at the start of the next window
    count_at = (end // 15 + 1) * 15 + 0.1
    return _sample(
        tracker,
        count_at,
        None,
        None,
        10.0 + compressor_kwh,
        5.0 + heater_kwh,
        base=base,
        counted=(True, True),
    )


def test_accepted_cycle() -> None:
    """A clean compressor cycle: heat from the temperature rise over the electricity used."""
    tracker = HotWaterCopTracker(VOLUME)
    (outcome,) = _cycle(tracker)
    assert outcome.accepted
    cycle = outcome.cycle
    assert cycle is not None
    assert cycle.heat_kwh == pytest.approx(_heat(10), abs=1e-6)
    assert cycle.electricity_kwh == pytest.approx(0.8)
    assert cycle.cop == pytest.approx(_heat(10) / 0.8)
    assert cycle.temperature_rise == 10
    assert cycle.duration_min == 60
    assert cycle.end_ms == _at(62)
    assert tracker.last_cycle == cycle
    assert tracker.heat_delivered_kwh == pytest.approx(_heat(10), abs=1e-6)
    assert tracker.state == "idle"
    summary = tracker.summary(_at(70))
    assert summary is not None
    assert summary.cycles == 1
    assert summary.cop == pytest.approx(cycle.cop)


def test_waits_for_the_energy_of_the_last_interval() -> None:
    """A delta counted in the window of the end time belongs to an earlier interval."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    assert tracker.state == "heating"
    assert _sample(tracker, 62, False, 55, 10.6, 5.0) == []
    assert tracker.state == "waiting_for_energy"
    # counted at 62.5 (window 60-75, the end's own window): not the last interval yet
    assert _sample(tracker, 62.5, None, None, 10.7, 5.0, counted=(True, True)) == []
    # the compressor delta of 60-75 arrives at 75.1, the heater delta later
    assert _sample(tracker, 75.1, None, None, 10.8, 5.0, counted=(True, False)) == []
    assert tracker.tick(_at(76), 10.8, 5.0) == []
    (outcome,) = tracker.tick(_at(77.2), 10.8, 5.0)  # 2 minutes of heater grace
    assert outcome.accepted
    assert outcome.cycle is not None
    assert outcome.cycle.electricity_kwh == pytest.approx(0.8)


def test_fallback_finalises_after_35_minutes() -> None:
    """Without a counted interval the cycle is finalised 35 minutes after the end."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    _sample(tracker, 62, False, 55, 10.0, 5.0)
    assert tracker.tick(_at(96), 10.8, 5.0) == []
    (outcome,) = tracker.tick(_at(97), 10.8, 5.0)
    assert outcome.accepted


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"heater_kwh": 0.05}, REASON_HEATER),
        ({"temps": (45, 46.5)}, REASON_SMALL_RISE),
        ({"compressor_kwh": 0.04, "temps": (50, 52)}, REASON_LOW_ENERGY),
        ({"minutes": 8}, REASON_SHORT),
        ({"compressor_kwh": 0.2}, REASON_COP_RANGE),  # COP 11.6: water was not drawn
        ({"compressor_kwh": 3.5}, REASON_COP_RANGE),  # COP 0.66: hot water drawn
        ({"temps": (None, 55)}, REASON_MISSING),
        ({"temps": (45, None)}, REASON_MISSING),
    ],
)
def test_rejected_cycles(kwargs: dict[str, Any], reason: str) -> None:
    """Rejected cycles are not counted; the reason is recorded."""
    tracker = HotWaterCopTracker(VOLUME)
    (outcome,) = _cycle(tracker, **kwargs)
    assert not outcome.accepted
    assert outcome.reason == reason
    assert tracker.rejected == {reason: 1}
    assert tracker.last_outcome == outcome
    assert tracker.cycles == []
    assert tracker.heat_delivered_kwh == 0
    assert tracker.summary(_at(120)) is None


def test_missing_energy_is_rejected() -> None:
    """No energy totals at the end: missing data."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    _sample(tracker, 62, False, 55, 10.0, 5.0)
    (outcome,) = tracker.tick(_at(100), None, None)
    assert outcome.reason == REASON_MISSING


def test_connection_gap() -> None:
    """A connection loss rejects the running cycle; one running after it is not tracked."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    (outcome,) = tracker.interrupt(_at(20))
    assert outcome.reason == REASON_GAP
    assert tracker.state == "idle"
    # after reconnecting the compressor is already running: its start is unknown
    assert _sample(tracker, 25, True, 48, 10.3, 5.0) == []
    assert _sample(tracker, 62, False, 55, 10.8, 5.0) == []
    assert tracker.state == "idle"
    assert tracker.interrupt(_at(70)) == []


def test_pending_cycle_rejected_on_gap() -> None:
    """A cycle waiting for its energy is rejected when the connection drops."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    _sample(tracker, 62, False, 55, 10.0, 5.0)
    (outcome,) = tracker.interrupt(_at(64))
    assert outcome.reason == REASON_GAP
    assert outcome.end_ms == _at(62)


def test_running_at_start_is_not_tracked() -> None:
    """The first sample shows a running compressor (e.g. after a restart): no cycle."""
    tracker = HotWaterCopTracker(VOLUME)
    assert _sample(tracker, 0, True, 45, 10.0, 5.0) == []
    assert _sample(tracker, 60, False, 55, 10.8, 5.0) == []
    assert tracker.state == "idle"


def test_overlapping_cycles_are_both_rejected() -> None:
    """A new start before the last interval of the previous cycle was counted."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    _sample(tracker, 62, False, 55, 10.6, 5.0)
    (first,) = _sample(tracker, 70, True, 54, 10.6, 5.0)
    assert first.reason == REASON_OVERLAP
    (second,) = _sample(tracker, 130, False, 60, 11.0, 5.0)
    assert second.reason == REASON_OVERLAP
    assert tracker.rejected == {REASON_OVERLAP: 2}


def test_new_cycle_after_counted_interval_is_clean() -> None:
    """Only the heater grace was left: the previous cycle is finalised, the new one counts."""
    tracker = HotWaterCopTracker(VOLUME)
    _sample(tracker, 0, False, 45, 10.0, 5.0)
    _sample(tracker, 2, True, 45, 10.0, 5.0)
    _sample(tracker, 62, False, 55, 10.0, 5.0)
    _sample(tracker, 75.1, None, None, 10.8, 5.0, counted=(True, False))
    (first,) = _sample(tracker, 76, True, 54, 10.8, 5.0)
    assert first.accepted
    assert tracker.state == "heating"


def test_seven_day_window_and_history() -> None:
    """The 7-day COP covers recent cycles; history older than 30 days is dropped."""
    tracker = HotWaterCopTracker(VOLUME)
    old_base = T0 - 8 * DAY_MS
    (old,) = _cycle(tracker, base=old_base, compressor_kwh=1.0)
    (recent,) = _cycle(tracker, base=T0, compressor_kwh=0.8)
    assert old.cycle is not None
    assert recent.cycle is not None
    summary = tracker.summary(_at(120))
    assert summary is not None
    assert summary.cycles == 1
    assert summary.cop == pytest.approx(recent.cycle.cop)
    # an empty 7-day window
    assert tracker.summary(T0 + 9 * DAY_MS) is None
    assert len(tracker.cycles) == 2
    # weighting: Σheat / Σelectricity
    both = tracker.summary(_at(120), window_ms=10 * DAY_MS)
    assert both is not None
    assert both.cop == pytest.approx(2 * _heat(10) / 1.8)
    # restoring 31 days later drops the cycles but keeps the heat total
    restored = HotWaterCopTracker.from_dict(tracker.to_dict(), VOLUME, T0 + 31 * DAY_MS)
    assert restored.cycles == []
    assert restored.heat_delivered_kwh == pytest.approx(2 * _heat(10), abs=1e-5)


def test_serialisation_round_trip() -> None:
    """to_dict / from_dict keep cycles, totals and rejection counts."""
    tracker = HotWaterCopTracker(VOLUME)
    _cycle(tracker)
    _cycle(tracker, base=T0 + DAY_MS, heater_kwh=0.5)
    data = tracker.to_dict()
    restored = HotWaterCopTracker.from_dict(data, VOLUME, T0 + 2 * DAY_MS)
    assert restored.cycles == tracker.cycles
    assert restored.heat_delivered_kwh == tracker.heat_delivered_kwh
    assert restored.rejected == {REASON_HEATER: 1}
    assert restored.to_dict() == data
    # a running cycle is not persisted
    assert restored.state == "idle"


def test_restore_tolerates_invalid_data() -> None:
    """Invalid stored values are dropped."""
    tracker = HotWaterCopTracker.from_dict(
        {
            "cycles": [
                {"start_ms": 1, "end_ms": 2, "temp_start": 40},
                "x",
                {
                    "start_ms": T0,
                    "end_ms": T0 + 3_600_000,
                    "temp_start": 45,
                    "temp_end": 55,
                    "heat_kwh": -1,
                    "electricity_kwh": 1,
                    "cop": 1,
                },
            ],
            "heat_delivered_kwh": "many",
            "rejected": {"heater": 2, "bogus": 1, "gap": -1},
        },
        VOLUME,
        T0,
    )
    assert tracker.cycles == []
    assert tracker.heat_delivered_kwh == 0
    assert tracker.rejected == {"heater": 2}
    assert HotWaterCopTracker.from_dict(None, VOLUME, T0).to_dict() == {
        "cycles": [],
        "heat_delivered_kwh": 0.0,
        "rejected": {},
    }


def test_tank_volume_scales_heat() -> None:
    """The heat is proportional to the configured tank volume."""
    tracker = HotWaterCopTracker(300)
    (outcome,) = _cycle(tracker, compressor_kwh=1.2)
    assert outcome.cycle is not None
    assert outcome.cycle.heat_kwh == pytest.approx(_heat(10, 300), abs=1e-6)
