"""Heating hub week schedules (new in 0.7.0, no TypeScript original).

A schedule lists comfort periods per weekday (``"HH:MM"`` start / end, ``"24:00"`` allowed as
end); outside a period a room in ``auto`` mode uses its eco temperature. Periods are wall-clock
times in the house time zone (injected, a ``ZoneInfo``): they are evaluated on the local time
of the instant, so DST transitions shift nothing. :func:`next_change` returns the first instant
the scheduled mode really changes, including changes caused by a DST transition (a period
start inside the spring-forward gap takes effect at the transition).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta, tzinfo
import itertools
import re
from typing import Any, Final

from .errors import HubValidationError

DAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_PERIODS_PER_DAY: Final = 6
DAY_MINUTES: Final = 24 * 60
SCAN_DAYS: Final = 8  # today + the 7 following local days (a weekly schedule repeats)

_TIME = re.compile(r"^(\d{2}):(\d{2})$")


def parse_time(name: str, value: Any, *, end: bool = False) -> int:
    """``"HH:MM"`` -> minutes after midnight (``"24:00"`` only as an end)."""
    if not isinstance(value, str) or not (match := _TIME.match(value)):
        raise HubValidationError(name, f"invalid time {value!r}, use HH:MM")
    hour, minute = int(match[1]), int(match[2])
    minutes = hour * 60 + minute
    if minute > 59 or minutes > DAY_MINUTES or (minutes == DAY_MINUTES and not end):
        raise HubValidationError(name, f"invalid time {value!r}")
    return minutes


def format_time(minutes: int) -> str:
    """Minutes after midnight -> ``"HH:MM"``."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass(slots=True, frozen=True)
class Period:
    """One comfort period (minutes after local midnight, ``start < end <= 1440``)."""

    start: int
    end: int

    def to_dict(self) -> dict[str, str]:
        """JSON form."""
        return {"start": format_time(self.start), "end": format_time(self.end)}


@dataclass(slots=True)
class Schedule:
    """Comfort periods per weekday (sorted, non-overlapping)."""

    days: dict[str, list[Period]] = field(default_factory=lambda: {day: [] for day in DAYS})

    @property
    def empty(self) -> bool:
        """No period on any day."""
        return not any(self.days.values())

    def to_dict(self) -> dict[str, list[dict[str, str]]]:
        """JSON form: every weekday key, a list of ``{start, end}``."""
        return {day: [period.to_dict() for period in self.days.get(day, [])] for day in DAYS}

    @classmethod
    def parse(cls, data: Any) -> Schedule:
        """Strict parse (missing days = no period); periods are sorted."""
        if data is None:
            return cls()
        if not isinstance(data, Mapping):
            raise HubValidationError("schedule", "must be an object")
        unknown = set(data) - set(DAYS)
        if unknown:
            raise HubValidationError("schedule", f"unknown day {sorted(unknown)[0]!r}")
        days: dict[str, list[Period]] = {}
        for day in DAYS:
            raw = data.get(day) or []
            name = f"schedule.{day}"
            if not isinstance(raw, list):
                raise HubValidationError(name, "must be a list")
            if len(raw) > MAX_PERIODS_PER_DAY:
                raise HubValidationError(name, f"at most {MAX_PERIODS_PER_DAY} periods")
            periods: list[Period] = []
            for item in raw:
                if isinstance(item, Period):
                    period = item
                else:
                    if not isinstance(item, Mapping):
                        raise HubValidationError(name, "a period must be {start, end}")
                    period = Period(
                        parse_time(name, item.get("start")),
                        parse_time(name, item.get("end"), end=True),
                    )
                if period.end <= period.start:
                    raise HubValidationError(name, "a period must end after it starts")
                periods.append(period)
            periods.sort(key=lambda period: period.start)
            for before, after in itertools.pairwise(periods):
                if after.start < before.end:
                    raise HubValidationError(
                        name,
                        f"periods {format_time(before.start)}-{format_time(before.end)} and "
                        f"{format_time(after.start)}-{format_time(after.end)} overlap",
                    )
            days[day] = periods
        return cls(days)


def scheduled_mode(schedule: Schedule, now: datetime, tz: tzinfo) -> str:
    """``comfort`` inside a period (local wall-clock time), else ``eco``."""
    local = now.astimezone(tz)
    minute = local.hour * 60 + local.minute
    periods = schedule.days.get(DAYS[local.weekday()], [])
    return "comfort" if any(p.start <= minute < p.end for p in periods) else "eco"


def _local_instants(day: datetime, minutes: int, tz: tzinfo) -> list[datetime]:
    """UTC instants of a local wall time on a local date (0 in a gap, 2 in a fold)."""
    base = datetime.combine(day.date(), time(0)) + timedelta(minutes=minutes)
    result: list[datetime] = []
    for fold in (0, 1):
        local = base.replace(tzinfo=tz, fold=fold)
        instant = local.astimezone(UTC)
        back = instant.astimezone(tz).replace(tzinfo=None)
        if back == base and instant not in result:
            result.append(instant)
    return result


def _transitions(start: datetime, end: datetime, tz: tzinfo) -> list[datetime]:
    """UTC offset changes of ``tz`` between two UTC instants (to the second)."""
    result: list[datetime] = []
    step = timedelta(hours=1)
    lo = start
    while lo < end:
        hi = min(lo + step, end)
        if lo.astimezone(tz).utcoffset() != hi.astimezone(tz).utcoffset():
            a, b = lo, hi
            while b - a > timedelta(seconds=1):
                mid = a + (b - a) / 2
                if mid.astimezone(tz).utcoffset() == a.astimezone(tz).utcoffset():
                    a = mid
                else:
                    b = mid
            result.append(b.replace(microsecond=0))
        lo = hi
    return result


def next_change(schedule: Schedule, now: datetime, tz: tzinfo) -> tuple[datetime, str] | None:
    """First instant after ``now`` where the scheduled mode changes, and the new mode.

    Scans today and the following 7 local days; None when the mode never changes (no period,
    or comfort all week). The instant is an aware UTC ``datetime``.
    """
    if schedule.empty:
        return None
    now = now.astimezone(UTC)
    current = scheduled_mode(schedule, now, tz)
    local_today = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    candidates: set[datetime] = set()
    for offset in range(SCAN_DAYS + 1):
        day = (local_today.replace(tzinfo=None) + timedelta(days=offset)).replace(tzinfo=tz)
        boundaries = {0}
        for period in schedule.days.get(DAYS[day.weekday()], []):
            boundaries.update((period.start, period.end))
        for minutes in boundaries:
            candidates.update(_local_instants(day, minutes, tz))
    horizon = now + timedelta(days=SCAN_DAYS + 1)
    candidates.update(_transitions(now, horizon, tz))
    for instant in sorted(c for c in candidates if now < c <= horizon):
        mode = scheduled_mode(schedule, instant, tz)
        if mode != current:
            return instant, mode
    return None
