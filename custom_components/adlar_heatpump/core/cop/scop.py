"""Port of lib/tuya/services/scop-calculator.ts (EN 14825 style seasonal COP).

Deviations from the TypeScript:
- Time is injected (``now_ms``) instead of ``Date.now()`` / ``new Date()``.
- Calendar maths (day of year, season year, date strings) use UTC, exactly like the TS
  running in Homey's UTC process.
State is kept in the TS persistence shape (``export_data`` / ``import_data``) so it can be
stored as-is.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
import logging
import math
from typing import Any, Final

from ..util.jscompat import js_round

_LOGGER = logging.getLogger(__name__)

DAY_MS: Final = 24 * 60 * 60 * 1000

SCOP_SEASON_START_DAY: Final = 274  # Oct 1st
SCOP_SEASON_END_DAY: Final = 135  # May 15th
SCOP_METHOD_WEIGHTS: Final = {
    "direct_thermal": 1.0,
    "power_module": 0.95,
    "refrigerant_circuit": 0.90,
    "carnot_estimation": 0.85,
    "valve_correlation": 0.75,
    "temperature_difference": 0.60,
}
SCOP_QUALITY_REQUIREMENTS: Final = {
    "HIGH_QUALITY_HOURS_MIN": 400,
    "METHOD3_MAX_CONTRIBUTION": 0.30,
    "MIN_DATA_COVERAGE": 0.70,
    "HIGH_CONFIDENCE_THRESHOLD": 0.80,
    "MEDIUM_CONFIDENCE_THRESHOLD": 0.50,
}
SCOP_TEMPERATURE_BINS: Final[tuple[dict[str, Any], ...]] = (
    {"temp": -10, "hours": 1, "load_ratio": 0.88, "bin_name": "extreme_cold"},
    {"temp": -7, "hours": 25, "load_ratio": 0.78, "bin_name": "very_cold"},
    {"temp": 2, "hours": 167, "load_ratio": 0.55, "bin_name": "cold"},
    {"temp": 7, "hours": 250, "load_ratio": 0.42, "bin_name": "cool"},
    {"temp": 12, "hours": 250, "load_ratio": 0.29, "bin_name": "mild"},
    {"temp": 20, "hours": 0, "load_ratio": 0.10, "bin_name": "bivalent"},
)
MAX_SEASONAL_HISTORY_YEARS: Final = 5
HIGH_QUALITY_METHODS: Final = (
    "direct_thermal",
    "power_module",
    "refrigerant_circuit",
    "carnot_estimation",
)


def _jsum(values: Iterable[float]) -> float:
    total = 0.0
    for value in values:
        total += value
    return total


def _utc(ms: float) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def _ms(dt: datetime) -> float:
    return dt.timestamp() * 1000


def day_of_year(ms: float) -> int:
    """TS ``getDayOfYear``: days since Dec 31 of the previous year (UTC)."""
    dt = _utc(ms)
    start = datetime(dt.year - 1, 12, 31, tzinfo=UTC)
    return math.floor((ms - _ms(start)) / DAY_MS)


def date_string(ms: float) -> str:
    """``YYYY-MM-DD`` of the UTC date."""
    return _utc(ms).strftime("%Y-%m-%d")


def _parse_date_ms(date: str) -> float:
    """Return ``new Date('YYYY-MM-DD').getTime()`` (UTC midnight); NaN when invalid."""
    try:
        dt = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=UTC)
    except TypeError, ValueError:
        return math.nan
    return _ms(dt)


def is_in_heating_season(ms: float) -> bool:
    """Oct 1 – May 15 (by day of year)."""
    doy = day_of_year(ms)
    return doy >= SCOP_SEASON_START_DAY or doy <= SCOP_SEASON_END_DAY


def _years_back(ms: float, years: int) -> float:
    """``d.setFullYear(d.getFullYear() - years)`` (Feb 29 rolls over to Mar 1)."""
    dt = _utc(ms)
    try:
        shifted = dt.replace(year=dt.year - years)
    except ValueError:  # Feb 29 in a non-leap year
        shifted = dt.replace(year=dt.year - years, month=3, day=1)
    return _ms(shifted)


class SCOPCalculator:
    """Seasonal COP with quality weighting (EN 14825 temperature bins)."""

    def __init__(self, now_ms: float) -> None:
        """Create a calculator; the season start year follows from ``now_ms``."""
        self._daily: dict[str, dict[str, Any]] = {}
        self.current_season_start = 0
        self._initialize_current_season(now_ms)

    def _initialize_current_season(self, now_ms: float) -> None:
        year = _utc(now_ms).year
        if day_of_year(now_ms) >= SCOP_SEASON_START_DAY:
            self.current_season_start = year
        else:
            self.current_season_start = year - 1

    # ── input ─────────────────────────────────────────────────────────────────

    def add_cop_measurement(self, measurement: Mapping[str, Any], now_ms: float) -> None:
        """Add an (hourly) COP measurement: ``cop, method, timestamp, ambientTemperature, ...``."""
        timestamp = float(measurement["timestamp"])
        if not is_in_heating_season(timestamp):
            return
        date = date_string(timestamp)
        daily = self._daily.get(date)
        if daily is None:
            daily = {
                "date": date,
                "dayOfYear": day_of_year(timestamp),
                "weightedCOP": 0,
                "totalHours": 0,
                "methodBreakdown": {},
                "qualityScore": 0,
                "ambientTempAverage": 0,
                "measurements": [],
            }
            self._daily[date] = daily

        daily["measurements"].append(dict(measurement))
        daily["totalHours"] += 1
        method = measurement["method"]
        breakdown = daily["methodBreakdown"]
        breakdown[method] = (breakdown.get(method) or 0) + 1

        self._update_daily_summary(daily)
        self._cleanup_old_seasonal_data(now_ms)

    @staticmethod
    def _update_daily_summary(daily: dict[str, Any]) -> None:
        measurements = daily["measurements"]
        if not measurements:
            return
        total_weighted = 0.0
        total_weight = 0.0
        for m in measurements:
            weight = SCOP_METHOD_WEIGHTS.get(m["method"]) or 0.1
            total_weighted += m["cop"] * weight
            total_weight += weight
        daily["weightedCOP"] = total_weighted / total_weight if total_weight > 0 else 0
        high = sum(1 for m in measurements if m["method"] in HIGH_QUALITY_METHODS)
        daily["qualityScore"] = high / daily["totalHours"] if daily["totalHours"] > 0 else 0
        daily["ambientTempAverage"] = _jsum(m["ambientTemperature"] for m in measurements) / len(
            measurements
        )

    def _cleanup_old_seasonal_data(self, now_ms: float) -> None:
        cutoff = _years_back(now_ms, MAX_SEASONAL_HISTORY_YEARS)
        for date in list(self._daily):
            if _parse_date_ms(date) < cutoff:
                del self._daily[date]

    # ── output ────────────────────────────────────────────────────────────────

    def _current_season_data(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for date, daily in self._daily.items():
            ms = _parse_date_ms(date)
            if math.isnan(ms):
                continue
            year = _utc(ms).year
            if year in (self.current_season_start, self.current_season_start + 1):
                out.append(daily)
        return out

    def calculate_scop(self) -> dict[str, Any] | None:
        """Return current SCOP result (TS ``SCOPResult`` shape) or None without data."""
        seasonal = self._current_season_data()
        if not seasonal:
            return None

        total_hours = _jsum(d["totalHours"] for d in seasonal)
        if total_hours < SCOP_QUALITY_REQUIREMENTS["HIGH_QUALITY_HOURS_MIN"]:
            _LOGGER.debug(
                "SCOP: insufficient data (%sh < %sh required)",
                total_hours,
                SCOP_QUALITY_REQUIREMENTS["HIGH_QUALITY_HOURS_MIN"],
            )

        bins = self._map_to_temperature_bins(seasonal)
        quality = self._quality_metrics(seasonal)
        scop = self._weighted_scop(bins)
        confidence = self._determine_confidence(quality, total_hours)
        contribution = self._method_contribution(seasonal)
        coverage = min(len(seasonal) / 165, 1.0) if seasonal else 0

        return {
            "scop": scop,
            "confidence": confidence,
            "dataQuality": self._data_quality_description(quality, total_hours),
            "seasonalCoverage": coverage,
            "totalHours": total_hours,
            "methodContribution": contribution,
            "temperatureBins": bins,
            "qualityMetrics": quality,
        }

    @staticmethod
    def _closest_bin(temperature: float) -> int:
        closest = 0
        min_diff = abs(SCOP_TEMPERATURE_BINS[0]["temp"] - temperature)
        for i in range(1, len(SCOP_TEMPERATURE_BINS)):
            diff = abs(SCOP_TEMPERATURE_BINS[i]["temp"] - temperature)
            if diff < min_diff:
                min_diff = diff
                closest = i
        return closest

    @staticmethod
    def _estimate_cop_for_temperature(ambient: float) -> float:
        if ambient >= 10:
            return 4.0
        if ambient >= 0:
            return 3.0 + (ambient / 10)
        if ambient >= -10:
            return 2.5 + ((ambient + 10) / 10) * 0.5
        return 2.0

    def _map_to_temperature_bins(self, seasonal: list[dict[str, Any]]) -> list[dict[str, Any]]:
        work = [
            {
                "temp": b["temp"],
                "bin_name": b["bin_name"],
                "hours": 0.0,
                "weightedCOP": 0.0,
                "totalWeight": 0.0,
            }
            for b in SCOP_TEMPERATURE_BINS
        ]
        for daily in seasonal:
            b = work[self._closest_bin(daily["ambientTempAverage"])]
            b["hours"] += daily["totalHours"]
            b["weightedCOP"] += daily["weightedCOP"] * daily["totalHours"] * daily["qualityScore"]
            b["totalWeight"] += daily["totalHours"] * daily["qualityScore"]
        for b in work:
            if b["totalWeight"] > 0:
                b["weightedCOP"] /= b["totalWeight"]
            else:
                b["weightedCOP"] = self._estimate_cop_for_temperature(b["temp"])
        return [
            {
                "temp": b["temp"],
                "hours": b["hours"],
                "weightedCOP": b["weightedCOP"],
                "binName": b["bin_name"],
            }
            for b in work
        ]

    @staticmethod
    def _weighted_scop(bins: list[dict[str, Any]]) -> float:
        total_eff = 0.0
        total_hours = 0.0
        for b in bins:
            std = next((s for s in SCOP_TEMPERATURE_BINS if s["temp"] == b["temp"]), None)
            load_ratio = (std["load_ratio"] if std else 0) or 0.5
            total_eff += b["weightedCOP"] * b["hours"] * load_ratio
            total_hours += b["hours"] * load_ratio
        return total_eff / total_hours if total_hours > 0 else 0

    @staticmethod
    def _quality_metrics(seasonal: list[dict[str, Any]]) -> dict[str, float]:
        total_hours = _jsum(d["totalHours"] for d in seasonal)
        high_quality_hours = 0.0
        method3_hours = 0.0
        total_quality = 0.0
        for d in seasonal:
            high_quality_hours += d["totalHours"] * d["qualityScore"]
            method3_hours += d["methodBreakdown"].get("temperature_difference") or 0
            total_quality += d["qualityScore"] * d["totalHours"]
        return {
            "highQualityHours": high_quality_hours,
            "method3Contribution": method3_hours / total_hours if total_hours > 0 else 0,
            "overallQualityScore": total_quality / total_hours if total_hours > 0 else 0,
        }

    @staticmethod
    def _determine_confidence(quality: Mapping[str, float], total_hours: float) -> str:
        req = SCOP_QUALITY_REQUIREMENTS
        if total_hours < req["HIGH_QUALITY_HOURS_MIN"]:
            return "low"
        if quality["method3Contribution"] > req["METHOD3_MAX_CONTRIBUTION"]:
            return "low"
        if quality["overallQualityScore"] >= req["HIGH_CONFIDENCE_THRESHOLD"]:
            return "high"
        if quality["overallQualityScore"] >= req["MEDIUM_CONFIDENCE_THRESHOLD"]:
            return "medium"
        return "low"

    @staticmethod
    def _method_contribution(seasonal: list[dict[str, Any]]) -> dict[str, float]:
        total_hours = _jsum(d["totalHours"] for d in seasonal)
        totals: dict[str, float] = {}
        for d in seasonal:
            for method, hours in d["methodBreakdown"].items():
                totals[method] = (totals.get(method) or 0) + hours
        return {
            method: (hours / total_hours) * 100 if total_hours > 0 else 0
            for method, hours in totals.items()
        }

    @staticmethod
    def _data_quality_description(quality: Mapping[str, float], total_hours: float) -> str:
        overall = quality["overallQualityScore"]
        method3 = quality["method3Contribution"]
        if total_hours < 100:
            return "Insufficient data - collect more measurements"
        if method3 > 0.5:
            pct = int(js_round(method3 * 100))
            return f"Low quality - {pct}% from inaccurate temperature method"
        if overall >= 0.8:
            return f"High quality - {int(js_round(overall * 100))}% reliable methods"
        if overall >= 0.5:
            return f"Medium quality - {int(js_round(overall * 100))}% reliable methods"
        return f"Low quality - {int(js_round(overall * 100))}% reliable methods"

    def get_seasonal_summary(self) -> dict[str, Any]:
        """Diagnostics summary (TS ``getSeasonalSummary``)."""
        current = self._current_season_data()
        total_hours = _jsum(d["totalHours"] for d in current)
        avg_quality = _jsum(d["qualityScore"] for d in current) / len(current) if current else 0
        if isinstance(avg_quality, float) and math.isnan(avg_quality):
            avg_quality = 0
        return {
            "seasonStart": self.current_season_start,
            "daysWithData": len(current),
            "totalHours": total_hours,
            "avgQualityScore": avg_quality or 0,
            "currentSCOP": self.calculate_scop(),
        }

    # ── persistence ───────────────────────────────────────────────────────────

    def export_data(self) -> dict[str, Any]:
        """``{dailyData: [[date, summary], ...], currentSeasonStart}``."""
        return {
            "dailyData": [[date, daily] for date, daily in self._daily.items()],
            "currentSeasonStart": self.current_season_start,
        }

    def import_data(self, data: Mapping[str, Any]) -> None:
        """Restore an ``export_data`` snapshot."""
        daily_data = data.get("dailyData")
        if isinstance(daily_data, list):
            self._daily = {}
            for entry in daily_data:
                if isinstance(entry, (list, tuple)) and len(entry) == 2:
                    daily = dict(entry[1])
                    daily["measurements"] = list(daily.get("measurements") or [])
                    daily["methodBreakdown"] = dict(daily.get("methodBreakdown") or {})
                    self._daily[str(entry[0])] = daily
        season = data.get("currentSeasonStart")
        if isinstance(season, (int, float)) and not isinstance(season, bool):
            self.current_season_start = int(season)

    def clear(self) -> None:
        """Drop all data (TS ``destroy``)."""
        self._daily.clear()
        self.current_season_start = 0
