"""Port of lib/shared/time-schedule-calculator.ts (``06:00-09:00: 22, default: 18`` schedules).

Errors are raised as ``ValueError`` with the TypeScript messages. Without a timezone the
schedule is evaluated in UTC (the Homey app process timezone). Deviation: the TS
``evaluateWithFallback`` had no timezone parameter (always UTC); here it accepts an optional
``time_zone`` that defaults to that same UTC behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
import math
import re
from typing import Any

from ..util.jscompat import js_parse_float
from ..util.time_format import TimeZoneLike, get_zoned_minute_of_day

MAX_SCHEDULE_ENTRIES = 30
_TIME_RANGE_PATTERN = re.compile(
    r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})\s*:\s*(-?[\d.]+)\Z", re.ASCII
)
_DEFAULT_PATTERN = re.compile(r"^(default|\*)\s*:\s*(-?[\d.]+)\Z", re.ASCII | re.IGNORECASE)
_SPLIT = re.compile(r"[\n,]+")


@dataclass(frozen=True, slots=True)
class TimeRangeEntry:
    """One parsed schedule range."""

    start_hour: int
    start_minute: int
    end_hour: int
    end_minute: int
    output_value: float
    is_overnight: bool
    line_number: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        out: dict[str, Any] = {
            "startHour": self.start_hour,
            "startMinute": self.start_minute,
            "endHour": self.end_hour,
            "endMinute": self.end_minute,
            "outputValue": self.output_value,
            "isOvernight": self.is_overnight,
        }
        if self.line_number is not None:
            out["lineNumber"] = self.line_number
        return out


@dataclass(frozen=True, slots=True)
class ScheduleValidationResult:
    """Result of :func:`validate_schedule`."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    parsed_entries: list[TimeRangeEntry] | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        out: dict[str, Any] = {"valid": self.valid, "errors": list(self.errors)}
        if self.parsed_entries is not None:
            out["parsedEntries"] = [e.to_dict() for e in self.parsed_entries]
        return out


def _format_time(hour: int, minute: int) -> str:
    return f"{hour:02d}:{minute:02d}"


def _validate_time_component(value: int, name: str, line_number: int, lo: int, hi: int) -> None:
    if value < lo or value > hi:
        raise ValueError(
            f"Invalid {name} at line {line_number}: {value}\n"
            f"{name[0].upper() + name[1:]} must be between {lo} and {hi}"
        )


def parse_schedule(schedule_string: object) -> list[TimeRangeEntry]:
    """Parse a schedule string; raises ``ValueError`` on bad syntax."""
    if not schedule_string or not isinstance(schedule_string, str):
        raise ValueError("Schedule definition must be a non-empty string")
    trimmed = schedule_string.strip()
    if trimmed == "":
        raise ValueError("Schedule definition cannot be empty")

    entries: list[TimeRangeEntry] = []
    for i, raw_line in enumerate(_SPLIT.split(trimmed)):
        line = raw_line.strip()
        if not line:
            continue
        line_number = i + 1
        default_match = _DEFAULT_PATTERN.match(line)
        if default_match:
            output_value = js_parse_float(default_match.group(2))
            if math.isnan(output_value):
                raise ValueError(
                    f"Invalid output value at line {line_number}: '{default_match.group(2)}'\n"
                    "Output value must be a valid number"
                )
            entries.append(TimeRangeEntry(0, 0, 23, 59, output_value, False, line_number))
            continue

        match = _TIME_RANGE_PATTERN.match(line)
        if not match:
            raise ValueError(
                f"Invalid schedule syntax at line {line_number}: '{line}'\n"
                "Expected format: 'HH:MM-HH:MM: value' or 'default: value'\n"
                "Examples: '06:00-09:00: 22', '23:00-06:00: 18', 'default: 20'"
            )
        start_hour = int(match.group(1))
        start_minute = int(match.group(2))
        end_hour = int(match.group(3))
        end_minute = int(match.group(4))
        output_value = js_parse_float(match.group(5))

        _validate_time_component(start_hour, "start hour", line_number, 0, 23)
        _validate_time_component(start_minute, "start minute", line_number, 0, 59)
        _validate_time_component(end_hour, "end hour", line_number, 0, 23)
        _validate_time_component(end_minute, "end minute", line_number, 0, 59)

        if math.isnan(output_value):
            raise ValueError(
                f"Invalid output value at line {line_number}: '{match.group(5)}'\nOutput value must be a valid number"
            )
        if start_hour == end_hour and start_minute == end_minute:
            raise ValueError(
                f"Invalid time range at line {line_number}: start and end times are identical\n"
                f"{_format_time(start_hour, start_minute)}-{_format_time(end_hour, end_minute)}\n"
                "Time ranges must have different start and end times"
            )
        is_overnight = end_hour * 60 + end_minute <= start_hour * 60 + start_minute
        entries.append(
            TimeRangeEntry(
                start_hour,
                start_minute,
                end_hour,
                end_minute,
                output_value,
                is_overnight,
                line_number,
            )
        )

    if not entries:
        raise ValueError("Schedule definition must contain at least one valid entry")
    if len(entries) > MAX_SCHEDULE_ENTRIES:
        raise ValueError(
            f"Schedule definition exceeds maximum allowed entries ({MAX_SCHEDULE_ENTRIES}).\n"
            f"Current: {len(entries)} entries. Please simplify your schedule."
        )
    return entries


def validate_schedule(schedule_string: object) -> ScheduleValidationResult:
    """Validate without raising."""
    try:
        return ScheduleValidationResult(
            valid=True, errors=[], parsed_entries=parse_schedule(schedule_string)
        )
    except ValueError as err:
        return ScheduleValidationResult(valid=False, errors=[str(err)])


def _is_time_in_range(current_minutes: int, entry: TimeRangeEntry) -> bool:
    start = entry.start_hour * 60 + entry.start_minute
    end = entry.end_hour * 60 + entry.end_minute
    if entry.is_overnight:
        return current_minutes >= start or current_minutes <= end
    return start <= current_minutes <= end


def evaluate(
    schedule_string: object, now: datetime, time_zone: TimeZoneLike | None = None
) -> float:
    """Output of the first range containing ``now``'s wall-clock time in ``time_zone`` (UTC if None)."""
    entries = parse_schedule(schedule_string)
    current_minutes = get_zoned_minute_of_day(now, time_zone if time_zone else UTC)
    for entry in entries:
        if _is_time_in_range(current_minutes, entry):
            return entry.output_value
    current = _format_time(current_minutes // 60, current_minutes % 60)
    raise ValueError(
        f"No matching time range found for current time: {current}\n"
        "Suggestion: Add 'default: <value>' as last line to provide a fallback"
    )


def evaluate_with_fallback(
    schedule_string: object,
    fallback_value: float,
    now: datetime,
    time_zone: TimeZoneLike | None = None,
) -> float:
    """:func:`evaluate` that returns ``fallback_value`` on any error."""
    try:
        return evaluate(schedule_string, now, time_zone)
    except ValueError:
        return fallback_value
