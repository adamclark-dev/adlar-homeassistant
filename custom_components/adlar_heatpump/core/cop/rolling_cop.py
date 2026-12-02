"""Port of lib/shared/services/rolling-cop-calculator.ts (rolling daily/weekly/monthly COP).

Deviations from the TypeScript:
- FIX #1: the TS capped the buffer at ``ceil(timeWindow * 1.5 / 30)`` points (72 for a 24 h
  window, which assumes 30-minute samples) and dropped points older than ``2 * timeWindow``,
  so weekly/monthly averages never saw more than two days. The port retains points by
  timestamp: everything newer than ``max(2 * timeWindow, 30 days)`` is kept, with a hard
  safety cap of 10 000 points (newest first). Both limits are constructor parameters
  (``min_retention_minutes`` / ``max_points``) so the TS behaviour can be reproduced.
- Time is injected (``now_ms``) instead of ``Date.now()``.
- The ``cop_trend_detected`` Flow trigger becomes an ``on_event(event_id, tokens)`` callback;
  like the TS (which only tracked the trend with a device attached) the trend is only tracked
  when a callback is given.
- The private, never-called ``checkAndTriggerCOPChanges`` is not ported.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
import logging
import math
from typing import Any, Final

from ..util.jscompat import js_round, js_to_fixed, js_truthy

_LOGGER = logging.getLogger(__name__)

MINUTE_MS: Final = 60 * 1000
HOUR_MS: Final = 60 * MINUTE_MS
DEFAULT_MAX_POINTS: Final = 10_000
DEFAULT_MIN_RETENTION_MINUTES: Final = 30 * 24 * 60  # monthly window

EventCallback = Callable[[str, dict[str, Any]], None]


def _jsum(values: Iterable[float]) -> float:
    """Left-to-right float sum like JS ``reduce`` (Python's ``sum`` compensates since 3.12)."""
    total = 0.0
    for value in values:
        total += value
    return total


def _div(a: float, b: float) -> float:
    try:
        return a / b
    except ZeroDivisionError:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)


