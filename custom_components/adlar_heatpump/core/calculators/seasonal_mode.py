"""Port of lib/shared/seasonal-mode-calculator.ts (heating season Oct 1 - May 15, EN 14825).

The TS used the process-local date parts (UTC on Homey). Here the timezone is a parameter
that defaults to UTC, so the default behaviour is identical; pass the HA timezone to use
local calendar dates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import math
from typing import Any, Literal

from ..util.time_format import TimeZoneLike, epoch_ms, get_zoned_parts, zoned_time_to_utc

SeasonalMode = Literal["heating", "cooling", "auto"]

HEATING_SEASON_START_MONTH = 10
HEATING_SEASON_START_DAY = 1
HEATING_SEASON_END_MONTH = 5
HEATING_SEASON_END_DAY = 15
MS_PER_DAY = 24 * 60 * 60 * 1000


@dataclass(frozen=True, slots=True)
class SeasonalModeResult:
    """Seasonal mode information for a date."""

    mode: SeasonalMode
    is_heating_season: bool
    is_cooling_season: bool
    month: int
    day: int
    days_until_season_change: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        out: dict[str, Any] = {
            "mode": self.mode,
            "isHeatingSeason": self.is_heating_season,
            "isCoolingSeason": self.is_cooling_season,
            "month": self.month,
            "day": self.day,
        }
        if self.days_until_season_change is not None:
            out["daysUntilSeasonChange"] = self.days_until_season_change
        return out


def is_heating_season(date: datetime, time_zone: TimeZoneLike = UTC) -> bool:
    """Return True from October 1 through May 15 (inclusive)."""
    p = get_zoned_parts(date, time_zone)
    if p.month >= HEATING_SEASON_START_MONTH:
        return True
    if p.month < HEATING_SEASON_END_MONTH:
        return True
    if p.month == HEATING_SEASON_END_MONTH:
        return p.day <= HEATING_SEASON_END_DAY
    return False


def is_cooling_season(date: datetime, time_zone: TimeZoneLike = UTC) -> bool:
    """Return True from May 16 through September 30."""
    return not is_heating_season(date, time_zone)


def get_seasonal_mode(date: datetime, time_zone: TimeZoneLike = UTC) -> SeasonalMode:
    """``heating`` or ``cooling``."""
    return "heating" if is_heating_season(date, time_zone) else "cooling"


def get_days_until_season_change(date: datetime, time_zone: TimeZoneLike = UTC) -> int:
    """Days (rounded up) until the next season change (local midnight of May 16 or Oct 1)."""
    p = get_zoned_parts(date, time_zone)
    if is_heating_season(date, time_zone):
        year = p.year if p.month <= HEATING_SEASON_END_MONTH else p.year + 1
        nxt = zoned_time_to_utc(
            year, HEATING_SEASON_END_MONTH, HEATING_SEASON_END_DAY + 1, 0, 0, time_zone
        )
    else:
        nxt = zoned_time_to_utc(
            p.year, HEATING_SEASON_START_MONTH, HEATING_SEASON_START_DAY, 0, 0, time_zone
        )
    diff_ms = epoch_ms(nxt) - epoch_ms(date)
    return math.ceil(diff_ms / MS_PER_DAY)


def get_current_season(date: datetime, time_zone: TimeZoneLike = UTC) -> SeasonalModeResult:
    """Complete seasonal information for ``date``."""
    heating = is_heating_season(date, time_zone)
    p = get_zoned_parts(date, time_zone)
    return SeasonalModeResult(
        mode="heating" if heating else "cooling",
        is_heating_season=heating,
        is_cooling_season=not heating,
        month=p.month,
        day=p.day,
        days_until_season_change=get_days_until_season_change(date, time_zone),
    )


def is_near_season_boundary(
    date: datetime, days_threshold: float = 7, time_zone: TimeZoneLike = UTC
) -> bool:
    """Return True when the season changes within ``days_threshold`` days."""
    return get_days_until_season_change(date, time_zone) <= days_threshold


def format_season_info(result: SeasonalModeResult, language: str = "en") -> str:
    """Human-readable text (``en``/``nl`` as in the TS; other languages fall back to English)."""
    if result.is_heating_season:
        name = "Verwarmingsseizoen" if language == "nl" else "Heating season"
    else:
        name = "Koelseizoen" if language == "nl" else "Cooling season"
    days = (
        f"nog {result.days_until_season_change} dagen"
        if language == "nl"
        else f"{result.days_until_season_change} days remaining"
    )
    return f"{name} ({days})"
