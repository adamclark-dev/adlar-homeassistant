"""Port of lib/tuya/adaptive/energy-price-optimizer.ts (price categories, blocks, trends, costs).

Time is injected: every method that read ``Date.now()`` in TS takes ``now_ms`` (epoch ms).
Prices are raw market prices in EUR/kWh (excl. VAT) per clock hour; entries are dicts with the TS
keys ``timestamp`` (epoch ms, start of the hour), ``price`` and ``category``.

Feeding prices: :meth:`EnergyPriceOptimizer.set_external_prices` takes the Homey flow-card JSON
object ``{"0": 0.11, "1": 0.10, ...}`` (keys = hour offsets from the hour of ``received_at``).
Feeding costs: call :meth:`accumulate_cost` with the consumed kWh since the previous call (daily
total) and :meth:`accumulate_hourly_cost` with the running energy total (hourly cost), and
:meth:`reset_daily_cost` at local midnight.

Deviation (FIX #2): the hourly cost accumulator detects hour boundaries in the configured local
timezone (``tz``) instead of the process (UTC) hour. Hour starts are still the epoch-hour floor
(identical to local hour starts for all whole-hour UTC offsets, as in the TS UTC process).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, tzinfo
import logging
import math
from typing import Any, NotRequired, TypedDict, cast

from ..util.jscompat import hour_floor_ms, is_js_number, js_max, js_min, js_parse_int, js_to_fixed
from ..util.time_format import epoch_ms, from_epoch_ms, start_of_local_day

_LOGGER = logging.getLogger(__name__)

HOUR_MS = 3_600_000

VERY_LOW = "very_low"
LOW = "low"
NORMAL = "normal"
HIGH = "high"
VERY_HIGH = "very_high"

EXTERNAL_PRICE_MIN = -1
EXTERNAL_PRICE_MAX = 5
AUTO_WINDOW_HOURS = 12
AUTO_MIN_SAMPLES = 12
AUTO_MIN_SPREAD = 0.03


class PriceThresholds(TypedDict):
    """Price category thresholds (EUR/kWh)."""

    veryLow: float
    low: float
    normal: float
    high: float


class ActiveThresholds(TypedDict):
    """Thresholds in use and how they were determined."""

    thresholds: PriceThresholds
    source: str
    sampleSize: int


class PriceData(TypedDict):
    """Price of one hour."""

    timestamp: float
    price: float
    category: NotRequired[str]


class PriceAction(TypedDict):
    """Price-based action recommendation."""

    action: str
    magnitude: float
    priority: str
    reason: str
    currentPrice: float
    futurePrice: NotRequired[float]


class BlockAnalysis(TypedDict):
    """Cheapest/most expensive block analysis."""

    startTime: float
    endTime: float
    avgPrice: float
    totalHours: float


class PriceStats(TypedDict):
    """Statistics over a price window."""

    min: float
    max: float
    avg: float
    median: float
    stdDev: float
    sampleSize: int


class PriceTrendAnalysis(TypedDict):
    """Price trend over the coming hours."""

    trend: str
    slope: float
    confidence: float


class FinancialComponents(TypedDict):
    """Components of the all-in electricity price."""

    storageFee: float
    energyTax: float
    vatPercentage: float


class EnergyOptimizerConfig(TypedDict):
    """Constructor configuration (TS keys)."""

    thresholds: PriceThresholds
    maxPreHeatOffset: float
    maxReduceOffset: float
    lookAheadHours: float


DEFAULT_CONFIG: EnergyOptimizerConfig = {
    "thresholds": {"veryLow": 0.04, "low": 0.06, "normal": 0.10, "high": 0.12},
    "maxPreHeatOffset": 1.5,
    "maxReduceOffset": -1.0,
    "lookAheadHours": 4,
}


def _sum(values: list[float]) -> float:
    total: float = 0
    for value in values:
        total += value
    return total


def _percentile(sorted_values: list[float], q: float) -> float:
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _with_future(action: dict[str, Any], future: PriceData | None) -> PriceAction:
    if future is not None:
        action["futurePrice"] = future["price"]
    return action  # type: ignore[return-value]


class EnergyPriceOptimizer:
    """Energy price optimizer (component 3 of adaptive control)."""

    def __init__(
        self,
        config: Mapping[str, Any] | None = None,
        *,
        now_ms: float,
        tz: tzinfo = UTC,
    ) -> None:
        """Create the optimizer."""
        base: dict[str, Any] = dict(config) if config is not None else dict(DEFAULT_CONFIG)
        base["thresholds"] = dict(base["thresholds"])
        self._config: dict[str, Any] = base
        self._tz = tz
        self._price_data: list[PriceData] = []
        self._last_fetch: float = 0
        self._threshold_mode = "fixed"
        self._recent_prices: list[PriceData] = []
        self._last_threshold_source: str | None = None
        self._accumulated_daily_cost: float = 0
        self._last_energy_total: float = 0
        self._accumulated_hourly_cost: float = 0
        self._hour_start_energy: float = 0
        self._current_hour: int = self._local_hour(now_ms)
        self._financial: FinancialComponents = {"storageFee": 0, "energyTax": 0, "vatPercentage": 0}
        self._price_mode = "all_in"
        self._thermal_capacity: float = 0

    def _local_hour(self, now_ms: float) -> int:
        return datetime.fromtimestamp(now_ms / 1000, tz=self._tz).hour

    # ------------------------------------------------------------------ thresholds
    def set_thresholds(self, thresholds: Mapping[str, float]) -> None:
        """Set the fixed price thresholds."""
        self._config["thresholds"] = dict(thresholds)

    def set_threshold_mode(self, mode: str) -> None:
        """Set the threshold mode (auto or fixed)."""
        self._threshold_mode = "auto" if mode == "auto" else "fixed"
        self._last_threshold_source = None

    def get_threshold_mode(self) -> str:
        """Return the threshold mode."""
        return self._threshold_mode

    def _get_window_prices(self, timestamp: float) -> list[float]:
        hour_start = hour_floor_ms(timestamp)
        span = AUTO_WINDOW_HOURS * HOUR_MS
        start, end = hour_start - span, hour_start + span
        by_hour: dict[float, float] = {}
        for p in [*self._recent_prices, *self._price_data]:
            if start <= p["timestamp"] <= end:
                by_hour[p["timestamp"]] = p["price"]
        return list(by_hour.values())

    def get_active_thresholds(self, timestamp: float) -> ActiveThresholds:
        """Return the thresholds in use at a timestamp."""
        fixed: PriceThresholds = self._config["thresholds"]
        if self._threshold_mode != "auto":
            return {"thresholds": fixed, "source": "fixed", "sampleSize": 0}
        prices = sorted(self._get_window_prices(timestamp))
        result: ActiveThresholds
        if len(prices) < AUTO_MIN_SAMPLES:
            result = {"thresholds": fixed, "source": "fallback", "sampleSize": len(prices)}
        else:
            p10 = _percentile(prices, 0.1)
            p90 = _percentile(prices, 0.9)
            if p90 - p10 < AUTO_MIN_SPREAD:
                result = {
                    "thresholds": {
                        "veryLow": -math.inf,
                        "low": -math.inf,
                        "normal": math.inf,
                        "high": math.inf,
                    },
                    "source": "flat",
                    "sampleSize": len(prices),
                }
            else:
                result = {
                    "thresholds": {
                        "veryLow": p10,
                        "low": _percentile(prices, 0.3),
                        "normal": _percentile(prices, 0.7),
                        "high": p90,
                    },
                    "source": "auto",
                    "sampleSize": len(prices),
                }
        if result["source"] != self._last_threshold_source:
            self._last_threshold_source = result["source"]
            _LOGGER.debug(
                "EnergyPriceOptimizer: threshold source %s (%d prices)",
                result["source"],
                len(prices),
            )
        return result

    def _categorize_price(self, price: float, timestamp: float) -> str:
        t = self.get_active_thresholds(timestamp)["thresholds"]
        if price < t["veryLow"]:
            return VERY_LOW
        if price < t["low"]:
            return LOW
        if price < t["normal"]:
            return NORMAL
        if price < t["high"]:
            return HIGH
        return VERY_HIGH

    # ------------------------------------------------------------------ advice
    def calculate_action(
        self, current_indoor_temp: float, target_temp: float, *, now_ms: float
    ) -> PriceAction | None:
        """Pre-heat / maintain / reduce advice from the current price category."""
        if not self._price_data:
            return None
        current = self.get_current_price(now_ms)
        future = self.get_average_price(now_ms, self._config["lookAheadHours"])
        if not current:
            return None
        category = current["category"]
        price_str = js_to_fixed(current["price"], 4)
        thermal_boost = (
            js_min(2.0, self._thermal_capacity / 20)
            if self._thermal_capacity > 15
            else self._config["maxPreHeatOffset"]
        )
        reduce_offset = self._config["maxReduceOffset"]

        if category == VERY_LOW:
            if current_indoor_temp < target_temp + thermal_boost:
                reason = (
                    f"Very low price (€{price_str}/kWh) - thermal storage boost "
                    f"(C={js_to_fixed(self._thermal_capacity, 0)} kWh/°C)"
                    if self._thermal_capacity > 15
                    else f"Very low price (€{price_str}/kWh) - pre-heating maximally"
                )
                return _with_future(
                    {
                        "action": "preheat",
                        "magnitude": thermal_boost,
                        "priority": "high",
                        "reason": reason,
                        "currentPrice": current["price"],
                    },
                    future,
                )
        elif category == LOW:
            low_boost = thermal_boost / 2
            if current_indoor_temp < target_temp + low_boost:
                return _with_future(
                    {
                        "action": "preheat",
                        "magnitude": low_boost,
                        "priority": "medium",
                        "reason": f"Low price (€{price_str}/kWh) - pre-heating moderately",
                        "currentPrice": current["price"],
                    },
                    future,
                )
        elif category == HIGH:
            if current_indoor_temp > target_temp + reduce_offset / 2:
                return _with_future(
                    {
                        "action": "reduce",
                        "magnitude": reduce_offset / 2,
                        "priority": "medium",
                        "reason": f"High price (€{price_str}/kWh) - reducing moderately",
                        "currentPrice": current["price"],
                    },
                    future,
                )
        elif category == VERY_HIGH:
            if current_indoor_temp > target_temp + reduce_offset:
                return _with_future(
                    {
                        "action": "reduce",
                        "magnitude": reduce_offset,
                        "priority": "high",
                        "reason": f"Very high price (€{price_str}/kWh) - reducing maximally",
                        "currentPrice": current["price"],
                    },
                    future,
                )
        else:
            return _with_future(
                {
                    "action": "maintain",
                    "magnitude": 0,
                    "priority": "low",
                    "reason": f"Normal price (€{price_str}/kWh) - maintaining",
                    "currentPrice": current["price"],
                },
                future,
            )
        return _with_future(
            {
                "action": "maintain",
                "magnitude": 0,
                "priority": "low",
                "reason": "No optimization action needed",
                "currentPrice": current["price"],
            },
            future,
        )

    def get_current_price(self, timestamp: float) -> PriceData | None:
        """Price entry of the hour containing ``timestamp`` with an on-demand category."""
        hour_start = hour_floor_ms(timestamp)
        found = next(
            (p for p in self._price_data if hour_floor_ms(p["timestamp"]) == hour_start), None
        )
        if found is None:
            return None
        result: PriceData = dict(found)  # type: ignore[assignment]
        result["category"] = self._categorize_price(found["price"], timestamp)
        return result

    def get_average_price(self, timestamp: float, hours_ahead: float) -> PriceData | None:
        """Average effective price of the next N hours; category from the average raw price."""
        end_time = timestamp + hours_ahead * HOUR_MS
        future = [p for p in self._price_data if timestamp <= p["timestamp"] <= end_time]
        if not future:
            return None
        effective = [self._effective(p["price"]) for p in future]
        avg_price = _sum(effective) / len(effective)
        avg_raw = _sum([p["price"] for p in future]) / len(future)
        return {
            "timestamp": timestamp + (hours_ahead / 2) * HOUR_MS,
            "price": avg_price,
            "category": self._categorize_price(avg_raw, timestamp),
        }

    # ------------------------------------------------------------------ blocks / stats
    def _is_contiguous_window(self, start_index: int, hours: int) -> bool:
        for j in range(start_index + 1, start_index + hours):
            if self._price_data[j]["timestamp"] - self._price_data[j - 1]["timestamp"] != HOUR_MS:
                return False
        return True

    def _find_block(self, hours: float, *, cheapest: bool) -> BlockAnalysis | None:
        if hours <= 0 or hours > 12:
            return None
        if len(self._price_data) < hours:
            return None
        count = int(hours)  # block sizes are whole hours
        best_avg = math.inf if cheapest else -math.inf
        best_index = -1
        i = 0
        while i <= len(self._price_data) - hours:
            if self._is_contiguous_window(i, count):
                window = self._price_data[i : i + count]
                total: float = 0
                for p in window:
                    total += self._effective(p["price"])
                avg = total / hours
                if (cheapest and avg < best_avg) or (not cheapest and avg > best_avg):
                    best_avg = avg
                    best_index = i
            i += 1
        if best_index < 0:
            return None
        return {
            "startTime": self._price_data[best_index]["timestamp"],
            "endTime": self._price_data[best_index + count - 1]["timestamp"] + HOUR_MS,
            "avgPrice": best_avg,
            "totalHours": hours,
        }

    def find_cheapest_block(self, hours: float) -> BlockAnalysis | None:
        """Cheapest window of N consecutive clock hours (1-12); start/end in epoch ms."""
        return self._find_block(hours, cheapest=True)

    def find_most_expensive_block(self, hours: float) -> BlockAnalysis | None:
        """Most expensive window of N consecutive clock hours (1-12); start/end in epoch ms."""
        return self._find_block(hours, cheapest=False)

    def get_price_statistics(
        self, hours_ahead: float | None = None, *, now_ms: float | None = None
    ) -> PriceStats | None:
        """Return statistics over the prices in a window."""
        data = self._price_data
        if hours_ahead is not None:
            if now_ms is None:
                raise ValueError("now_ms is required with hours_ahead")
            end_time = now_ms + hours_ahead * HOUR_MS
            data = [p for p in self._price_data if now_ms <= p["timestamp"] <= end_time]
        if not data:
            return None
        prices = [self._effective(p["price"]) for p in data]
        avg = _sum(prices) / len(prices)
        ordered = sorted(prices)
        mid = len(ordered) // 2
        median = (ordered[mid - 1] + ordered[mid]) / 2 if len(ordered) % 2 == 0 else ordered[mid]
        variance = _sum([(p - avg) ** 2 for p in prices]) / len(prices)
        return {
            "min": js_min(*prices),
            "max": js_max(*prices),
            "avg": avg,
            "median": median,
            "stdDev": math.sqrt(variance),
            "sampleSize": len(prices),
        }

    def calculate_price_trend(
        self, hours_ahead: float, *, now_ms: float
    ) -> PriceTrendAnalysis | None:
        """Linear-regression trend of the effective prices of the next N hours (>= 3 prices)."""
        end_time = now_ms + hours_ahead * HOUR_MS
        future = [p for p in self._price_data if now_ms <= p["timestamp"] <= end_time]
        if len(future) < 3:
            return None
        n = len(future)
        x = list(range(n))
        y = [self._effective(p["price"]) for p in future]
        sum_x = _sum([float(v) for v in x])
        sum_y = _sum(y)
        sum_xy = _sum([x[i] * y[i] for i in range(n)])
        sum_x2 = _sum([float(v * v) for v in x])
        slope = (n * sum_xy - sum_x * sum_y) / (n * sum_x2 - sum_x * sum_x)
        mean_y = sum_y / n
        ss_total = _sum([(v - mean_y) ** 2 for v in y])
        intercept = (sum_y - slope * sum_x) / n
        ss_residual = _sum([(y[i] - ((slope * x[i]) + intercept)) ** 2 for i in range(n)])
        r_squared = (
            1 - (ss_residual / ss_total) if ss_total != 0 else _js_div(ss_residual, 0, negate=True)
        )
        threshold = 0.0001
        if slope > threshold:
            trend = "rising"
        elif slope < -threshold:
            trend = "falling"
        else:
            trend = "stable"
        return {"trend": trend, "slope": slope, "confidence": js_max(0, js_min(1, r_squared))}

    def _window_prices(self, window_hours: float, now_ms: float) -> list[float]:
        start = now_ms - window_hours * HOUR_MS
        end = now_ms + window_hours * HOUR_MS
        return [p["price"] for p in self._price_data if start <= p["timestamp"] <= end]

    def is_local_minimum(self, window_hours: float, *, now_ms: float) -> bool:
        """Whether the current price is the lowest in the window."""
        current = self.get_current_price(now_ms)
        if not current:
            return False
        prices = self._window_prices(window_hours, now_ms)
        return bool(prices) and current["price"] <= js_min(*prices)

    def is_local_maximum(self, window_hours: float, *, now_ms: float) -> bool:
        """Whether the current price is the highest in the window."""
        current = self.get_current_price(now_ms)
        if not current:
            return False
        prices = self._window_prices(window_hours, now_ms)
        return bool(prices) and current["price"] >= js_max(*prices)

    # ------------------------------------------------------------------ prices / costs
    def calculate_current_cost(self, current_power_watts: float, *, now_ms: float) -> float:
        """Return the current cost per hour for a power draw."""
        effective = self.get_effective_price(now_ms=now_ms)
        if effective == 0:
            return 0
        return (current_power_watts / 1000) * effective

    def _effective(self, raw_price: float) -> float:
        fin = self._financial
        market_inc_vat = raw_price * (1 + fin["vatPercentage"] / 100)
        if self._price_mode == "market":
            return market_inc_vat
        if self._price_mode == "market_plus":
            return market_inc_vat + fin["storageFee"]
        return market_inc_vat + fin["storageFee"] + fin["energyTax"]

    def calculate_effective_price(self, raw_price: float) -> float:
        """Effective price of a raw market price in the current price mode."""
        return self._effective(raw_price)

    def get_effective_price(
        self, timestamp: float | None = None, *, now_ms: float | None = None
    ) -> float:
        """Return the effective price for the configured price mode."""
        ts = timestamp if timestamp is not None else now_ms
        if ts is None:
            raise ValueError("timestamp or now_ms is required")
        current = self.get_current_price(ts)
        if not current:
            return 0
        return self._effective(current["price"])

    def set_price_mode(self, mode: str) -> None:
        """Set the price mode (market, market_plus or all_in)."""
        self._price_mode = mode

    def get_price_mode(self) -> str:
        """Return the price mode."""
        return self._price_mode

    def set_max_pre_heat_offset(self, offset: float) -> None:
        """Set the maximum pre-heat offset."""
        self._config["maxPreHeatOffset"] = offset

    def set_thermal_capacity(self, capacity: float) -> None:
        """Set the thermal capacity used to scale pre-heating."""
        self._thermal_capacity = js_max(0, capacity)

    def get_thermal_capacity(self) -> float:
        """Return the thermal capacity."""
        return self._thermal_capacity

    def accumulate_cost(self, delta_kwh: float, *, now_ms: float) -> float:
        """Add ``delta_kwh * effective price`` to the daily cost; returns the increment."""
        if delta_kwh <= 0:
            return 0
        effective = self.get_effective_price(now_ms=now_ms)
        if effective == 0:
            return 0
        increment = delta_kwh * effective
        self._accumulated_daily_cost += increment
        return increment

    def get_accumulated_daily_cost(self) -> float:
        """Return the cost accumulated today."""
        return self._accumulated_daily_cost

    def accumulate_hourly_cost(self, current_energy_total: float, *, now_ms: float) -> float:
        """Cost of the current (local) hour from a running energy total (kWh)."""
        hour = self._local_hour(now_ms)  # FIX #2: local hour instead of the UTC process hour
        if hour != self._current_hour:
            self._accumulated_hourly_cost = 0
            self._hour_start_energy = current_energy_total
            self._current_hour = hour
        if self._hour_start_energy == 0:
            self._hour_start_energy = current_energy_total
        delta = current_energy_total - self._hour_start_energy
        effective = self.get_effective_price(now_ms=now_ms)
        if effective > 0 and delta > 0:
            self._accumulated_hourly_cost = delta * effective
        return self._accumulated_hourly_cost

    def get_accumulated_hourly_cost(self) -> float:
        """Return the cost accumulated this hour."""
        return self._accumulated_hourly_cost

    def reset_daily_cost(self) -> None:
        """Reset the accumulated daily cost."""
        self._accumulated_daily_cost = 0
        self._last_energy_total = 0

    def set_financial_components(self, components: Mapping[str, float]) -> None:
        """Set the all-in price components."""
        merged = dict(self._financial)
        merged.update(components)
        self._financial = merged  # type: ignore[assignment]

    def get_financial_components(self) -> FinancialComponents:
        """Return the all-in price components."""
        return dict(self._financial)  # type: ignore[return-value]

    def calculate_daily_cost(
        self, daily_consumption_kwh: float, time_zone: Any = None, *, now_ms: float
    ) -> float:
        """Accumulated daily cost, or (legacy) consumption x average raw price of today."""
        if self._accumulated_daily_cost > 0:
            return self._accumulated_daily_cost
        zone = time_zone if time_zone is not None else self._tz
        today_ms = epoch_ms(start_of_local_day(from_epoch_ms(now_ms), zone))
        today_prices = [p for p in self._price_data if p["timestamp"] >= today_ms]
        if not today_prices:
            return 0
        avg = _sum([p["price"] for p in today_prices]) / len(today_prices)
        return daily_consumption_kwh * avg

    def get_price_data(self) -> list[PriceData]:
        """Return a copy of the price data."""
        return self._price_data

    def set_external_prices(
        self, prices: Any, received_at: float | None = None, *, now_ms: float
    ) -> None:
        """Set hourly prices ``{"<hour offset>": price}`` relative to the hour of ``received_at``.

        Raises ValueError for an invalid/empty object or when no valid entry remains. Prices outside
        -1..5 EUR/kWh are skipped; hours that have already ended are dropped.
        """
        anchor = hour_floor_ms(received_at if received_at is not None else now_ms)
        current_hour_start = hour_floor_ms(now_ms)
        if isinstance(prices, list):
            prices = {str(i): v for i, v in enumerate(prices)}  # JS Object.entries of an array
        if prices is None or not isinstance(prices, Mapping):
            raise ValueError("Invalid prices object: must be an object with hour offsets as keys")
        entries = list(prices.items())
        if not entries:
            raise ValueError("Invalid prices object: must contain at least one price entry")

        skipped = 0
        new_data: list[PriceData] = []
        for offset_str, price in entries:
            offset = js_parse_int(str(offset_str))
            if math.isnan(offset) or offset < 0:
                continue
            if (
                not is_js_number(price)
                or not math.isfinite(price)
                or price < EXTERNAL_PRICE_MIN
                or price > EXTERNAL_PRICE_MAX
            ):
                skipped += 1
                continue
            timestamp = anchor + offset * HOUR_MS
            if timestamp < current_hour_start:
                continue
            new_data.append(
                {
                    "timestamp": timestamp,
                    "price": price,
                    "category": self._categorize_price(price, now_ms),
                }
            )

        if not new_data:
            raise ValueError("No valid price entries found in input")
        new_data.sort(key=lambda p: p["timestamp"])
        self._keep_recent_prices(current_hour_start)
        self._price_data = new_data
        self._last_fetch = now_ms
        if skipped > 0 and skipped >= len(entries) / 4:
            _LOGGER.warning(
                "EnergyPriceOptimizer: %d of %d prices were outside %s to %s EUR/kWh and were skipped",
                skipped,
                len(entries),
                EXTERNAL_PRICE_MIN,
                EXTERNAL_PRICE_MAX,
            )

    def _keep_recent_prices(self, current_hour_start: float) -> None:
        oldest = current_hour_start - AUTO_WINDOW_HOURS * HOUR_MS
        by_hour: dict[float, PriceData] = {}
        for p in [*self._recent_prices, *self._price_data]:
            if oldest <= p["timestamp"] < current_hour_start:
                by_hour[p["timestamp"]] = p
        self._recent_prices = sorted(by_hour.values(), key=lambda p: p["timestamp"])

    def get_deviation_from_average(
        self, timestamp: float, min_samples: int = 6
    ) -> dict[str, float] | None:
        """Deviation (%) of the current effective price from the average effective price."""
        if not self.get_current_price(timestamp):
            return None
        stats = self.get_price_statistics()
        if not stats or stats["sampleSize"] < min_samples:
            return None
        current = self.get_effective_price(timestamp)
        average = stats["avg"]
        deviation = ((current - average) / js_max(abs(average), 0.005)) * 100
        return {
            "current": current,
            "average": average,
            "deviationPercent": deviation,
            "sampleSize": stats["sampleSize"],
        }

    # ------------------------------------------------------------------ persistence
    def get_state(self) -> dict[str, Any]:
        """Return persistable state (TS ``getState`` shape)."""
        return {
            "priceData": self._price_data,
            "lastFetch": self._last_fetch,
            "recentPrices": self._recent_prices,
            "accumulatedDailyCost": self._accumulated_daily_cost,
            "lastEnergyTotal": self._last_energy_total,
            "financialComponents": self._financial,
            "priceMode": self._price_mode,
            "accumulatedHourlyCost": self._accumulated_hourly_cost,
            "hourStartEnergy": self._hour_start_energy,
            "currentHour": self._current_hour,
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the persisted form."""
        state = self.get_state()
        state["thresholdMode"] = self._threshold_mode
        return state

    def restore_state(self, state: Mapping[str, Any], *, now_ms: float) -> None:
        """Restore persisted state."""
        self._price_data = list(state.get("priceData") or [])
        self._last_fetch = state.get("lastFetch") or 0
        recent = state.get("recentPrices")
        self._recent_prices = cast(
            "list[PriceData]",
            [
                p
                for p in recent
                if isinstance(p, Mapping)
                and is_js_number(p.get("timestamp"))
                and math.isfinite(p["timestamp"])
                and is_js_number(p.get("price"))
                and math.isfinite(p["price"])
            ]
            if isinstance(recent, list)
            else [],
        )
        self._accumulated_daily_cost = state.get("accumulatedDailyCost") or 0
        self._last_energy_total = state.get("lastEnergyTotal") or 0
        if state.get("financialComponents"):
            self._financial = dict(state["financialComponents"])  # type: ignore[assignment]
        if state.get("priceMode"):
            self._price_mode = state["priceMode"]
        self._accumulated_hourly_cost = state.get("accumulatedHourlyCost") or 0
        self._hour_start_energy = state.get("hourStartEnergy") or 0
        hour = self._local_hour(now_ms)
        if state.get("currentHour") == hour:
            self._current_hour = hour
        else:
            self._current_hour = hour
            self._accumulated_hourly_cost = 0
            self._hour_start_energy = 0

    def destroy(self) -> None:
        """Release resources (kept for parity with the TypeScript API)."""
        self._price_data = []
        self._recent_prices = []
        self._last_fetch = 0


def _js_div(numerator: float, denominator: float, *, negate: bool = False) -> float:
    """``1 - numerator / 0`` style JS division (only used for a zero denominator)."""
    if numerator == 0 or math.isnan(numerator):
        value = math.nan
    else:
        value = math.inf if numerator > 0 else -math.inf
    return 1 - value if negate else value
