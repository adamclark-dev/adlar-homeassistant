"""Port of lib/shared/utils/time-format.ts (wall-clock helpers in a configured timezone).

All functions take an aware ``datetime`` (any zone; it is treated as an instant) and a
timezone given as ``zoneinfo.ZoneInfo`` or an IANA name. Instants are truncated to whole
milliseconds like a JS ``Date``. Returned instants are aware UTC datetimes.

``resolve_homey_timezone`` became :func:`resolve_timezone` (no Homey object): an empty or
missing name falls back to the given default (the TS falls back to the process zone, UTC).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from functools import lru_cache
import math
from typing import TypedDict
from zoneinfo import ZoneInfo

TimeZoneLike = tzinfo | str

_MONTHS_SHORT = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class ZonedDate(TypedDict):
    """Calendar date in a timezone (month 1-12)."""

    year: int
    month: int
    day: int


@dataclass(frozen=True, slots=True)
class ZonedParts:
    """Wall-clock date and time of an instant in a timezone (month 1-12)."""

    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int


@lru_cache(maxsize=64)
def _zone_by_name(name: str) -> tzinfo:
    if name.upper() == "UTC":
        return UTC
    return ZoneInfo(name)


def to_tzinfo(time_zone: TimeZoneLike | None) -> tzinfo:
    """Resolve a timezone argument (``None`` → UTC)."""
    if time_zone is None:
        return UTC
    if isinstance(time_zone, str):
        return _zone_by_name(time_zone)
    return time_zone


def resolve_timezone(name: str | None, fallback: str = "UTC") -> str:
    """Return ``name`` when set, otherwise ``fallback`` (TS: ``resolveHomeyTimezone``)."""
    return name or fallback


def epoch_ms(date: datetime) -> int:
    """Milliseconds since the epoch of an aware datetime (like ``Date.getTime()``)."""
    delta = date - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1000 + delta.microseconds // 1000


def from_epoch_ms(ms: float) -> datetime:
    """Aware UTC datetime for epoch milliseconds (like ``new Date(ms)``)."""
    return _EPOCH + timedelta(milliseconds=int(ms))


def get_zoned_parts(date: datetime, time_zone: TimeZoneLike) -> ZonedParts:
    """Wall-clock parts of an instant in ``time_zone``."""
    local = date.astimezone(to_tzinfo(time_zone))
    return ZonedParts(local.year, local.month, local.day, local.hour, local.minute, local.second)


def format_hour_minute(date: datetime, time_zone: TimeZoneLike) -> str:
    """Format as ``HH:MM`` (24 h) in ``time_zone``."""
    p = get_zoned_parts(date, time_zone)
    return f"{p.hour:02d}:{p.minute:02d}"


def format_day_month_time(date: datetime, time_zone: TimeZoneLike) -> str:
    """Format as ``D-Mon HH:MM`` in ``time_zone``."""
    p = get_zoned_parts(date, time_zone)
    return f"{p.day}-{_MONTHS_SHORT[p.month - 1]} {p.hour:02d}:{p.minute:02d}"


def format_date_time_minutes(date: datetime, time_zone: TimeZoneLike) -> str:
    """Format as ``YYYY-MM-DD HH:MM`` in ``time_zone``."""
    p = get_zoned_parts(date, time_zone)
    return f"{p.year}-{p.month:02d}-{p.day:02d} {p.hour:02d}:{p.minute:02d}"


def get_zoned_minute_of_day(date: datetime, time_zone: TimeZoneLike) -> int:
    """Wall-clock minutes since local midnight (0-1439)."""
    p = get_zoned_parts(date, time_zone)
    return p.hour * 60 + p.minute


def get_zoned_date(date: datetime, time_zone: TimeZoneLike) -> ZonedDate:
    """Wall-clock calendar date (month 1-12)."""
    p = get_zoned_parts(date, time_zone)
    return {"year": p.year, "month": p.month, "day": p.day}


def _date_utc_ms(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> int:
    """``Date.UTC`` with month 1-12 and overflow normalisation of month/day/hour/minute."""
    month0 = month - 1
    year += month0 // 12
    month0 %= 12
    base = datetime(year, month0 + 1, 1, tzinfo=UTC)
    return epoch_ms(base) + ((((day - 1) * 24 + hour) * 60 + minute) * 60 + second) * 1000


def _timezone_offset_ms(instant_ms: int, time_zone: TimeZoneLike) -> int:
    p = get_zoned_parts(from_epoch_ms(instant_ms), time_zone)
    wall_as_utc = _date_utc_ms(p.year, p.month, p.day, p.hour, p.minute, p.second)
    instant = (instant_ms // 1000) * 1000
    return wall_as_utc - instant


def zoned_time_to_utc(
    year: int, month: int, day: int, hour: int, minute: int, time_zone: TimeZoneLike
) -> datetime:
    """Convert a wall-clock time in ``time_zone`` to an instant (month 1-12).

    Day/month overflow is normalised. A non-existent time (spring-forward gap) resolves to
    the time after the gap; an ambiguous time resolves like the TS two-pass algorithm.
    """
    wall_as_utc = _date_utc_ms(year, month, day, hour, minute)
    first_guess = wall_as_utc - _timezone_offset_ms(wall_as_utc, time_zone)
    return from_epoch_ms(wall_as_utc - _timezone_offset_ms(first_guess, time_zone))


def start_of_local_day(date: datetime, time_zone: TimeZoneLike) -> datetime:
    """Instant of local 00:00 of the day containing ``date``."""
    p = get_zoned_parts(date, time_zone)
    return zoned_time_to_utc(p.year, p.month, p.day, 0, 0, time_zone)


def next_local_midnight(date: datetime, time_zone: TimeZoneLike) -> datetime:
    """First local midnight strictly after ``date``."""
    p = get_zoned_parts(date, time_zone)
    return zoned_time_to_utc(p.year, p.month, p.day + 1, 0, 0, time_zone)


def next_local_time(hour: int, minute: int, time_zone: TimeZoneLike, now: datetime) -> datetime:
    """Next occurrence of local ``HH:MM`` strictly after ``now``."""
    p = get_zoned_parts(now, time_zone)
    today = zoned_time_to_utc(p.year, p.month, p.day, hour, minute, time_zone)
    if epoch_ms(today) > epoch_ms(now):
        return today
    return zoned_time_to_utc(p.year, p.month, p.day + 1, hour, minute, time_zone)


def get_zoned_hour(date: datetime, time_zone: TimeZoneLike) -> float:
    """Wall-clock hour as a fraction (14.5 = 14:30)."""
    p = get_zoned_parts(date, time_zone)
    return p.hour + p.minute / 60


def get_solar_hour(date: datetime, longitude: float) -> float:
    """Mean solar time in hours at ``longitude`` (equation of time ignored)."""
    utc = date.astimezone(UTC)
    hours = utc.hour + utc.minute / 60
    return math.fmod(math.fmod(hours + longitude / 15, 24) + 24, 24)
