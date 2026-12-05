"""Compressor cycle tracker and cycle guard (new in 0.10.0, no TypeScript original).

:class:`CompressorCycles` records compressor runs from the heat pump's *compressor running*
state (since 0.11.0 the compressor frequency > 0, DPS 27 only without a frequency: see
``AdlarCoordinator.compressor_running``): completed runs ``(start_ms, end_ms)`` of the last 48 hours
(at most :data:`MAX_RUNS`), the current run and the current off period. A run whose start was
not seen (the compressor already ran at the first observation) is not recorded. After a gap
of more than :data:`OBSERVATION_GAP_MS` without observations (Home Assistant was stopped) an
open run is closed at the last observation.

Cycle guard (:class:`CycleGuard`, setting ``cycle_guard``): when the last
:data:`GUARD_SHORT_RUNS` completed runs were each shorter than ``min_run_min`` and every
heated room is at most :data:`GUARD_COMFORT_MARGIN_C` below its target, the hub keeps space
heating off at the end of a run (:func:`guard_may_engage`, the stop must lie within
:data:`GUARD_ENGAGE_WINDOW_MS`) until a room drops more than the margin below its target, a
room boosts / pre-heats, the user switches heating on, or ``cycle_guard_max_off_min`` has
passed (:func:`guard_release_reason`). Short cycles become fewer, longer ones while the rooms
coast on the house's thermal mass; comfort always wins.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Final

from ..util.jscompat import js_round_to
from .room import RoomState

DAY_MS: Final = 86_400_000
RETENTION_MS: Final = 2 * DAY_MS
MAX_RUNS: Final = 400
OBSERVATION_GAP_MS: Final = 10 * 60_000
MEDIAN_RUNS: Final = 10

GUARD_SHORT_RUNS: Final = 3
GUARD_COMFORT_MARGIN_C: Final = 0.3
GUARD_ENGAGE_WINDOW_MS: Final = 15 * 60_000

type Run = tuple[float, float]


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


@dataclass(slots=True)
class CompressorCycles:
    """Compressor runs (persisted lightly: completed runs, current run start, last seen).

    ``running`` is the last observed state (None before the first observation),
    ``run_start_ms`` the start of the current run (None while off or when its start was not
    seen) and ``off_since_ms`` the end of the last run (None while running / unknown).
    """

    runs: list[Run] = field(default_factory=list)
    running: bool | None = None
    run_start_ms: float | None = None
    off_since_ms: float | None = None
    last_seen_ms: float = 0

    # ---------------------------------------------------------------- observation

    def observe(self, running: bool | None, now_ms: float) -> str | None:
        """Record the compressor state; returns ``"start"`` / ``"stop"`` on a transition."""
        if running is None:
            return None
        gap = self.last_seen_ms > 0 and now_ms - self.last_seen_ms > OBSERVATION_GAP_MS
        previous_seen = self.last_seen_ms
        self.last_seen_ms = now_ms
        if self.running is None:
            self.running = running
            self.run_start_ms = None
            self.off_since_ms = None
            return None
        if gap and self.running:
            # stopped observing while it ran: close the run at the last observation
            self._close_run(previous_seen)
            self.running = False
            if not running:
                return "stop"
            self.running = True
            self.run_start_ms = None  # start not seen
            return None
        if running == self.running:
            return None
        self.running = running
        if running:
            self.run_start_ms = now_ms
            self.off_since_ms = None
            self._prune(now_ms)
            return "start"
        self._close_run(now_ms)
        self._prune(now_ms)
        return "stop"

    def _close_run(self, end_ms: float) -> None:
        if self.run_start_ms is not None and end_ms > self.run_start_ms:
            self.runs.append((self.run_start_ms, end_ms))
        self.run_start_ms = None
        self.off_since_ms = end_ms

    def _prune(self, now_ms: float) -> None:
        cutoff = now_ms - RETENTION_MS
        self.runs = [run for run in self.runs if run[1] >= cutoff][-MAX_RUNS:]

    # ---------------------------------------------------------------- queries

    def starts_between(self, start_ms: float, end_ms: float) -> int:
        """Compressor starts in ``[start_ms, end_ms)`` (completed runs and the current one)."""
        count = sum(1 for run in self.runs if start_ms <= run[0] < end_ms)
        if self.run_start_ms is not None and start_ms <= self.run_start_ms < end_ms:
            count += 1
        return count

    def runs_between(self, start_ms: float, end_ms: float) -> list[Run]:
        """Completed runs ``(start_ms, end_ms)`` that started in ``[start_ms, end_ms)``."""
        return [run for run in self.runs if start_ms <= run[0] < end_ms]

    def run_minutes(self, count: int = MEDIAN_RUNS) -> list[float]:
        """Durations of the last ``count`` completed runs (minutes, oldest first)."""
        return [(end - start) / 60_000 for start, end in self.runs[-count:]]

    def off_minutes(self, count: int = MEDIAN_RUNS) -> list[float]:
        """Off periods between the last ``count + 1`` completed runs (minutes, oldest first)."""
        recent = self.runs[-(count + 1) :]
        return [
            (recent[i + 1][0] - recent[i][1]) / 60_000
            for i in range(len(recent) - 1)
            if recent[i + 1][0] >= recent[i][1]
        ]

    def median_run_min(self) -> float | None:
        """Median duration of the last 10 runs (minutes), None without runs."""
        values = self.run_minutes()
        return js_round_to(median(values), 1) if values else None

    def median_off_min(self) -> float | None:
        """Median off period between the last 10 runs (minutes), None without two runs."""
        values = self.off_minutes()
        return js_round_to(median(values), 1) if values else None

    def last_runs_short(self, count: int, min_run_min: float) -> bool:
        """Return whether the last ``count`` completed runs were each shorter than ``min_run_min``."""
        if count <= 0 or min_run_min <= 0 or len(self.runs) < count:
            return False
        return all(minutes < min_run_min for minutes in self.run_minutes(count))

    def to_status(self) -> dict[str, Any]:
        """``{starts_24h, starts_2h, median_run_min, median_off_min, running, ...}``.

        Counted back from the last observation (observed at least every minute).
        """
        now = self.last_seen_ms
        return {
            "running": self.running,
            "starts_24h": self.starts_between(now - DAY_MS, now + 1) if now else 0,
            "starts_2h": self.starts_between(now - 2 * 3_600_000, now + 1) if now else 0,
            "median_run_min": self.median_run_min(),
            "median_off_min": self.median_off_min(),
            "run_started_ms": self.run_start_ms,
            "off_since_ms": self.off_since_ms,
        }

    # ---------------------------------------------------------------- persistence

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {
            "runs": [[start, end] for start, end in self.runs],
            "running": self.running,
            "run_start_ms": self.run_start_ms,
            "off_since_ms": self.off_since_ms,
            "last_seen_ms": self.last_seen_ms,
        }

    @classmethod
    def from_dict(cls, data: Any) -> CompressorCycles:
        """Lenient restore."""
        cycles = cls()
        if not isinstance(data, Mapping):
            return cycles
        raw_runs = data.get("runs")
        if isinstance(raw_runs, list):
            for raw in raw_runs:
                if isinstance(raw, (list, tuple)) and len(raw) == 2:
                    start, end = _num(raw[0]), _num(raw[1])
                    if start is not None and end is not None and end > start:
                        cycles.runs.append((start, end))
            cycles.runs.sort()
            cycles.runs = cycles.runs[-MAX_RUNS:]
        running = data.get("running")
        cycles.running = running if isinstance(running, bool) else None
        cycles.run_start_ms = _num(data.get("run_start_ms")) if cycles.running else None
        cycles.off_since_ms = _num(data.get("off_since_ms")) if cycles.running is False else None
        cycles.last_seen_ms = _num(data.get("last_seen_ms")) or 0
        return cycles


# -------------------------------------------------------------------- cycle guard


@dataclass(slots=True)
class CycleGuard:
    """Cycle guard state (persisted): holding space heating off since / until (epoch ms)."""

    active: bool = False
    since_ms: float = 0
    until_ms: float = 0

    def engage(self, now_ms: float, max_off_min: float) -> None:
        """Start holding heating off for at most ``max_off_min``."""
        self.active = True
        self.since_ms = now_ms
        self.until_ms = now_ms + max_off_min * 60_000

    def release(self) -> None:
        """Stop holding."""
        self.active = False
        self.since_ms = 0
        self.until_ms = 0

    def to_dict(self) -> dict[str, Any]:
        """JSON form."""
        return {"active": self.active, "since_ms": self.since_ms, "until_ms": self.until_ms}

    @classmethod
    def from_dict(cls, data: Any) -> CycleGuard:
        """Lenient restore."""
        guard = cls()
        if not isinstance(data, Mapping) or data.get("active") is not True:
            return guard
        since, until = _num(data.get("since_ms")), _num(data.get("until_ms"))
        if since is None or until is None or until <= since:
            return guard
        guard.active, guard.since_ms, guard.until_ms = True, since, until
        return guard


def rooms_comfortable(rooms: Sequence[RoomState]) -> bool:
    """At least one heated room, all temperatures known, none below target − 0.3 °C."""
    heated = [room for room in rooms if room.heated]
    if not heated:
        return False
    return all(
        room.temperature is not None
        and room.target is not None
        and room.temperature >= js_round_to(room.target - GUARD_COMFORT_MARGIN_C, 2)
        for room in heated
    )


def room_too_cold(rooms: Sequence[RoomState]) -> bool:
    """Return whether a heated room is > 0.3 °C below its target (or has no temperature)."""
    for room in rooms:
        if not room.heated:
            continue
        if room.temperature is None or room.target is None:
            return True
        if room.temperature < js_round_to(room.target - GUARD_COMFORT_MARGIN_C, 2):
            return True
    return False


def guard_may_engage(
    cycles: CompressorCycles,
    rooms: Sequence[RoomState],
    *,
    now_ms: float,
    min_run_min: float,
    defrost: bool,
    boost_or_preheat: bool,
) -> bool:
    """Whether the guard should hold heating off now (at the end of a run).

    The compressor stopped within the last 15 minutes after at least three short runs in a
    row, no defrost runs, no room boosts / pre-heats and every heated room is comfortable.
    The caller checks that the hub may switch heating off (heating on, ``min_run`` passed).
    """
    if defrost or boost_or_preheat or cycles.running is not False:
        return False
    if cycles.off_since_ms is None or now_ms - cycles.off_since_ms > GUARD_ENGAGE_WINDOW_MS:
        return False
    if not cycles.last_runs_short(GUARD_SHORT_RUNS, min_run_min):
        return False
    return rooms_comfortable(rooms)


def guard_release_reason(
    guard: CycleGuard,
    rooms: Sequence[RoomState],
    *,
    now_ms: float,
    boost_or_preheat: bool,
    heat_running: bool | None,
) -> str | None:
    """Why an active guard ends now (``comfort`` / ``boost`` / ``max_off`` / ``heating_on``)."""
    if not guard.active:
        return None
    if room_too_cold(rooms):
        return "comfort"
    if boost_or_preheat:
        return "boost"
    if heat_running:
        return "heating_on"
    if now_ms >= guard.until_ms:
        return "max_off"
    return None
