"""Heating hub pre-heat (optimum start) and its accuracy log (new in 0.8.0, no TypeScript original).

A room in mode ``auto`` that is in an eco period (its effective mode would be ``eco``: not
window / off / holiday / boost / override / away) and whose next schedule change is to comfort
within ``max_preheat_min`` starts heating to its comfort temperature early: the needed time is
``(comfort - temperature) / rate · 60`` minutes plus a 10 % margin, capped at
``max_preheat_min``. With price levels (the ``price_aware`` setting) a start outside a cheap hour
moves back to the start of the latest cheap hour before it, still no earlier than
``max_preheat_min`` before the change. 0.12.0: levels are a :class:`.price.PriceTimeline` at the
price source's native resolution (half-hour Octopus slots, dispatch windows); "the latest cheap
hour" is the last hour of the latest cheap run before the start (its start when the run is
shorter), so a slot is only ever treated as cheap when it is; a ``{UTC hour start: level}``
mapping still works and gives exactly the 0.8.0 result. Once started, pre-heat stays on until
the change (the latch avoids switching off as the room warms and the needed time shrinks).

Accuracy log (last 20 per room): for every comfort period start of an auto room that was
watched (eligible during the pre-heat window), ``{change_ms, reached_ms, minutes_late}``:
reached is the time the room got to comfort - 0.2 °C (and stayed there until the change; at
most ``max_preheat_min`` before it) or, when it was not there at the change, the time it got
there within 2 h; ``minutes_late`` is negative when early, None when not reached in 2 h. A
comfort start that does not take effect (away, override, window...) is not logged.
Time is injected as epoch milliseconds; schedule changes are real instants, so DST days work.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import math
from typing import Any, Final

from ..util.jscompat import js_round
from .price import CHEAP, HOUR_MS, PriceTimeline

MINUTE_MS: Final = 60_000
PREHEAT_MARGIN: Final = 1.1
REACHED_MARGIN_C: Final = 0.2
LATE_WINDOW_MS: Final = 2 * HOUR_MS
MAX_ACCURACY: Final = 20


def needed_minutes(comfort: float, temperature: float, rate_c_per_h: float) -> float:
    """Minutes to warm from ``temperature`` to ``comfort`` (+10 %, >= 0)."""
    if rate_c_per_h <= 0:
        return 0.0
    return max(0.0, (comfort - temperature) / rate_c_per_h * 60 * PREHEAT_MARGIN)


def preheat_start_ms(
    change_ms: float,
    needed_min: float,
    max_preheat_min: float,
    levels: PriceTimeline | Mapping[int, str] | None = None,
) -> float:
    """When to start pre-heating for a comfort change at ``change_ms``."""
    earliest = change_ms - max_preheat_min * MINUTE_MS
    start = max(earliest, change_ms - needed_min * MINUTE_MS)
    if not levels or start >= change_ms:
        return start
    timeline = (
        levels if isinstance(levels, PriceTimeline) else PriceTimeline.from_hour_levels(levels)
    )
    if timeline.level_at(start) == CHEAP:
        return start
    run = timeline.latest_cheap_before(start, earliest)
    if run is None:
        return start
    run_start, run_end = run
    return max(run_start, run_end - HOUR_MS, earliest)


@dataclass(slots=True)
class PreheatState:
    """Pre-heat latch of one room (not persisted)."""

    for_change_ms: float | None = None
    start_ms: float | None = None
    active: bool = False

    def reset(self) -> None:
        """No upcoming pre-heat."""
        self.for_change_ms = self.start_ms = None
        self.active = False

    def update(self, now_ms: float, change_ms: float | None, start_ms: float | None) -> bool:
        """Plan / latch pre-heat for ``change_ms`` (None = not eligible); return active."""
        if change_ms is None or start_ms is None or now_ms >= change_ms:
            self.reset()
            return False
        if change_ms != self.for_change_ms:
            self.for_change_ms = change_ms
            self.active = False
        if not self.active:
            self.start_ms = start_ms
            self.active = now_ms >= start_ms
        return self.active


@dataclass(slots=True, frozen=True)
class AccuracyEntry:
    """How well a room reached comfort at a comfort period start."""

    change_ms: float
    reached_ms: float | None
    minutes_late: float | None

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form (epoch ms)."""
        return {
            "change_ms": self.change_ms,
            "reached_ms": self.reached_ms,
            "minutes_late": self.minutes_late,
        }

    @classmethod
    def from_dict(cls, data: Any) -> AccuracyEntry | None:
        """Lenient restore (None when unusable)."""
        if not isinstance(data, Mapping):
            return None
        change = _finite(data.get("change_ms"))
        if change is None:
            return None
        return cls(change, _finite(data.get("reached_ms")), _finite(data.get("minutes_late")))


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


