"""Unit tests of the compressor cycle tracker and the cycle guard (core/hub/cycling)."""

from __future__ import annotations

from custom_components.adlar_heatpump.core.hub.cycling import (
    DAY_MS,
    GUARD_ENGAGE_WINDOW_MS,
    MAX_RUNS,
    CompressorCycles,
    CycleGuard,
    guard_may_engage,
    guard_release_reason,
    room_too_cold,
    rooms_comfortable,
)
from custom_components.adlar_heatpump.core.hub.room import RoomState

MIN = 60_000
T0 = 1_750_000_000_000.0


def _room(
    temperature: float | None, target: float | None = 21.0, mode: str = "comfort"
) -> RoomState:
    return RoomState(
        room_id="r",
        temperature=temperature,
        target=target,
        effective_mode=mode,
        calling=False,
        deficit=None,
        valve_pct=None,
        weight=1.0,
    )


def _cycle(cycles: CompressorCycles, start: float, run_min: float, off_min: float) -> float:
    """Observe one run of ``run_min`` then ``off_min`` off (every minute); return the end."""
    t = start
    cycles.observe(True, t)
    for _ in range(int(run_min)):
        t += MIN
        cycles.observe(True, t)
    t += MIN * (run_min - int(run_min))
    cycles.observe(False, t)
    for _ in range(int(off_min)):
        t += MIN
        cycles.observe(False, t)
    return t


def _short_cycles(count: int = 3, run_min: float = 10, off_min: float = 5) -> CompressorCycles:
    cycles = CompressorCycles()
    cycles.observe(False, T0)
    t = T0 + MIN
    for _ in range(count):
        t = _cycle(cycles, t, run_min, off_min) + MIN
    return cycles


def test_tracker_counts_runs_and_medians() -> None:
    cycles = CompressorCycles()
    assert cycles.observe(False, T0) is None  # first observation: no transition
    assert cycles.observe(True, T0 + MIN) == "start"
    for minute in (2, 10, 18):
        assert cycles.observe(True, T0 + minute * MIN) is None
    assert cycles.observe(False, T0 + 21 * MIN) == "stop"
    assert cycles.observe(False, T0 + 25 * MIN) is None
    assert cycles.observe(True, T0 + 31 * MIN) == "start"
    assert cycles.observe(False, T0 + 41 * MIN) == "stop"
    assert cycles.runs == [(T0 + MIN, T0 + 21 * MIN), (T0 + 31 * MIN, T0 + 41 * MIN)]
    assert cycles.median_run_min() == 15.0
    assert cycles.median_off_min() == 10.0
    assert cycles.starts_between(T0, T0 + 32 * MIN) == 2
    assert cycles.starts_between(T0 + 2 * MIN, T0 + DAY_MS) == 1
    assert cycles.runs_between(T0, T0 + 31 * MIN) == [(T0 + MIN, T0 + 21 * MIN)]
    status = cycles.to_status()
    assert status["starts_24h"] == 2
    assert status["starts_2h"] == 2
    assert status["running"] is False
    assert status["off_since_ms"] == T0 + 41 * MIN


def test_tracker_current_run_counts_as_start_not_as_run() -> None:
    cycles = CompressorCycles()
    cycles.observe(False, T0)
    cycles.observe(True, T0 + MIN)
    assert cycles.starts_between(T0, T0 + 2 * MIN) == 1
    assert cycles.runs_between(T0, T0 + 2 * MIN) == []
    assert cycles.median_run_min() is None


def test_tracker_ignores_unknown_and_unseen_start() -> None:
    cycles = CompressorCycles()
    assert cycles.observe(None, T0) is None
    assert cycles.running is None
    cycles.observe(True, T0)  # already running at the first observation
    assert cycles.observe(False, T0 + 5 * MIN) == "stop"
    assert cycles.runs == []  # its start was not seen
    assert cycles.off_since_ms == T0 + 5 * MIN


def test_tracker_gap_closes_open_run_at_last_observation() -> None:
    cycles = CompressorCycles()
    cycles.observe(False, T0)
    cycles.observe(True, T0 + MIN)
    cycles.observe(True, T0 + 5 * MIN)
    # Home Assistant was down for an hour, the compressor is off now
    assert cycles.observe(False, T0 + 65 * MIN) == "stop"
    assert cycles.runs == [(T0 + MIN, T0 + 5 * MIN)]
    # down again while running, running again: no new start is counted
    cycles.observe(True, T0 + 66 * MIN)
    cycles.observe(True, T0 + 67 * MIN)
    assert cycles.observe(True, T0 + 120 * MIN) is None
    assert cycles.runs[-1] == (T0 + 66 * MIN, T0 + 67 * MIN)
    assert cycles.run_start_ms is None


