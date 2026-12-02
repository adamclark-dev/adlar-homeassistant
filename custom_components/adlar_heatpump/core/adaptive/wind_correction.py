"""Pure math/learning of lib/tuya/services/wind-correction-service.ts.

correction = alpha * windSpeed * deltaT / 100, capped at ``wind_max_correction``.

Homey coupling is replaced by explicit inputs: the settings (``wind_correction_enabled``,
``wind_alpha_manual``, ``wind_max_correction``) are passed as a mapping, the Open-Meteo fallback
wind speed per call, and the clock as ``now_ms``. The TS service persists the learned alpha every
10 learning cycles; ``learn_alpha_from_residual`` returns True at those moments so the caller can
save :meth:`WindCorrection.to_dict` (the TS store keys are kept in that dict).
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
import math
from typing import Any, TypedDict

from ..util.jscompat import is_js_number, js_min, js_number_str

_LOGGER = logging.getLogger(__name__)

FLOW_CARD_TTL_MS = 1 * 60 * 60 * 1000
DEFAULT_ALPHA = 0.006
MIN_ALPHA = 0.001
MAX_ALPHA = 0.02
LEARNING_RATE = 0.01
MIN_WIND_FOR_LEARNING = 5
MIN_DELTA_T_FOR_LEARNING = 5
DEFAULT_MAX_CORRECTION = 3.0


class WindCorrectionResult(TypedDict):
    """Result of :meth:`WindCorrection.calculate_correction` (TS keys)."""

    correction: float
    windSpeed: float
    deltaT: float
    alpha: float
    alphaSource: str
    capped: bool


class EffectiveAlpha(TypedDict):
    """Alpha coefficient and its source ('manual', 'learned' or 'default')."""

    alpha: float
    source: str


def _setting_or(settings: Mapping[str, Any], key: str, fallback: float) -> float:
    """``(getSetting(key) as number) || fallback``."""
    value = settings.get(key)
    if (
        value is None
        or value is False
        or value == 0
        or (isinstance(value, float) and math.isnan(value))
    ):
        return fallback
    return value  # type: ignore[no-any-return]


class WindCorrection:
    """Wind-driven heat loss correction with EMA-learned sensitivity alpha."""

    def __init__(self) -> None:
        """Create the service without learned data."""
        self.last_received_timestamp: float = 0
        self.external_wind_speed: float | None = None  # TS capability adlar_external_wind_speed
        self.learned_alpha: float = DEFAULT_ALPHA
        self.learning_count: int = 0

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict[str, Any]:
        """Return persistable state (TS store keys)."""
        return {
            "wind_learned_alpha": self.learned_alpha,
            "wind_learning_count": self.learning_count,
            "external_wind_speed": self.external_wind_speed,
            "external_wind_speed_timestamp": self.last_received_timestamp or None,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> WindCorrection:
        """Create the service from persisted state."""
        wind = cls()
        if data:
            wind.restore(
                stored_alpha=data.get("wind_learned_alpha"),
                stored_count=data.get("wind_learning_count"),
                stored_timestamp=data.get("external_wind_speed_timestamp"),
                stored_wind_speed=data.get("external_wind_speed"),
            )
        return wind

    def restore(
        self,
        *,
        stored_alpha: Any = None,
        stored_count: Any = None,
        stored_timestamp: Any = None,
        stored_wind_speed: Any = None,
    ) -> None:
        """Port of ``restoreLearnedAlpha`` (store values may be missing or invalid)."""
        if stored_alpha is not None and is_js_number(stored_alpha) and stored_alpha > 0:
            self.learned_alpha = stored_alpha
            self.learning_count = stored_count or 0
        if stored_timestamp and is_js_number(stored_timestamp):
            self.last_received_timestamp = stored_timestamp
        if stored_wind_speed is not None and is_js_number(stored_wind_speed):
            self.external_wind_speed = stored_wind_speed

    # ------------------------------------------------------------------ inputs
    def receive_external_wind_speed(self, wind_speed: Any, *, now_ms: float) -> None:
        """Accept a wind speed in km/h (0-200); raises ValueError otherwise."""
        if not is_js_number(wind_speed) or math.isnan(wind_speed):
            raise ValueError(f"Invalid wind speed value: {wind_speed}")
        if wind_speed < 0 or wind_speed > 200:
            raise ValueError(
                f"Wind speed out of valid range: {js_number_str(wind_speed)} km/h (must be 0-200 km/h)"
            )
        self.external_wind_speed = wind_speed
        self.last_received_timestamp = now_ms

    def get_wind_speed(
        self, *, now_ms: float, forecast_wind_speed: float | None = None
    ) -> float | None:
        """Wind speed: fresh received value (1 h TTL), else the forecast, else None."""
        wind = self.external_wind_speed
        is_fresh = (
            self.last_received_timestamp > 0
            and (now_ms - self.last_received_timestamp) < FLOW_CARD_TTL_MS
        )
        if wind is not None and 0 <= wind <= 200 and is_fresh:
            return wind
        if forecast_wind_speed is not None and 0 <= forecast_wind_speed <= 200:
            return forecast_wind_speed
        return None

    # ------------------------------------------------------------------ correction
    def get_effective_alpha(self, settings: Mapping[str, Any]) -> EffectiveAlpha:
        """Return the wind coefficient in use and its source."""
        manual = _setting_or(settings, "wind_alpha_manual", 0)
        if manual > 0:
            return {"alpha": manual, "source": "manual"}
        if self.learning_count > 10 and self.learned_alpha > 0:
            return {"alpha": self.learned_alpha, "source": "learned"}
        return {"alpha": DEFAULT_ALPHA, "source": "default"}

    def calculate_correction(
        self,
        indoor_temp: float,
        outdoor_temp: float,
        settings: Mapping[str, Any],
        *,
        now_ms: float,
        forecast_wind_speed: float | None = None,
    ) -> WindCorrectionResult:
        """Return the setpoint correction for the current wind speed."""
        wind = self.get_wind_speed(now_ms=now_ms, forecast_wind_speed=forecast_wind_speed)
        delta_t = indoor_temp - outdoor_temp
        effective = self.get_effective_alpha(settings)
        alpha, source = effective["alpha"], effective["source"]
        max_correction = _setting_or(settings, "wind_max_correction", DEFAULT_MAX_CORRECTION)

        no_correction: WindCorrectionResult = {
            "correction": 0,
            "windSpeed": wind or 0,
            "deltaT": delta_t,
            "alpha": alpha,
            "alphaSource": source,
            "capped": False,
        }
        if not settings.get("wind_correction_enabled"):
            return no_correction
        if wind is None or wind < 5:
            return no_correction
        if delta_t <= 5:
            return no_correction

        raw = (alpha * wind * delta_t) / 100
        return {
            "correction": js_min(raw, max_correction),
            "windSpeed": wind,
            "deltaT": delta_t,
            "alpha": alpha,
            "alphaSource": source,
            "capped": raw > max_correction,
        }

    def learn_alpha_from_residual(
        self,
        predicted_loss: float,
        actual_loss: float,
        base_ua: float,
        *,
        indoor_temp: float | None,
        outdoor_temp: float | None,
        now_ms: float,
        forecast_wind_speed: float | None = None,
    ) -> bool:
        """EMA-learn alpha from a positive heat-loss residual. Returns True when TS would persist."""
        wind = self.get_wind_speed(now_ms=now_ms, forecast_wind_speed=forecast_wind_speed)
        if wind is None or wind < MIN_WIND_FOR_LEARNING:
            return False
        if indoor_temp is None or outdoor_temp is None:
            return False
        delta_t = indoor_temp - outdoor_temp
        if delta_t < MIN_DELTA_T_FOR_LEARNING:
            return False
        residual = actual_loss - predicted_loss
        if residual <= 0:
            return False
        denominator = wind * delta_t * base_ua
        implied = (residual * 100) / denominator if denominator else math.inf
        if implied < MIN_ALPHA or implied > MAX_ALPHA:
            return False
        self.learned_alpha = (1 - LEARNING_RATE) * self.learned_alpha + LEARNING_RATE * implied
        self.learning_count += 1
        return self.learning_count % 10 == 0

    def is_configured(
        self,
        settings: Mapping[str, Any],
        *,
        now_ms: float,
        forecast_wind_speed: float | None = None,
    ) -> bool:
        """Whether wind correction can be applied."""
        return (
            settings.get("wind_correction_enabled") is True
            and self.get_wind_speed(now_ms=now_ms, forecast_wind_speed=forecast_wind_speed)
            is not None
        )

    def get_lookup_table(self, settings: Mapping[str, Any]) -> list[dict[str, float]]:
        """Return corrections for a range of wind speeds."""
        alpha = self.get_effective_alpha(settings)["alpha"]
        max_correction = _setting_or(settings, "wind_max_correction", DEFAULT_MAX_CORRECTION)
        return [
            {
                "wind": wind,
                "deltaT": delta_t,
                "correction": js_min((alpha * wind * delta_t) / 100, max_correction),
            }
            for wind in (10, 20, 30, 40, 50)
            for delta_t in (10, 15, 20, 25)
        ]

    def get_diagnostics(
        self,
        settings: Mapping[str, Any],
        *,
        now_ms: float,
        forecast_wind_speed: float | None = None,
    ) -> dict[str, Any]:
        """Return diagnostics of the wind correction."""
        effective = self.get_effective_alpha(settings)
        return {
            "enabled": settings.get("wind_correction_enabled") is True,
            "windSpeed": self.get_wind_speed(
                now_ms=now_ms, forecast_wind_speed=forecast_wind_speed
            ),
            "lastReceivedTimestamp": self.last_received_timestamp or None,
            "effectiveAlpha": effective["alpha"],
            "alphaSource": effective["source"],
            "learnedAlpha": self.learned_alpha,
            "learningCount": self.learning_count,
            "maxCorrection": _setting_or(settings, "wind_max_correction", DEFAULT_MAX_CORRECTION),
        }
