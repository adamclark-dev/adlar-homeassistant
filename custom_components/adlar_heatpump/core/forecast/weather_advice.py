"""Port of the math in lib/shared/services/weather-forecast-service.ts (no HTTP here).

Contents: the COP-at-temperature model (linear or learned, wind convection boost, defrost
penalty), ``calculate_advice`` (heat now / wait / stable), cache-age helpers, the Open-Meteo
URL and response parsing.

Deviations from the TypeScript:
- FIX #3: Open-Meteo returned local times (``timezone=auto``) that the TS parsed as UTC. The
  URL now requests ``timezone=UTC`` and the parser applies ``utc_offset_seconds`` when present,
  so timestamps are correct for any response.
- FIX #6: the TS recommended waiting when the *peak* saving passed the 5 % threshold even if
  the saving at the chosen (good-enough / thermally feasible) hour was below 5 %. The port then
  returns the stable advice instead.
- The building time constant (``adlar_building_tau`` capability in the TS) is an attribute
  (``building_tau``); time is injected.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
import math
from typing import Any, Final, Protocol

from ..util.jscompat import js_number_str, js_round, js_to_fixed
from ..util.time_format import format_date_time_minutes

API_BASE: Final = "https://api.open-meteo.com/v1/forecast"
HOURLY_PARAMS: Final = "temperature_2m,relative_humidity_2m,wind_speed_10m,shortwave_radiation"
CACHE_DURATION_MS: Final = 60 * 60 * 1000
MAX_CACHE_AGE_MS: Final = 6 * 60 * 60 * 1000
FORECAST_HOURS: Final = 48
UPDATE_INTERVAL_MS: Final = 60 * 60 * 1000
HTTP_TIMEOUT_S: Final = 10

DEFAULT_LAT: Final = 52.37
DEFAULT_LON: Final = 4.90

COP_REFERENCE_TEMP: Final = 7.0
COP_REFERENCE_VALUE: Final = 4.0
COP_TEMP_COEFFICIENT: Final = 0.08

SAVINGS_THRESHOLD_PCT: Final = 5.0
GOOD_ENOUGH_RATIO: Final = 0.90

# DeviceConstants.FORECAST_DEFROST / FORECAST_WIND_EVAPORATOR
DEFROST_TEMP_LOW: Final = -7.0
DEFROST_TEMP_HIGH: Final = 7.0
DEFROST_HUMIDITY_THRESHOLD: Final = 80.0
DEFROST_FALLBACK_MAX_PENALTY: Final = 0.15
WIND_TEMP_UPPER_LIMIT: Final = 15.0
WIND_CONVECTION_FACTOR: Final = 0.15
WIND_MAX_TEMP_BOOST: Final = 2.0


class DefrostPenaltyModel(Protocol):
    """The parts of the DefrostLearner used here."""

    def get_defrost_penalty(self, outdoor_temp: float, humidity: float | None = None) -> float:
        """COP multiplier (≤ 1) for defrost losses."""

    def get_qualified_bucket_count(self) -> int:
        """Return number of temperature buckets with enough learned events."""


CopLookup = Callable[[float], float | None]


@dataclass(slots=True)
class HourlyForecast:
    """One forecast hour."""

    hour: int
    timestamp: float  # epoch ms
    temperature: float
    humidity: float | None = None
    wind_speed: float | None = None
    solar_radiation: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict (absent fields dropped)."""
        out: dict[str, Any] = {
            "hour": self.hour,
            "timestamp": self.timestamp,
            "temperature": self.temperature,
        }
        if self.humidity is not None:
            out["humidity"] = self.humidity
        if self.wind_speed is not None:
            out["windSpeed"] = self.wind_speed
        if self.solar_radiation is not None:
            out["solarRadiation"] = self.solar_radiation
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HourlyForecast:
        """Build from the TS shape."""
        return cls(
            hour=int(data.get("hour", 0)),
            timestamp=float(data.get("timestamp", 0)),
            temperature=data.get("temperature"),  # type: ignore[arg-type]
            humidity=data.get("humidity"),
            wind_speed=data.get("windSpeed"),
            solar_radiation=data.get("solarRadiation"),
        )


