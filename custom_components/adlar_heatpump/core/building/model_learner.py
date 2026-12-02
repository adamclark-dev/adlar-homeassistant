"""Port of lib/shared/adaptive/building-model-learner.ts (RLS building model, ADR-056/057/062/066).

Physical model ``dT/dt = (1/C)·[P_heating − UA·(T_in − T_out) + g·Solar + P_int]`` learned with
recursive least squares on ``θ = [1/C, UA/C, g/C, P_int/C]``.

State is persisted with :meth:`BuildingModelLearner.get_state` / :meth:`restore_state` in the
same camelCase JSON layout as the TypeScript ``getState()``, so stored states stay compatible.
Arithmetic follows the TypeScript operation order so results match the original bit for bit.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
import logging
import math
from typing import Any, Literal

from ..util.jscompat import js_number_str, js_to_fixed
from ..util.time_format import from_epoch_ms, get_zoned_hour

_LOGGER = logging.getLogger(__name__)

BuildingProfileType = Literal["light", "average", "heavy", "passive"]


@dataclass(frozen=True, slots=True)
class BuildingProfile:
    """Typical parameters of a building type."""

    C: float  # Thermal mass (kWh/°C)
    UA: float  # Heat loss coefficient (kW/°C)
    g: float  # Solar gain factor
    p_int: float  # Internal heat gains (kW)

    def to_dict(self) -> dict[str, float]:
        """TS-shaped dict ``{C, UA, g, pInt}``."""
        return {"C": self.C, "UA": self.UA, "g": self.g, "pInt": self.p_int}


BUILDING_PROFILES: dict[str, BuildingProfile] = {
    "light": BuildingProfile(C=7, UA=0.35, g=0.4, p_int=0.3),
    "average": BuildingProfile(C=15, UA=0.3, g=0.5, p_int=0.3),
    "heavy": BuildingProfile(C=20, UA=0.25, g=0.4, p_int=0.35),
    "passive": BuildingProfile(C=30, UA=0.05, g=0.6, p_int=0.25),
}


def get_p_int_multiplier(hour: float) -> float:
    """Time-of-day P_int multiplier (ADR-056): night 0.4, day 1.0, evening 1.8."""
    if hour >= 23 or hour < 6:
        return 0.4
    if 6 <= hour < 18:
        return 1.0
    return 1.8


def get_dynamic_p_int(hour: float, base_p_int: float) -> float:
    """Return internal gains for the hour of day."""
    return base_p_int * get_p_int_multiplier(hour)


@dataclass(slots=True)
class BuildingModelConfig:
    """Learner configuration (TS ``BuildingModelConfig``)."""

    forgetting_factor: float | None = 0.999
    initial_covariance: float = 100
    min_samples_for_confidence: float = 288
    building_profile: str | None = None
    enable_dynamic_p_int: bool = False
    time_zone: str | None = None
    emitter_delay_minutes: float = 0


@dataclass(slots=True)
class Measurement:
    """One sample for the learner (TS ``MeasurementData``); timestamps in epoch ms."""

    timestamp: float
    t_indoor: float
    t_outdoor: float
    p_heating: float
    solar_radiation: float | None = None
    solar_source: str | None = None
    delta_t_per_hour: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict (camelCase keys; ``None`` optionals omitted)."""
        out: dict[str, Any] = {
            "timestamp": self.timestamp,
            "tIndoor": self.t_indoor,
            "tOutdoor": self.t_outdoor,
            "pHeating": self.p_heating,
        }
        if self.solar_radiation is not None:
            out["solarRadiation"] = self.solar_radiation
        if self.solar_source is not None:
            out["solarSource"] = self.solar_source
        out["deltaTPerHour"] = self.delta_t_per_hour
        out.update(self.extra)
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Measurement:
        """Build from a TS-shaped dict."""
        known = {
            "timestamp",
            "tIndoor",
            "tOutdoor",
            "pHeating",
            "solarRadiation",
            "solarSource",
            "deltaTPerHour",
        }
        return cls(
            timestamp=data["timestamp"],
            t_indoor=data["tIndoor"],
            t_outdoor=data["tOutdoor"],
            p_heating=data["pHeating"],
            solar_radiation=data.get("solarRadiation"),
            solar_source=data.get("solarSource"),
            delta_t_per_hour=data.get("deltaTPerHour") or 0.0,
            extra={k: v for k, v in data.items() if k not in known},
        )