@dataclass(slots=True)
class AccuracyLog:
    """Accuracy entries of one room plus the change being watched (runtime only)."""

    entries: list[AccuracyEntry] = field(default_factory=list)
    watch_ms: float | None = None
    comfort: float = 0.0
    warm_since_ms: float | None = None
    pending_ms: float | None = None

    def to_list(self) -> list[dict[str, Any]]:
        """Return the persisted entries."""
        return [entry.to_dict() for entry in self.entries]

    @classmethod
    def from_list(cls, data: Any) -> AccuracyLog:
        """Lenient restore."""
        log = cls()
        if isinstance(data, list):
            log.entries = [e for item in data if (e := AccuracyEntry.from_dict(item)) is not None]
            del log.entries[:-MAX_ACCURACY]
        return log

    def reset(self) -> None:
        """Forget the entries and what is watched."""
        self.entries.clear()
        self.watch_ms = self.warm_since_ms = self.pending_ms = None

    def _record(self, change_ms: float, reached_ms: float | None) -> AccuracyEntry:
        late = js_round((reached_ms - change_ms) / MINUTE_MS) if reached_ms is not None else None
        entry = AccuracyEntry(change_ms, reached_ms, late)
        self.entries.append(entry)
        del self.entries[:-MAX_ACCURACY]
        return entry

    def observe(
        self,
        now_ms: float,
        *,
        temperature: float | None,
        upcoming_change_ms: float | None,
        comfort: float,
        in_comfort: bool,
    ) -> AccuracyEntry | None:
        """Track one evaluation; return the entry recorded now, if any.

        ``upcoming_change_ms`` is the next comfort change while the room is eligible and within
        the pre-heat window (else None); ``in_comfort`` whether the room's effective mode is
        ``comfort`` now.
        """
        recorded: AccuracyEntry | None = None
        threshold = self.comfort - REACHED_MARGIN_C
        if self.pending_ms is not None:
            if in_comfort and temperature is not None and temperature >= threshold:
                recorded = self._record(self.pending_ms, now_ms)
                self.pending_ms = None
            elif now_ms >= self.pending_ms + LATE_WINDOW_MS or not in_comfort:
                recorded = self._record(self.pending_ms, None)
                self.pending_ms = None
        if self.watch_ms is not None and now_ms >= self.watch_ms:
            change = self.watch_ms
            warm_since = self.warm_since_ms
            self.watch_ms = self.warm_since_ms = None
            if in_comfort:
                if temperature is not None and temperature >= threshold:
                    recorded = self._record(
                        change, warm_since if warm_since is not None else change
                    )
                else:
                    self.pending_ms = change
        if upcoming_change_ms is None or upcoming_change_ms <= now_ms:
            if self.watch_ms is not None and now_ms < self.watch_ms:
                self.watch_ms = self.warm_since_ms = None  # no longer eligible
            return recorded
        if upcoming_change_ms != self.watch_ms:
            self.watch_ms = upcoming_change_ms
            self.warm_since_ms = None
        self.comfort = comfort
        if temperature is not None and temperature >= comfort - REACHED_MARGIN_C:
            if self.warm_since_ms is None:
                self.warm_since_ms = now_ms
        elif temperature is not None:
            self.warm_since_ms = None
        return recorded