@dataclass(slots=True)
class COPDataPoint:
    """Single COP sample."""

    timestamp: float
    cop: float
    method: str
    confidence: str  # 'high' | 'medium' | 'low'
    electrical_power: float | None = None
    thermal_output: float | None = None
    ambient_temperature: float | None = None
    compressor_runtime: float | None = None
    is_idle_period: bool | None = None

    _KEYS = (
        ("electricalPower", "electrical_power"),
        ("thermalOutput", "thermal_output"),
        ("ambientTemperature", "ambient_temperature"),
        ("compressorRuntime", "compressor_runtime"),
        ("isIdlePeriod", "is_idle_period"),
    )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> COPDataPoint:
        """Build from the TS (camelCase) shape."""
        kwargs: dict[str, Any] = {
            "timestamp": data.get("timestamp") or 0,
            "cop": data.get("cop", 0),
            "method": data.get("method", ""),
            "confidence": data.get("confidence", "low"),
        }
        for ts_key, py_key in cls._KEYS:
            if ts_key in data:
                kwargs[py_key] = data[ts_key]
            elif py_key in data:
                kwargs[py_key] = data[py_key]
        return cls(**kwargs)

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict (absent optional fields dropped)."""
        out: dict[str, Any] = {
            "timestamp": self.timestamp,
            "cop": self.cop,
            "method": self.method,
            "confidence": self.confidence,
        }
        for ts_key, py_key in self._KEYS:
            value = getattr(self, py_key)
            if value is not None:
                out[ts_key] = value
        return out

    @property
    def is_idle(self) -> bool:
        """Whether the sample represents an idle period."""
        return self.is_idle_period is True or (self.cop == 0 and self.method == "idle_period")


@dataclass(slots=True)
class RollingCOPConfig:
    """Rolling COP configuration (minutes / ratios)."""

    time_window: float = 24 * 60
    min_data_points: int = 12
    outlier_threshold: float = 2.5
    weighting_method: str = "runtime_weighted"
    trend_sensitivity: float = 0.15
    confidence_high: float = 0.6
    confidence_medium: float = 0.8

    def update(self, data: Mapping[str, Any]) -> None:
        """Overlay a partial TS-shaped config (``timeWindow``, ``minDataPoints``, ...)."""
        mapping = {
            "timeWindow": "time_window",
            "minDataPoints": "min_data_points",
            "outlierThreshold": "outlier_threshold",
            "weightingMethod": "weighting_method",
            "trendSensitivity": "trend_sensitivity",
        }
        for key, value in data.items():
            attr = mapping.get(key, key)
            if attr == "confidenceThresholds" and isinstance(value, Mapping):
                if "high" in value:
                    self.confidence_high = value["high"]
                if "medium" in value:
                    self.confidence_medium = value["medium"]
            elif attr in (
                "time_window",
                "min_data_points",
                "outlier_threshold",
                "weighting_method",
                "trend_sensitivity",
                "confidence_high",
                "confidence_medium",
            ):
                setattr(self, attr, value)

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "timeWindow": self.time_window,
            "minDataPoints": self.min_data_points,
            "outlierThreshold": self.outlier_threshold,
            "weightingMethod": self.weighting_method,
            "trendSensitivity": self.trend_sensitivity,
            "confidenceThresholds": {
                "high": self.confidence_high,
                "medium": self.confidence_medium,
            },
        }


@dataclass(slots=True)
class RollingCOPResult:
    """Rolling COP over a time window."""

    average_cop: float
    data_points: int
    time_span: float  # minutes
    confidence_level: str
    trend: str  # 'improving' | 'stable' | 'degrading'
    trend_strength: float
    last_updated: float
    calculation_details: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "averageCOP": self.average_cop,
            "dataPoints": self.data_points,
            "timeSpan": self.time_span,
            "confidenceLevel": self.confidence_level,
            "trend": self.trend,
            "trendStrength": self.trend_strength,
            "lastUpdated": self.last_updated,
            "calculationDetails": dict(self.calculation_details),
        }


def _fixed(value: float, digits: int) -> float:
    return float(js_to_fixed(value, digits))


class RollingCOPCalculator:
    """Time-series COP buffer with rolling averages, outlier removal and trend detection."""

    def __init__(
        self,
        config: RollingCOPConfig | Mapping[str, Any] | None = None,
        *,
        on_event: EventCallback | None = None,
        daily_cop_getter: Callable[[], float | None] | None = None,
        max_points: int = DEFAULT_MAX_POINTS,
        min_retention_minutes: float = DEFAULT_MIN_RETENTION_MINUTES,
    ) -> None:
        """Create a calculator (``config`` may be a partial TS-shaped mapping)."""
        if isinstance(config, RollingCOPConfig):
            self.config = config
        else:
            self.config = RollingCOPConfig()
            if config:
                self.config.update(config)
        self._points: list[COPDataPoint] = []
        self._on_event = on_event
        self._daily_cop_getter = daily_cop_getter
        self._max_points = max_points
        self._min_retention_minutes = min_retention_minutes
        self._last_trend: str | None = None

    # ── data management ───────────────────────────────────────────────────────

    def add_data_point(self, point: COPDataPoint | Mapping[str, Any], now_ms: float) -> None:
        """Add a sample (timestamp 0/missing → ``now_ms``)."""
        p = point if isinstance(point, COPDataPoint) else COPDataPoint.from_dict(point)
        if not js_truthy(p.timestamp):
            p.timestamp = now_ms
        self._points.append(p)
        self._points.sort(key=lambda x: x.timestamp, reverse=True)  # newest first, stable
        if len(self._points) > self._max_points:
            self._points = self._points[: self._max_points]
        self._clean_old_data_points(now_ms)

    def _retention_minutes(self) -> float:
        return max(self.config.time_window * 2, self._min_retention_minutes)

    def _clean_old_data_points(self, now_ms: float) -> None:
        cutoff = now_ms - self._retention_minutes() * MINUTE_MS
        self._points = [p for p in self._points if p.timestamp >= cutoff]

    def get_data_points_in_window(self, time_window: float, now_ms: float) -> list[COPDataPoint]:
        """Return samples within the last ``time_window`` minutes."""
        cutoff = now_ms - time_window * MINUTE_MS
        return [p for p in self._points if p.timestamp >= cutoff]

    def export_data(self) -> dict[str, Any]:
        """Return persistence snapshot (TS ``exportData``)."""
        return {
            "dataPoints": [p.to_dict() for p in self._points],
            "config": self.config.to_dict(),
        }

    def import_data(self, data: Mapping[str, Any], now_ms: float) -> None:
        """Restore a snapshot (TS ``importData``)."""
        raw = data.get("dataPoints") or []
        self._points = [
            p if isinstance(p, COPDataPoint) else COPDataPoint.from_dict(p) for p in raw
        ]
        cfg = data.get("config")
        if cfg:
            self.config.update(cfg)
        self._clean_old_data_points(now_ms)

    def clear(self) -> None:
        """Drop all samples (TS ``destroy``)."""
        self._points = []

    @property
    def total_points(self) -> int:
        """Number of retained samples."""
        return len(self._points)

    # ── calculations ──────────────────────────────────────────────────────────

    def calculate_rolling_cop(
        self, now_ms: float, time_window: float | None = None
    ) -> RollingCOPResult | None:
        """Return rolling COP over ``time_window`` minutes (default: configured window)."""
        window = time_window if js_truthy(time_window) else self.config.time_window
        assert window is not None
        window_data = self.get_data_points_in_window(window, now_ms)
        if len(window_data) < self.config.min_data_points:
            return None

        valid, excluded = self._remove_outliers(window_data)
        if len(valid) < self.config.min_data_points:
            return None

        simple = _jsum(p.cop for p in valid) / len(valid)
        weighted = self._weighted_average(valid, now_ms)
        runtime = self._runtime_weighted_average(valid)
        thermal = self._thermal_weighted_average(valid)

        runtime_v = runtime if runtime is not None and js_truthy(runtime) else None
        thermal_v = thermal if thermal is not None and js_truthy(thermal) else None
        method = self.config.weighting_method
        if method == "time_weighted":
            primary = weighted
        elif method == "runtime_weighted":
            primary = runtime_v if runtime_v is not None else weighted
        elif method == "thermal_weighted":
            primary = thermal_v if thermal_v is not None else weighted
        else:
            primary = simple

        trend, strength = self._calculate_trend(valid)
        confidence = self._confidence_level(valid)

        result = RollingCOPResult(
            average_cop=_fixed(primary, 2),
            data_points=len(valid),
            time_span=js_round(window),
            confidence_level=confidence,
            trend=trend,
            trend_strength=_fixed(strength, 3),
            last_updated=now_ms,
            calculation_details={
                "weightedAverage": _fixed(weighted, 2),
                "simpleAverage": _fixed(simple, 2),
                "runtimeWeighted": _fixed(runtime_v if runtime_v is not None else 0.0, 2),
                "thermalWeighted": _fixed(thermal_v if thermal_v is not None else 0.0, 2),
                "excludedOutliers": excluded,
            },
        )
        self._check_trend_change(result)
        return result

    def get_daily_cop(self, now_ms: float) -> RollingCOPResult | None:
        """24 h rolling COP."""
        return self.calculate_rolling_cop(now_ms, 24 * 60)

    def get_daily_cop_with_idle_awareness(self, now_ms: float) -> RollingCOPResult | None:
        """24 h COP; None when mostly idle or stale, reduced when partially idle."""
        result = self.calculate_rolling_cop(now_ms, 24 * 60)
        if result is None:
            return None

        window_data = self.get_data_points_in_window(24 * 60, now_ms)
        idle_points = sum(1 for p in window_data if p.is_idle)
        idle_ratio = idle_points / len(window_data) if window_data else 0.0
        newest = max(p.timestamp for p in window_data) if window_data else 0.0
        data_age_hours = (now_ms - newest) / HOUR_MS
        is_stale = data_age_hours > 4

        if idle_ratio > 0.7 or is_stale or len(window_data) < 6:
            return None

        if idle_ratio > 0.3:
            factor = 1 - (idle_ratio * 0.5)
            result.average_cop = _fixed(result.average_cop * factor, 2)
            result.confidence_level = "medium"
            details = result.calculation_details
            details["weightedAverage"] = _fixed(details["weightedAverage"] * factor, 2)
            details["excludedOutliers"] = details["excludedOutliers"] + idle_points
        return result

    def get_hourly_cop(self, now_ms: float) -> RollingCOPResult | None:
        """60 min rolling COP."""
        return self.calculate_rolling_cop(now_ms, 60)

    def get_weekly_cop(self, now_ms: float) -> RollingCOPResult | None:
        """7 day rolling COP."""
        return self.calculate_rolling_cop(now_ms, 7 * 24 * 60)

    def get_monthly_cop(self, now_ms: float) -> RollingCOPResult | None:
        """30 day rolling COP."""
        return self.calculate_rolling_cop(now_ms, 30 * 24 * 60)

    def get_trend_analysis(self, now_ms: float, hours: float = 24) -> dict[str, Any] | None:
        """Trend over ``hours`` with a translation key (``trendKey``)."""
        result = self.calculate_rolling_cop(now_ms, hours * 60)
        if result is None:
            return None
        strength = result.trend_strength
        if result.trend == "improving":
            if strength > 0.3:
                key = "strong_improvement"
            elif strength > 0.15:
                key = "moderate_improvement"
            else:
                key = "slight_improvement"
        elif result.trend == "degrading":
            if strength > 0.3:
                key = "significant_decline"
            elif strength > 0.15:
                key = "moderate_decline"
            else:
                key = "slight_decline"
        else:
            key = "stable"
        return {"trend": result.trend, "strength": strength, "trendKey": key}

    def get_diagnostic_info(self, now_ms: float) -> dict[str, Any]:
        """Buffer diagnostics (TS ``getDiagnosticInfo``)."""
        window_data = self.get_data_points_in_window(self.config.time_window, now_ms)
        total_interval = 0.0
        if len(window_data) > 1:
            ordered = sorted(window_data, key=lambda p: p.timestamp)
            for i in range(1, len(ordered)):
                total_interval = total_interval + ordered[i].timestamp - ordered[i - 1].timestamp
        average_interval = (
            total_interval / (len(window_data) - 1) / MINUTE_MS if len(window_data) > 1 else 0.0
        )

        distribution: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
        for p in window_data:
            distribution[p.confidence] = distribution.get(p.confidence, 0) + 1

        idle_points = sum(1 for p in window_data if p.is_idle)
        idle_ratio = idle_points / len(window_data) if window_data else 0.0
        newest = max(p.timestamp for p in window_data) if window_data else 0.0
        freshness = (now_ms - newest) / HOUR_MS if newest > 0 else 999.0

        return {
            "totalDataPoints": len(self._points),
            "dataPointsInWindow": len(window_data),
            "oldestDataPoint": min(p.timestamp for p in window_data) if window_data else 0,
            "newestDataPoint": newest,
            "averageInterval": _fixed(average_interval, 1),
            "confidenceDistribution": distribution,
            "idleRatio": _fixed(idle_ratio, 3),
            "dataFreshness": _fixed(freshness, 1),
        }

    # ── internals ─────────────────────────────────────────────────────────────

    def _remove_outliers(self, data: list[COPDataPoint]) -> tuple[list[COPDataPoint], int]:
        if len(data) < 3:
            return data, 0
        values = [p.cop for p in data]
        mean = _jsum(values) / len(values)
        std_dev = math.sqrt(_jsum((v - mean) ** 2 for v in values) / len(values))
        threshold = self.config.outlier_threshold * std_dev
        valid = [p for p in data if abs(p.cop - mean) <= threshold]
        return valid, len(data) - len(valid)

    @staticmethod
    def _weighted_average(data: list[COPDataPoint], now_ms: float) -> float:
        weighted_sum = 0.0
        total_weight = 0.0
        for p in data:
            age = (now_ms - p.timestamp) / HOUR_MS
            weight = math.exp(-age / 12)
            weighted_sum += p.cop * weight
            total_weight += weight
        return _div(weighted_sum, total_weight)

    @staticmethod
    def _runtime_weighted_average(data: list[COPDataPoint]) -> float | None:
        with_runtime = [p for p in data if p.compressor_runtime is not None]
        if not with_runtime:
            return None
        weighted_sum = 0.0
        total_weight = 0.0
        for p in with_runtime:
            runtime = p.compressor_runtime
            weight = runtime if runtime is not None and js_truthy(runtime) else 1.0
            weighted_sum += p.cop * weight
            total_weight += weight
        return _div(weighted_sum, total_weight)

    @staticmethod
    def _thermal_weighted_average(data: list[COPDataPoint]) -> float | None:
        with_thermal = [p for p in data if p.thermal_output is not None and p.thermal_output > 0]
        if not with_thermal:
            return None
        weighted_sum = 0.0
        total_weight = 0.0
        for p in with_thermal:
            thermal = p.thermal_output
            weight = thermal if thermal is not None and js_truthy(thermal) else 1.0
            weighted_sum += p.cop * weight
            total_weight += weight
        return _div(weighted_sum, total_weight)

    def _calculate_trend(self, data: list[COPDataPoint]) -> tuple[str, float]:
        if len(data) < 6:
            return "stable", 0.0
        ordered = sorted(data, key=lambda p: p.timestamp)
        third = len(ordered) // 3
        first = ordered[:third]
        last = ordered[-third:] if third > 0 else ordered
        first_avg = _jsum(p.cop for p in first) / len(first)
        last_avg = _jsum(p.cop for p in last) / len(last)
        change = _div(last_avg - first_avg, first_avg)
        strength = abs(change)
        if change > self.config.trend_sensitivity:
            trend = "improving"
        elif change < -self.config.trend_sensitivity:
            trend = "degrading"
        else:
            trend = "stable"
        return trend, strength

    def _confidence_level(self, data: list[COPDataPoint]) -> str:
        high = sum(1 for p in data if p.confidence == "high")
        medium_plus = sum(1 for p in data if p.confidence in ("high", "medium"))
        if high / len(data) >= self.config.confidence_high:
            return "high"
        if medium_plus / len(data) >= self.config.confidence_medium:
            return "medium"
        return "low"

    def _check_trend_change(self, result: RollingCOPResult) -> None:
        if self._on_event is None:
            return
        current = result.trend
        if self._last_trend is not None and current != self._last_trend:
            strength = result.trend_strength
            if current == "improving":
                if strength > 0.3:
                    description = "Strong improvement in efficiency"
                elif strength > 0.15:
                    description = "Moderate improvement in efficiency"
                else:
                    description = "Slight improvement in efficiency"
            elif current == "degrading":
                if strength > 0.3:
                    description = "Significant decline in efficiency"
                elif strength > 0.15:
                    description = "Moderate decline in efficiency"
                else:
                    description = "Slight decline in efficiency"
            else:
                description = "Efficiency stable"

            daily = self._daily_cop_getter() if self._daily_cop_getter else None
            daily_cop = float(daily) if daily is not None and js_truthy(daily) else 0.0
            try:
                self._on_event(
                    "cop_trend_detected",
                    {
                        "trend_direction": current,
                        "trend_strength": js_round(strength * 100) / 100,
                        "trend_description": description,
                        "current_daily_cop": js_round(daily_cop * 100) / 100,
                    },
                )
            except Exception:
                _LOGGER.exception("Failed to deliver cop_trend_detected event")
        self._last_trend = current