@dataclass(slots=True)
class WeatherForecast:
    """A received forecast."""

    received_at: float
    valid_until: float
    latitude: float
    longitude: float
    hourly: list[HourlyForecast] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "receivedAt": self.received_at,
            "validUntil": self.valid_until,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "hourly": [h.to_dict() for h in self.hourly],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WeatherForecast:
        """Build from the TS shape."""
        return cls(
            received_at=float(data["receivedAt"]),
            valid_until=float(data["validUntil"]),
            latitude=data.get("latitude"),  # type: ignore[arg-type]
            longitude=data.get("longitude"),  # type: ignore[arg-type]
            hourly=[HourlyForecast.from_dict(h) for h in data.get("hourly") or []],
        )


@dataclass(slots=True)
class ForecastAdvice:
    """Heating timing advice."""

    delay_hours: int
    expected_cop: float
    current_cop: float
    expected_temp: float
    current_temp: float
    pct_savings: float
    trend: str  # 'rising' | 'dropping' | 'stable'
    advice_text: str

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "delayHours": self.delay_hours,
            "expectedCop": self.expected_cop,
            "currentCop": self.current_cop,
            "expectedTemp": self.expected_temp,
            "currentTemp": self.current_temp,
            "pctSavings": self.pct_savings,
            "trend": self.trend,
            "adviceText": self.advice_text,
        }


# ── location / HTTP helpers (pure) ────────────────────────────────────────────


def is_location_user_set(lat: Any, lon: Any) -> bool:
    """Return True when the configured location differs from the default (Amsterdam)."""
    if not _is_number(lat) or not _is_number(lon):
        return False
    return bool(abs(lat - DEFAULT_LAT) > 0.005 or abs(lon - DEFAULT_LON) > 0.005)


def build_open_meteo_url(lat: float | None, lon: float | None) -> str:
    """Open-Meteo forecast URL (FIX #3: ``timezone=UTC``)."""
    lat_v = DEFAULT_LAT if lat is None else lat
    lon_v = DEFAULT_LON if lon is None else lon
    return (
        f"{API_BASE}?latitude={js_number_str(lat_v)}&longitude={js_number_str(lon_v)}"
        f"&hourly={HOURLY_PARAMS}&forecast_hours={FORECAST_HOURS}&timezone=UTC"
    )