@dataclass(frozen=True, slots=True)
class BuildingModel:
    """Physical parameters derived from θ."""

    C: float
    UA: float
    g: float
    p_int: float
    tau: float
    confidence: float

    def to_dict(self) -> dict[str, float]:
        """TS-shaped dict."""
        return {
            "C": self.C,
            "UA": self.UA,
            "g": self.g,
            "pInt": self.p_int,
            "tau": self.tau,
            "confidence": self.confidence,
        }


@dataclass(frozen=True, slots=True)
class RestoreResult:
    """Outcome of :meth:`BuildingModelLearner.restore_state` (ADR-062 §2.5)."""

    restored: bool
    reasons: list[str]
    covariance_projected: bool

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "restored": self.restored,
            "reasons": list(self.reasons),
            "covarianceProjected": self.covariance_projected,
        }


# Constants (TS static readonly members)
MEASUREMENT_BOUNDS = {
    "dT_dt_max": 10.0,
    "pHeating_min": 0.0,
    "pHeating_max": 20.0,
    "tIndoor_min": 5.0,
    "tIndoor_max": 35.0,
    "tOutdoor_min": -25.0,
    "tOutdoor_max": 50.0,
    "solarRadiation_max": 1200.0,
}
WINDOW = {"WINDOW_MINUTES": 60, "MAX_GAP_MINUTES": 7.5}
LAMBDA = {"MIN": 0.9985, "MAX": 0.9995, "DEFAULT": 0.999}
EMITTER_FILTER = {"MAX_MINUTES": 360, "RESET_GAP_MINUTES": 60}
EMITTER_RESTART = {
    "MIN_JUMP_MINUTES": 60,
    "SUSPECT_C": 39.5,
    "SUSPECT_TAU_HOURS": 500,
    "SUSPECT_PINT_KW": 1.0,
}
BOUNDED_STEP = {"AFTER_CONSECUTIVE_REVERTS": 12, "BISECTION_STEPS": 40}
PREDICTION_ERROR = {"WINDOW_HOURS": 24, "MIN_RESIDUALS": 12}
RLS_COVARIANCE = {
    "INITIAL": 100,
    "P_FLOOR": 0.0001,
    "P_CEILING": 1.0,
    "TRACE_MAX": 4.0,
    "TRACE_HEALTHY_MIN": 4 * 0.0001,
}
THETA_BOUNDS = {
    "theta0_min": 1 / 40,
    "theta0_max": 1 / 5,
    "tau_min": 1.25,
    "tau_max": 800,
    "ua_min": 0.03,
    "ua_max": 1.5,
    "g_c_min": 0.2 / 40,
    "g_c_max": 0.8 / 5,
    "pint_c_min": 0.1 / 40,
    "pint_c_max": 0.6 / 5,
}
MAX_THETA_CHANGE_RATIO = 0.05