def test_tracker_prunes_and_round_trips() -> None:
    cycles = CompressorCycles()
    cycles.observe(False, T0)
    t = T0
    for _ in range(MAX_RUNS + 20):
        cycles.observe(True, t + MIN)
        cycles.observe(False, t + 2 * MIN)
        t += 2 * MIN
    assert len(cycles.runs) == MAX_RUNS
    cycles.observe(True, T0 + 3 * DAY_MS)
    cycles.observe(False, T0 + 3 * DAY_MS + MIN)
    assert cycles.runs == [(T0 + 3 * DAY_MS, T0 + 3 * DAY_MS + MIN)]  # older than 48 h dropped

    restored = CompressorCycles.from_dict(cycles.to_dict())
    assert restored == cycles
    assert CompressorCycles.from_dict({"runs": [[5, 1], "x", [1, 2]], "running": "yes"}) == (
        CompressorCycles(runs=[(1.0, 2.0)])
    )
    assert CompressorCycles.from_dict(None) == CompressorCycles()


def test_last_runs_short() -> None:
    cycles = _short_cycles(3, run_min=10)
    assert cycles.last_runs_short(3, 30)
    assert not cycles.last_runs_short(3, 10)  # not shorter than 10
    assert not cycles.last_runs_short(4, 30)  # only three runs
    assert not cycles.last_runs_short(3, 0)  # min run 0 = never short


def test_rooms_comfortable_and_too_cold() -> None:
    assert rooms_comfortable([_room(20.7), _room(21.5)])
    assert not rooms_comfortable([_room(20.69)])
    assert not rooms_comfortable([_room(None)])
    assert not rooms_comfortable([_room(15.0, target=None, mode="off")])  # nothing heated
    assert rooms_comfortable([_room(20.8), _room(10.0, target=None, mode="window")])
    assert room_too_cold([_room(20.6)])
    assert room_too_cold([_room(None)])
    assert not room_too_cold([_room(20.7), _room(10.0, target=None, mode="off")])


def test_guard_engages_at_the_end_of_a_short_run() -> None:
    cycles = _short_cycles(3, run_min=10, off_min=0)
    now = cycles.last_seen_ms
    rooms = [_room(20.8), _room(21.2)]
    kwargs = {"now_ms": now, "min_run_min": 30, "defrost": False, "boost_or_preheat": False}
    assert guard_may_engage(cycles, rooms, **kwargs)
    # comfort first: a room more than 0.3 below its target
    assert not guard_may_engage(cycles, [_room(20.6)], **kwargs)
    assert not guard_may_engage(cycles, rooms, **{**kwargs, "defrost": True})
    assert not guard_may_engage(cycles, rooms, **{**kwargs, "boost_or_preheat": True})
    # runs are long enough
    assert not guard_may_engage(cycles, rooms, **{**kwargs, "min_run_min": 10})
    # the run ended too long ago
    late = now + GUARD_ENGAGE_WINDOW_MS + MIN
    assert not guard_may_engage(cycles, rooms, **{**kwargs, "now_ms": late})
    # compressor running again
    cycles.observe(True, now + MIN)
    assert not guard_may_engage(cycles, rooms, **{**kwargs, "now_ms": now + MIN})


def test_guard_release_reasons() -> None:
    guard = CycleGuard()
    assert (
        guard_release_reason(
            guard, [_room(20.0)], now_ms=T0, boost_or_preheat=False, heat_running=False
        )
        is None
    )
    guard.engage(T0, 60)
    assert guard.until_ms == T0 + 60 * MIN
    ok = [_room(20.8)]
    assert (
        guard_release_reason(guard, ok, now_ms=T0 + MIN, boost_or_preheat=False, heat_running=False)
        is None
    )
    assert (
        guard_release_reason(
            guard, [_room(20.6)], now_ms=T0 + MIN, boost_or_preheat=False, heat_running=False
        )
        == "comfort"
    )
    assert (
        guard_release_reason(guard, ok, now_ms=T0 + MIN, boost_or_preheat=True, heat_running=False)
        == "boost"
    )
    assert (
        guard_release_reason(guard, ok, now_ms=T0 + MIN, boost_or_preheat=False, heat_running=True)
        == "heating_on"
    )
    assert (
        guard_release_reason(
            guard, ok, now_ms=T0 + 60 * MIN, boost_or_preheat=False, heat_running=False
        )
        == "max_off"
    )
    assert CycleGuard.from_dict(guard.to_dict()) == guard
    guard.release()
    assert guard == CycleGuard()
    assert CycleGuard.from_dict({"active": True, "since_ms": 5, "until_ms": 1}) == CycleGuard()