def _parse_open_meteo_time(value: str, utc_offset_seconds: float) -> float:
    """Parse ``YYYY-MM-DDTHH:MM`` (local to the response) into epoch ms."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
        return dt.timestamp() * 1000 - utc_offset_seconds * 1000
    return dt.timestamp() * 1000


def _at(values: Any, index: int) -> Any:
    if isinstance(values, list) and index < len(values):
        return values[index]
    return None


def parse_open_meteo_response(data: Mapping[str, Any], now_ms: float) -> WeatherForecast:
    """Convert an Open-Meteo JSON response to a :class:`WeatherForecast`.

    Raises KeyError/TypeError/ValueError for malformed responses.
    """
    hourly_raw = data["hourly"]
    times = hourly_raw["time"]
    offset = data.get("utc_offset_seconds") or 0
    hourly = [
        HourlyForecast(
            hour=index,
            timestamp=_parse_open_meteo_time(time, float(offset)),
            temperature=hourly_raw["temperature_2m"][index],
            humidity=_at(hourly_raw.get("relative_humidity_2m"), index),
            wind_speed=_at(hourly_raw.get("wind_speed_10m"), index),
            solar_radiation=_at(hourly_raw.get("shortwave_radiation"), index),
        )
        for index, time in enumerate(times)
    ]
    return WeatherForecast(
        received_at=now_ms,
        valid_until=now_ms + CACHE_DURATION_MS,
        latitude=data.get("latitude"),  # type: ignore[arg-type]
        longitude=data.get("longitude"),  # type: ignore[arg-type]
        hourly=hourly,
    )


def cached_forecast_fallback(
    cached: WeatherForecast | None, now_ms: float
) -> WeatherForecast | None:
    """Forecast to use after a failed fetch: the cache while younger than 6 hours."""
    if cached is not None and (now_ms - cached.received_at) < MAX_CACHE_AGE_MS:
        return cached
    return None


def format_last_fetch_summary(
    forecast: WeatherForecast, now_ms: float, time_zone: tzinfo | str
) -> str:
    """Diagnostic text ``YYYY-MM-DD HH:MM | T:3.1°C | W:14km/h | S:0W/m² | H:88%``."""
    current = forecast.hourly[0] if forecast.hourly else None
    ts = format_date_time_minutes(datetime.fromtimestamp(now_ms / 1000, tz=UTC), time_zone)
    temp = (
        f"T:{js_to_fixed(current.temperature, 1)}°C"
        if current is not None and current.temperature is not None
        else "T:?"
    )
    wind = (
        f"W:{js_to_fixed(current.wind_speed, 0)}km/h"
        if current is not None and current.wind_speed is not None
        else "W:?"
    )
    solar = (
        f"S:{js_to_fixed(current.solar_radiation, 0)}W/m²"
        if current is not None and current.solar_radiation is not None
        else "S:?"
    )
    hum = (
        f"H:{js_to_fixed(current.humidity, 0)}%"
        if current is not None and current.humidity is not None
        else "H:?"
    )
    return f"{ts} | {temp} | {wind} | {solar} | {hum}"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# ── COP model ────────────────────────────────────────────────────────────────


def linear_cop_model(outdoor_temp: float) -> float:
    """Fallback COP curve (A7/W35 = 4.0, 0.08 per °C, clamped 1.5–7)."""
    cop = COP_REFERENCE_VALUE + (outdoor_temp - COP_REFERENCE_TEMP) * COP_TEMP_COEFFICIENT
    return max(1.5, min(7.0, cop))


def effective_evaporator_temp(temperature: float, wind_speed: float | None) -> float:
    """Outdoor temperature plus the forced-convection boost (max +2 °C)."""
    if wind_speed is None or wind_speed <= 0:
        return temperature
    if temperature > WIND_TEMP_UPPER_LIMIT:
        return temperature
    below = max(0.0, WIND_TEMP_UPPER_LIMIT - temperature)
    normalized = min(below / WIND_TEMP_UPPER_LIMIT, 1.0)
    boost = WIND_CONVECTION_FACTOR * math.sqrt(wind_speed) * normalized
    return temperature + min(WIND_MAX_TEMP_BOOST, boost)


def static_defrost_factor(temperature: float, humidity: float | None) -> float:
    """Humidity/temperature defrost penalty used without a learned model."""
    if temperature < DEFROST_TEMP_LOW or temperature > DEFROST_TEMP_HIGH:
        return 1.0
    if humidity is None:
        temp_factor = max(0.0, 1.0 - abs(temperature) / DEFROST_TEMP_HIGH)
        return 1.0 - (DEFROST_FALLBACK_MAX_PENALTY * 0.5 * temp_factor)
    if humidity <= DEFROST_HUMIDITY_THRESHOLD:
        return 1.0
    temp_factor = max(0.0, 1.0 - abs(temperature) / DEFROST_TEMP_HIGH)
    humidity_factor = (humidity - DEFROST_HUMIDITY_THRESHOLD) / (100.0 - DEFROST_HUMIDITY_THRESHOLD)
    return 1.0 - (DEFROST_FALLBACK_MAX_PENALTY * temp_factor * humidity_factor)


class WeatherAdvisor:
    """Holds the current forecast and derives COP-based heating advice from it."""

    def __init__(
        self,
        *,
        cop_lookup: CopLookup | None = None,
        defrost_learner: DefrostPenaltyModel | None = None,
        building_tau: float | None = None,
    ) -> None:
        """Create an advisor (learned COP lookup / defrost model optional)."""
        self.cop_lookup = cop_lookup
        self.defrost_learner = defrost_learner
        self.building_tau = building_tau
        self.forecast: WeatherForecast | None = None

    # ── forecast access ───────────────────────────────────────────────────────

    def set_forecast(self, forecast: WeatherForecast | None) -> None:
        """Replace the cached forecast."""
        self.forecast = forecast

    def has_fresh_forecast(self, now_ms: float) -> bool:
        """Forecast younger than its validity (1 h)."""
        return self.forecast is not None and now_ms < self.forecast.valid_until

    def get_temp_at(self, hours_ahead: int) -> float | None:
        """Forecast temperature ``hours_ahead`` hours from the first entry."""
        if self.forecast is None or hours_ahead < 0 or hours_ahead >= len(self.forecast.hourly):
            return None
        return self.forecast.hourly[hours_ahead].temperature

    def get_current_solar_radiation(self) -> float | None:
        """Solar radiation of the first forecast hour (W/m²)."""
        if self.forecast is None or not self.forecast.hourly:
            return None
        return self.forecast.hourly[0].solar_radiation

    def get_current_wind_speed(self) -> float | None:
        """Wind speed of the first forecast hour (km/h)."""
        if self.forecast is None or not self.forecast.hourly:
            return None
        return self.forecast.hourly[0].wind_speed

    # ── COP ───────────────────────────────────────────────────────────────────

    def estimate_cop(
        self,
        outdoor_temp: float,
        humidity: float | None = None,
        wind_speed: float | None = None,
    ) -> float:
        """Return base COP (learned or linear) + wind boost × defrost factor, clamped 1.5–7."""
        if self.cop_lookup is not None:
            learned = self.cop_lookup(outdoor_temp)
            if learned is not None and learned > 0:
                base = max(1.5, min(7.0, learned))
            else:
                base = linear_cop_model(outdoor_temp)
        else:
            base = linear_cop_model(outdoor_temp)

        effective = effective_evaporator_temp(outdoor_temp, wind_speed)
        if effective != outdoor_temp:
            base += (effective - outdoor_temp) * COP_TEMP_COEFFICIENT

        if self.defrost_learner is not None:
            factor = self.defrost_learner.get_defrost_penalty(outdoor_temp, humidity)
        else:
            factor = static_defrost_factor(outdoor_temp, humidity)
        return max(1.5, min(7.0, base * factor))

    def get_current_cop_correction_pct(self) -> float | None:
        """Net wind/defrost COP correction of the first forecast hour (%, 0.1 precision)."""
        if self.forecast is None or not self.forecast.hourly:
            return None
        current = self.forecast.hourly[0]
        base = self.estimate_cop(current.temperature)
        corrected = self.estimate_cop(current.temperature, current.humidity, current.wind_speed)
        if base == 0:
            return None
        return js_round(((corrected - base) / base) * 1000) / 10

    # ── advice ────────────────────────────────────────────────────────────────

    def calculate_advice(
        self, current_outdoor_temp: float, max_delay_hours: int = 12
    ) -> ForecastAdvice | None:
        """Heat now, wait for a better COP, or no forecast advantage."""
        forecast = self.forecast
        if forecast is None or len(forecast.hourly) < 2:
            return None
        hourly = forecast.hourly

        current_cop = self.estimate_cop(current_outdoor_temp)
        look_ahead = min(max_delay_hours, len(hourly) - 1)

        peak_hour, peak_temp, peak_cop = 0, current_outdoor_temp, current_cop
        trough_hour, trough_temp, trough_cop = 0, current_outdoor_temp, current_cop
        for h in range(1, look_ahead + 1):
            entry = hourly[h]
            if entry.temperature is None:
                continue
            hour_cop = self.estimate_cop(entry.temperature, entry.humidity, entry.wind_speed)
            if hour_cop > peak_cop:
                peak_hour, peak_temp, peak_cop = h, entry.temperature, hour_cop
            if hour_cop < trough_cop:
                trough_hour, trough_temp, trough_cop = h, entry.temperature, hour_cop

        pct_rising = (1 - current_cop / peak_cop) * 100 if current_cop > 0 else 0.0
        pct_dropping = (1 - trough_cop / current_cop) * 100 if current_cop > 0 else 0.0
        threshold = SAVINGS_THRESHOLD_PCT
        first_humidity = hourly[0].humidity if hourly else None

        if pct_rising >= threshold and peak_hour > 0:
            good_enough = current_cop + (peak_cop - current_cop) * GOOD_ENOUGH_RATIO
            best_hour = peak_hour
            for h in range(1, peak_hour):
                entry = hourly[h]
                if entry.temperature is not None:
                    hour_cop = self.estimate_cop(
                        entry.temperature, entry.humidity, entry.wind_speed
                    )
                    if hour_cop >= good_enough:
                        best_hour = h
                        break

            if not self._is_delay_feasible(best_hour):
                best_hour = self._max_feasible_delay()
                if best_hour <= 0:
                    return self._stable_advice(current_outdoor_temp, current_cop)

            best_entry = hourly[best_hour] if best_hour < len(hourly) else None
            best_temp = (
                best_entry.temperature
                if best_entry is not None and best_entry.temperature is not None
                else peak_temp
            )
            best_cop = self.estimate_cop(
                best_temp,
                best_entry.humidity if best_entry else None,
                best_entry.wind_speed if best_entry else None,
            )
            actual_savings = (1 - current_cop / best_cop) * 100

            # FIX #6: only advise waiting when the saving at the chosen hour meets the threshold.
            if actual_savings < threshold:
                return self._stable_advice(current_outdoor_temp, current_cop)

            suffix = self._defrost_suffix(current_outdoor_temp, first_humidity)
            savings = js_round(actual_savings)
            return ForecastAdvice(
                delay_hours=best_hour,
                expected_cop=best_cop,
                current_cop=current_cop,
                expected_temp=best_temp,
                current_temp=current_outdoor_temp,
                pct_savings=savings,
                trend="rising",
                advice_text=(
                    f"Wacht {best_hour}u, {js_number_str(savings)}% zuiniger bij "
                    f"{js_to_fixed(best_temp, 0)}°C{suffix}"
                ),
            )

        if pct_dropping >= threshold and trough_hour > 0:
            suffix = self._defrost_suffix(current_outdoor_temp, first_humidity)
            dropping = js_round(pct_dropping)
            return ForecastAdvice(
                delay_hours=-trough_hour,
                expected_cop=trough_cop,
                current_cop=current_cop,
                expected_temp=trough_temp,
                current_temp=current_outdoor_temp,
                pct_savings=-dropping,
                trend="dropping",
                advice_text=(
                    f"Verwarm nú, over {trough_hour}u {js_number_str(dropping)}% "
                    f"minder rendement{suffix}"
                ),
            )

        return self._stable_advice(current_outdoor_temp, current_cop)

    def _stable_advice(self, current_temp: float, current_cop: float) -> ForecastAdvice:
        humidity = (
            self.forecast.hourly[0].humidity
            if self.forecast is not None and self.forecast.hourly
            else None
        )
        suffix = self._defrost_suffix(current_temp, humidity)
        return ForecastAdvice(
            delay_hours=0,
            expected_cop=current_cop,
            current_cop=current_cop,
            expected_temp=current_temp,
            current_temp=current_temp,
            pct_savings=0,
            trend="stable",
            advice_text=f"Geen forecast-voordeel{suffix}",
        )

    def _defrost_suffix(self, outdoor_temp: float, humidity: float | None) -> str:
        learner = self.defrost_learner
        if learner is None or learner.get_qualified_bucket_count() == 0:
            return ""
        penalty = learner.get_defrost_penalty(outdoor_temp, humidity)
        pct = js_round((1 - penalty) * 100)
        if pct < 3:
            return ""
        return f" (❄️-{js_number_str(pct)}%)"

    def _is_delay_feasible(self, delay_hours: float) -> bool:
        tau = self.building_tau
        if tau is None or tau <= 0:
            return True
        return delay_hours <= tau / 3

    def _max_feasible_delay(self) -> int:
        tau = self.building_tau
        if tau is None or tau <= 0:
            return 12
        return math.floor(tau / 3)