def forgetting_factor_migration(value: object) -> float | None:
    """Return replacement for a stored forgetting factor outside the valid range, else ``None``."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return LAMBDA["DEFAULT"] if value < LAMBDA["MIN"] or value > LAMBDA["MAX"] else None


def _outside(value: float, lo: float, hi: float) -> bool:
    return not (lo <= value <= hi)


def theta_violations(theta: Sequence[float]) -> list[str]:
    """One message per violated θ bound (empty = valid); bounds inclusive."""
    b = THETA_BOUNDS
    violations: list[str] = []
    if _outside(theta[0], b["theta0_min"], b["theta0_max"]):
        violations.append(
            f"C {js_to_fixed(_div(1, theta[0]), 2)} kWh/°C outside "
            f"[{js_number_str(1 / b['theta0_max'])}, {js_number_str(1 / b['theta0_min'])}]"
        )
    if not theta[1] > 0:
        violations.append(f"θ[1] (UA/C) {js_number_str(theta[1])} not positive")
    else:
        tau = 1 / theta[1]
        if _outside(tau, b["tau_min"], b["tau_max"]):
            violations.append(
                f"τ {js_to_fixed(tau, 1)}h outside [{js_number_str(b['tau_min'])}, {js_number_str(b['tau_max'])}]"
            )
        if theta[0] > 0:
            ua = theta[1] / theta[0]
            if _outside(ua, b["ua_min"], b["ua_max"]):
                violations.append(
                    f"UA {js_to_fixed(ua, 3)} kW/°C outside "
                    f"[{js_number_str(b['ua_min'])}, {js_number_str(b['ua_max'])}]"
                )
    if _outside(theta[2], b["g_c_min"], b["g_c_max"]):
        violations.append(
            f"θ[2] (g/C) {js_to_fixed(theta[2], 6)} outside "
            f"[{js_to_fixed(b['g_c_min'], 6)}, {js_to_fixed(b['g_c_max'], 6)}]"
        )
    if _outside(theta[3], b["pint_c_min"], b["pint_c_max"]):
        violations.append(
            f"θ[3] (P_int/C) {js_to_fixed(theta[3], 6)} outside "
            f"[{js_to_fixed(b['pint_c_min'], 6)}, {js_to_fixed(b['pint_c_max'], 6)}]"
        )
    return violations


def _div(a: float, b: float) -> float:
    """JS division (``x / 0`` gives ±Infinity or NaN instead of raising)."""
    if b == 0:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def _largest_valid_fraction(start: Sequence[float], step: Sequence[float]) -> float:
    lo = 0.0
    hi = 1.0
    for _ in range(BOUNDED_STEP["BISECTION_STEPS"]):
        mid = (lo + hi) / 2
        candidate = [v + mid * step[i] for i, v in enumerate(start)]
        if not theta_violations(candidate):
            lo = mid
        else:
            hi = mid
    return lo


def _js_or_zero(value: float | None) -> float:
    """JS ``value || 0`` for an optional number."""
    if value is None or math.isnan(value):
        return 0
    return value


def _js_sign(x: float) -> float:
    if math.isnan(x):
        return math.nan
    if x > 0:
        return 1.0
    if x < 0:
        return -1.0
    return x


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    total = 0.0
    for i, val in enumerate(a):
        total = total + val * b[i]
    return total


def _mat_vec(m: Sequence[Sequence[float]], v: Sequence[float]) -> list[float]:
    return [_dot(row, v) for row in m]


def _outer(a: Sequence[float], b: Sequence[float]) -> list[list[float]]:
    return [[ai * bi for bi in b] for ai in a]


def _mat_mul(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> list[list[float]]:
    out: list[list[float]] = []
    for row in a:
        new_row: list[float] = []
        for j in range(len(b[0])):
            total = 0.0
            for k, val in enumerate(row):
                total = total + val * b[k][j]
            new_row.append(total)
        out.append(new_row)
    return out


def symmetric_eigen(p: Sequence[Sequence[float]]) -> tuple[list[float], list[list[float]]]:
    """Cyclic Jacobi eigen-decomposition of the symmetric part (eigenvectors as columns)."""
    n = len(p)
    a = [[(p[i][j] + p[j][i]) / 2 for j in range(n)] for i in range(n)]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for _sweep in range(60):
        off = 0.0
        for i in range(n):
            for j in range(i + 1, n):
                off += a[i][j] * a[i][j]
        if off < 1e-24:
            break
        for pp in range(n):
            for q in range(pp + 1, n):
                if abs(a[pp][q]) < 1e-300:
                    continue
                theta = (a[q][q] - a[pp][pp]) / (2 * a[pp][q])
                sign = _js_sign(theta if (theta != 0 and not math.isnan(theta)) else 1.0)
                t = sign / (abs(theta) + math.sqrt(theta * theta + 1))
                c = 1 / math.sqrt(t * t + 1)
                s = t * c
                for k in range(n):
                    akp = a[k][pp]
                    akq = a[k][q]
                    a[k][pp] = c * akp - s * akq
                    a[k][q] = s * akp + c * akq
                for k in range(n):
                    apk = a[pp][k]
                    aqk = a[q][k]
                    a[pp][k] = c * apk - s * aqk
                    a[q][k] = s * apk + c * aqk
                for k in range(n):
                    vkp = v[k][pp]
                    vkq = v[k][q]
                    v[k][pp] = c * vkp - s * vkq
                    v[k][q] = s * vkp + c * vkq
    return [a[i][i] for i in range(n)], v


def project_covariance(p: Sequence[Sequence[float]]) -> list[list[float]]:
    """Symmetrise P and clamp its eigenvalues to [P_FLOOR, P_CEILING] (ADR-062 B3)."""
    floor = RLS_COVARIANCE["P_FLOOR"]
    ceiling = RLS_COVARIANCE["P_CEILING"]
    n = len(p)
    values, vectors = symmetric_eigen(p)
    clamped = [max(floor, min(ceiling, val)) for val in values]
    out = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            total = 0.0
            for k in range(n):
                total += vectors[i][k] * clamped[k] * vectors[j][k]
            out[i][j] = total
    return out


def _clamp_emitter_delay(minutes: float | None) -> float:
    if minutes is None or not math.isfinite(minutes):
        return 0
    return min(EMITTER_FILTER["MAX_MINUTES"], max(0, minutes))


def _theta_from_profile(profile: BuildingProfile) -> list[float]:
    return [1 / profile.C, profile.UA / profile.C, profile.g / profile.C, profile.p_int / profile.C]


class BuildingModelLearner:
    """Building model learner using recursive least squares."""

    def __init__(self, config: BuildingModelConfig) -> None:
        """Initialise θ from the building profile and P from the initial covariance."""
        profile = (
            BUILDING_PROFILES[config.building_profile]
            if config.building_profile
            else BUILDING_PROFILES["average"]
        )
        self._theta: list[float] = _theta_from_profile(profile)
        self._base_p_int: float = profile.p_int
        self._enable_dynamic_p_int: bool = bool(config.enable_dynamic_p_int)
        self._time_zone: str = config.time_zone or "UTC"
        self._emitter_delay_minutes: float = _clamp_emitter_delay(config.emitter_delay_minutes)
        init_cov = config.initial_covariance
        self._p: list[list[float]] = [
            [init_cov if i == j else 0 for j in range(4)] for i in range(4)
        ]
        self._sample_count: int = 0
        self._last_measurement: Measurement | None = None
        self._min_samples_for_confidence = config.min_samples_for_confidence
        self._legacy_state = False

        self._consecutive_reverts = 0
        self._total_reverts = 0
        self._rate_limit_activations = 0
        self._bounded_steps = 0

        self._window: list[Measurement] = []
        self._window_interrupted = False
        self._residuals: list[tuple[float, float]] = []
        self._current_timestamp: float = 0

        ff = config.forgetting_factor
        configured = ff if ff is not None and math.isfinite(ff) else LAMBDA["DEFAULT"]
        self._lambda: float = min(LAMBDA["MAX"], max(LAMBDA["MIN"], configured))
        if self._lambda != configured:
            _LOGGER.debug(
                "BuildingModelLearner: forgetting factor %s clamped to %s", ff, self._lambda
            )
        _LOGGER.debug(
            "BuildingModelLearner: initialized with profile %s",
            config.building_profile or "average",
        )

    # ------------------------------------------------------------------ learning
    def add_measurement(self, measured: Measurement) -> None:
        """Add a measurement and update the model (ADR-062 B1/B2 60-minute dT/dt window)."""
        failure = self._validate_measurement(measured)
        if failure:
            _LOGGER.debug(
                "BuildingModelLearner: invalid measurement (%s), window restarts", failure
            )
            self.interrupt_window()
            return

        data = replace(measured, p_heating=self._filter_emitter_power(measured))

        if self._sample_count == 0 or self._last_measurement is None:
            self._last_measurement = data
            self._window = [data]
            self._window_interrupted = False
            self._sample_count += 1
            return

        dt = (data.timestamp - self._last_measurement.timestamp) / 3600000
        if dt <= 0:
            return

        window_minutes = WINDOW["WINDOW_MINUTES"]
        if self._window_interrupted or dt * 60 > WINDOW["MAX_GAP_MINUTES"]:
            self._last_measurement = data
            self._window = [data]
            self._window_interrupted = False
            return

        step_rate = (data.t_indoor - self._last_measurement.t_indoor) / dt
        if abs(step_rate) > MEASUREMENT_BOUNDS["dT_dt_max"]:
            _LOGGER.debug(
                "BuildingModelLearner: temperature change rate too high: %s °C/h", step_rate
            )
            self.interrupt_window()
            return

        if not self._window:
            self._window = [self._last_measurement]
        self._window.append(data)
        window_ms = window_minutes * 60000
        while len(self._window) > 2 and data.timestamp - self._window[1].timestamp >= window_ms:
            self._window.pop(0)

        self._last_measurement = data
        self._sample_count += 1

        span_ms = data.timestamp - self._window[0].timestamp
        if span_ms >= window_ms:
            x = [0.0, 0.0, 0.0, 0.0]
            for j in range(len(self._window) - 1):
                sample = self._window[j]
                weight = (self._window[j + 1].timestamp - sample.timestamp) / span_ms
                x[0] += sample.p_heating * weight
                x[1] += (sample.t_outdoor - sample.t_indoor) * weight
                x[2] += (_js_or_zero(sample.solar_radiation) / 1000) * weight
                x[3] += self.p_int_multiplier_at(sample.timestamp) * weight
            dt_dt = (data.t_indoor - self._window[0].t_indoor) / (span_ms / 3600000)
            if abs(dt_dt) <= MEASUREMENT_BOUNDS["dT_dt_max"]:
                self._current_timestamp = data.timestamp
                self._update_rls(x, dt_dt)

        if self._sample_count % 100 == 0:
            model = self.get_model()
            _LOGGER.debug(
                "BuildingModelLearner: %s samples - C=%.1f UA=%.2f confidence=%.0f%%",
                self._sample_count,
                model.C,
                model.UA,
                model.confidence,
            )

    def _record_residual(self, error: float) -> None:
        cutoff = self._current_timestamp - PREDICTION_ERROR["WINDOW_HOURS"] * 3600000
        self._residuals.append((self._current_timestamp, error))
        while self._residuals and self._residuals[0][0] < cutoff:
            self._residuals.pop(0)

    def get_prediction_rmse_24h(self) -> float | None:
        """RMSE (°C/h) of a-priori prediction errors over 24 h; ``None`` until 12 updates."""
        if len(self._residuals) < PREDICTION_ERROR["MIN_RESIDUALS"]:
            return None
        sum_squares = 0.0
        for _ts, err in self._residuals:
            sum_squares = sum_squares + err * err
        return math.sqrt(sum_squares / len(self._residuals))

    def _filter_emitter_power(self, data: Measurement) -> float:
        previous = self._last_measurement
        if (
            self._emitter_delay_minutes <= 0
            or previous is None
            or not math.isfinite(previous.p_heating)
        ):
            return data.p_heating
        gap_minutes = (data.timestamp - previous.timestamp) / 60000
        if not gap_minutes > 0 or gap_minutes > EMITTER_FILTER["RESET_GAP_MINUTES"]:
            return data.p_heating
        alpha = 1 - math.exp(-gap_minutes / self._emitter_delay_minutes)
        return previous.p_heating + alpha * (data.p_heating - previous.p_heating)

    def set_emitter_delay(self, minutes: float) -> None:
        """Apply a new emitter delay from the next measurement, without reset (ADR-066 D4)."""
        nxt = _clamp_emitter_delay(minutes)
        if nxt == self._emitter_delay_minutes:
            return
        _LOGGER.debug(
            "BuildingModelLearner: emitter delay %s -> %s min", self._emitter_delay_minutes, nxt
        )
        self._emitter_delay_minutes = nxt

    def apply_emitter_delay(
        self, minutes: float, profile_type: str
    ) -> Literal["jump", "legacy_suspect"] | None:
        """Apply a new delay; soft-reset on a big jump or a pinned legacy state (ADR-066 D7)."""
        nxt = _clamp_emitter_delay(minutes)
        jump = abs(nxt - self._emitter_delay_minutes) >= EMITTER_RESTART["MIN_JUMP_MINUTES"]
        suspect = self._legacy_state and self._is_pinned()
        self._legacy_state = False
        self.set_emitter_delay(nxt)
        if not jump and not suspect:
            return None
        self.soft_reset(profile_type)
        return "jump" if jump else "legacy_suspect"

    def _is_pinned(self) -> bool:
        c = _div(1, self._theta[0])
        tau = 1 / self._theta[1] if self._theta[1] > 0 else math.inf
        p_int = self._theta[3] * c
        return (
            c >= EMITTER_RESTART["SUSPECT_C"]
            or tau > EMITTER_RESTART["SUSPECT_TAU_HOURS"]
            or p_int > EMITTER_RESTART["SUSPECT_PINT_KW"]
        )

    def get_emitter_delay(self) -> float:
        """Return current emitter delay in minutes."""
        return self._emitter_delay_minutes

    def interrupt_window(self) -> None:
        """Make the next accepted measurement start a new dT/dt window (ADR-062 B2)."""
        self._window = []
        self._window_interrupted = True

    @staticmethod
    def _validate_measurement(data: Measurement) -> str | None:
        b = MEASUREMENT_BOUNDS
        if data.p_heating < b["pHeating_min"] or data.p_heating > b["pHeating_max"]:
            return f"Heating power out of bounds: {data.p_heating}kW"
        if data.t_indoor < b["tIndoor_min"] or data.t_indoor > b["tIndoor_max"]:
            return f"Indoor temperature out of bounds: {data.t_indoor}°C"
        if data.t_outdoor < b["tOutdoor_min"] or data.t_outdoor > b["tOutdoor_max"]:
            return f"Outdoor temperature out of bounds: {data.t_outdoor}°C"
        if data.solar_radiation is not None and (
            data.solar_radiation < 0 or data.solar_radiation > b["solarRadiation_max"]
        ):
            return f"Solar radiation out of bounds: {data.solar_radiation}W/m²"
        return None

    def p_int_multiplier_at(self, timestamp: float) -> float:
        """Time-of-day P_int multiplier for the RLS input (1.0 when dynamic P_int is off)."""
        if not self._enable_dynamic_p_int:
            return 1.0
        hour = math.floor(get_zoned_hour(from_epoch_ms(timestamp), self._time_zone))
        return get_dynamic_p_int(hour, self._base_p_int) / self._base_p_int

    def _update_rls(self, x: list[float], y: float) -> None:
        lam = self._lambda
        prediction = _dot(x, self._theta)
        self._record_residual(y - prediction)

        px = _mat_vec(self._p, x)
        denominator = lam + _dot(x, px)
        k_gain = [val / denominator for val in px]
        error = y - prediction

        theta_previous = list(self._theta)
        step = [k * error for k in k_gain]
        self._theta = [val + step[i] for i, val in enumerate(self._theta)]

        violations = theta_violations(self._theta)
        stuck = (
            len(violations) > 0
            and self._consecutive_reverts >= BOUNDED_STEP["AFTER_CONSECUTIVE_REVERTS"]
            and len(theta_violations(theta_previous)) == 0
        )
        if stuck:
            alpha = _largest_valid_fraction(theta_previous, step)
            self._theta = [val + alpha * step[i] for i, val in enumerate(theta_previous)]
            self._bounded_steps += 1
            _LOGGER.debug("BuildingModelLearner: bounded step (alpha=%.3f)", alpha)
        elif violations:
            _LOGGER.debug(
                "BuildingModelLearner: RLS divergence detected, reverting theta: %s", violations
            )
            self._theta = theta_previous
            self._consecutive_reverts += 1
            self._total_reverts += 1
            return

        self._consecutive_reverts = 0

        rate_limited = False
        for i in range(4):
            max_change = abs(theta_previous[i]) * MAX_THETA_CHANGE_RATIO
            actual_change = self._theta[i] - theta_previous[i]
            if abs(actual_change) > max_change > 0:
                self._theta[i] = theta_previous[i] + _js_sign(actual_change) * max_change
                rate_limited = True
        if rate_limited:
            self._rate_limit_activations += 1

        k_eff: list[float] = []
        for i, k in enumerate(k_gain):
            if step[i] == 0:
                k_eff.append(k)
                continue
            taken = (self._theta[i] - theta_previous[i]) / step[i]
            k_eff.append(k * max(0.0, min(1.0, taken)))
        a = [
            [(1 if i == j else 0) - val for j, val in enumerate(row)]
            for i, row in enumerate(_outer(k_eff, x))
        ]
        ap = _mat_mul(a, self._p)
        ap_at = [[_dot(row, a_row) for a_row in a] for row in ap]
        kkt = _outer(k_eff, k_eff)
        updated = [
            [(val + lam * kkt[i][j]) / lam for j, val in enumerate(row)]
            for i, row in enumerate(ap_at)
        ]
        self._p = project_covariance(updated)

    # ------------------------------------------------------------------ queries
    def get_model(self) -> BuildingModel:
        """Return current physical parameter estimate."""
        c = _div(1, self._theta[0])
        ua = self._theta[1] * c
        g = self._theta[2] * c
        p_int = self._theta[3] * c
        tau = _div(c, ua)
        return BuildingModel(
            C=c, UA=ua, g=g, p_int=p_int, tau=tau, confidence=self._calculate_confidence()
        )

    def predict_temperature(
        self,
        current_indoor: float,
        future_outdoor: float,
        future_solar: float,
        heating_power: float,
        hours_ahead: float,
    ) -> float:
        """Indoor temperature after ``hours_ahead`` hours (exponential approach to equilibrium)."""
        model = self.get_model()
        heat_balance = heating_power + (model.g * (future_solar / 1000)) + model.p_int
        equilibrium = future_outdoor + _div(heat_balance, model.UA)
        temp_change = (equilibrium - current_indoor) * (1 - math.exp(_div(-hours_ahead, model.tau)))
        return current_indoor + temp_change

    def _calculate_confidence(self) -> float:
        base_coverage = min(self._sample_count / self._min_samples_for_confidence, 1.0)
        extra_bonus = (
            0.05 * math.log(self._sample_count / self._min_samples_for_confidence)
            if self._sample_count > self._min_samples_for_confidence
            else 0
        )
        sample_coverage = min(base_coverage + extra_bonus, 1.15)
        trace = 0.0
        for i, row in enumerate(self._p):
            trace = trace + row[i]
        covariance_confidence = max(0, min(1, 1 - trace / (2 * RLS_COVARIANCE["TRACE_MAX"])))
        raw = sample_coverage * covariance_confidence * 100
        return min(max(raw, 0), 100)

    # ------------------------------------------------------------------ settings
    def soft_reset(self, profile_type: str) -> None:
        """Reset θ to a profile, P to 50·I, halve the sample count; keep the last measurement."""
        profile = BUILDING_PROFILES[profile_type]
        old_count = self._sample_count
        self._theta = _theta_from_profile(profile)
        self._p = [[50 if i == j else 0 for j in range(4)] for i in range(4)]
        self._sample_count = self._sample_count // 2
        self._base_p_int = profile.p_int
        self._consecutive_reverts = 0
        self._residuals = []
        _LOGGER.debug(
            "BuildingModelLearner: soft reset to profile %s (samples %s -> %s)",
            profile_type,
            old_count,
            self._sample_count,
        )

    def set_forgetting_factor(self, value: float | None) -> None:
        """Apply a changed forgetting factor (same clamp as the constructor)."""
        configured = value if value is not None and math.isfinite(value) else LAMBDA["DEFAULT"]
        self._lambda = min(LAMBDA["MAX"], max(LAMBDA["MIN"], configured))

    def set_dynamic_p_int(self, enabled: bool, profile_type: str, soft_reset: bool = True) -> bool:
        """Switch dynamic P_int; a change soft-resets to the profile unless ``soft_reset`` is false."""
        if self._enable_dynamic_p_int == enabled:
            return False
        self._enable_dynamic_p_int = enabled
        if soft_reset:
            self.soft_reset(profile_type)
        return True

    @property
    def sample_count(self) -> int:
        """Number of accepted measurements."""
        return self._sample_count

    @property
    def enable_dynamic_p_int(self) -> bool:
        """Whether dynamic P_int is active."""
        return self._enable_dynamic_p_int

    # ------------------------------------------------------------------ persistence
    def get_state(self) -> dict[str, Any]:
        """Return persistable state in the TS ``getState()`` layout."""
        return {
            "theta": list(self._theta),
            "P": [list(row) for row in self._p],
            "sampleCount": self._sample_count,
            "lastMeasurement": self._last_measurement.to_dict() if self._last_measurement else None,
            "basePInt": self._base_p_int,
            "enableDynamicPInt": self._enable_dynamic_p_int,
            "consecutiveReverts": self._consecutive_reverts,
            "totalReverts": self._total_reverts,
            "rateLimitActivations": self._rate_limit_activations,
            "boundedSteps": self._bounded_steps,
            "emitterDelayMinutes": self._emitter_delay_minutes,
        }

    to_dict = get_state

    def get_excitation_diagnostics(self) -> dict[str, int]:
        """Revert / rate-limit / bounded-step counters (ADR-057 W3)."""
        return {
            "consecutiveReverts": self._consecutive_reverts,
            "totalReverts": self._total_reverts,
            "rateLimitActivations": self._rate_limit_activations,
            "boundedSteps": self._bounded_steps,
        }

    def restore_state(self, state: Mapping[str, Any]) -> RestoreResult:
        """Restore a persisted state; invalid states are rejected (learning restarts at 0)."""
        valid = True
        errors: list[str] = []

        theta = state.get("theta")
        if isinstance(theta, list) and len(theta) == 4:
            violations = theta_violations(theta)
            if violations:
                errors.extend(violations)
                valid = False
        else:
            errors.append("theta array missing or wrong size")
            valid = False

        p = state.get("P")
        initial = RLS_COVARIANCE["INITIAL"]
        if isinstance(p, list) and len(p) == 4 and isinstance(p[0], list) and len(p[0]) == 4:
            p_trace = 0.0
            for i, row in enumerate(p):
                p_trace = p_trace + row[i]
            if p_trace > 4 * initial or p_trace <= 0:
                errors.append(
                    f"P matrix trace={js_to_fixed(p_trace, 1)} (valid: 0 < trace ≤ {4 * initial})"
                )
                valid = False
        else:
            errors.append("P matrix missing or wrong dimensions")
            valid = False

        if not valid:
            _LOGGER.warning("BuildingModelLearner: corrupt state rejected: %s", errors)
            self._sample_count = 0
            self._last_measurement = None
            self._window = []
            self._window_interrupted = False
            self._residuals = []
            return RestoreResult(restored=False, reasons=errors, covariance_projected=False)

        assert isinstance(theta, list) and isinstance(p, list)
        self._theta = [float(v) for v in theta]
        values, _vectors = symmetric_eigen(p)
        min_eigen = min(values)
        projected = min_eigen < RLS_COVARIANCE["P_FLOOR"] * (1 - 1e-6)
        if projected:
            self._p = project_covariance(p)
        else:
            self._p = [[float(v) for v in row] for row in p]
        self._sample_count = int(state.get("sampleCount") or 0)
        last = state.get("lastMeasurement")
        self._last_measurement = Measurement.from_dict(last) if isinstance(last, Mapping) else None
        self._window = []
        self._window_interrupted = False
        self._residuals = []
        base = state.get("basePInt")
        self._base_p_int = base if base is not None else 0.3
        self._consecutive_reverts = state.get("consecutiveReverts") or 0
        self._total_reverts = state.get("totalReverts") or 0
        self._rate_limit_activations = state.get("rateLimitActivations") or 0
        self._bounded_steps = state.get("boundedSteps") or 0
        delay = state.get("emitterDelayMinutes")
        self._legacy_state = delay is None
        self._emitter_delay_minutes = _clamp_emitter_delay(delay if delay is not None else 0)
        return RestoreResult(restored=True, reasons=[], covariance_projected=projected)
