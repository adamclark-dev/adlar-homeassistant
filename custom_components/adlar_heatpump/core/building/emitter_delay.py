"""Port of lib/shared/adaptive/emitter-delay.ts and emitter-delay-tracker.ts (ADR-066).

Heat measured at the heat pump reaches the room later (buffer tank, radiators, floor screed).
:class:`EmitterDelayEstimator` learns that delay from hourly rows of accepted building-model
samples. :class:`EmitterDelayTracker` is the device-side wrapper; the Homey version read the
settings and the mode capability from the device and persisted itself in the device store. Here
the settings and the heat-pump mode are passed in explicitly and the caller persists
:meth:`EmitterDelayTracker.get_state` when :attr:`EmitterDelayAddResult.row_added` is true.
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
from dataclasses import dataclass
import logging
import math
from typing import Any, Literal, TypeGuard

from ..util.jscompat import js_round, js_round_to

_LOGGER = logging.getLogger(__name__)

EmitterType = Literal["radiator", "floor", "unknown"]

EMITTER_DELAY: dict[str, Any] = {
    "BASE_MINUTES": {"radiator": 30, "floor": 180, "unknown": 60},
    "MINUTES_PER_LITRE": 1,
    "MAX_MINUTES": 360,
    "MAX_BUFFER_LITRES": 2000,
}

FLOOR_MODES = (
    "floor_heating",
    "floor_heatign_and_hot_water",
    "floor_heating_and_hot_water",
    "3",
    "7",
)
RADIATOR_MODES = ("heating", "heating_and_hot_water", "1", "5")

EMITTER_DELAY_SETTING_KEYS = (
    "building_model_emitter_type",
    "building_model_buffer_volume",
    "adaptive_control_mode",
)

MS_PER_HOUR = 3600 * 1000


def _is_finite_number(value: object) -> TypeGuard[float]:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def resolve_emitter_type(
    setting: object, control_mode: object, heat_pump_mode: object
) -> EmitterType:
    """Emitter type from the setting; ``auto`` uses the control mode, then the heat-pump mode."""
    if setting == "radiator":
        return "radiator"
    if setting == "floor":
        return "floor"
    if control_mode == "positional_radiator":
        return "radiator"
    if control_mode == "positional_floor":
        return "floor"
    if isinstance(heat_pump_mode, str):
        if heat_pump_mode in FLOOR_MODES:
            return "floor"
        if heat_pump_mode in RADIATOR_MODES:
            return "radiator"
    return "unknown"


def emitter_delay_start_minutes(emitter_type: str, buffer_litres: object) -> float:
    """Start value (minutes): base per emitter type plus one minute per buffer litre, max 360."""
    litres = (
        min(EMITTER_DELAY["MAX_BUFFER_LITRES"], max(0, buffer_litres))
        if _is_finite_number(buffer_litres)
        else 0
    )
    minutes = (
        EMITTER_DELAY["BASE_MINUTES"][emitter_type] + litres * EMITTER_DELAY["MINUTES_PER_LITRE"]
    )
    return float(min(EMITTER_DELAY["MAX_MINUTES"], js_round(minutes)))


@dataclass(slots=True)
class EmitterDelaySample:
    """One accepted sample (measured, unfiltered power)."""

    timestamp: float
    t_indoor: float
    t_outdoor: float
    p_heating: float
    solar_radiation: float | None = None
    p_int_multiplier: float | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EmitterDelaySample:
        """Build from a TS-shaped dict."""
        return cls(
            timestamp=data.get("timestamp", math.nan),
            t_indoor=data.get("tIndoor", math.nan),
            t_outdoor=data.get("tOutdoor", math.nan),
            p_heating=data.get("pHeating", math.nan),
            solar_radiation=data.get("solarRadiation"),
            p_int_multiplier=data.get("pIntMultiplier"),
        )


@dataclass(slots=True)
class EmitterDelayAddResult:
    """Outcome of :meth:`EmitterDelayEstimator.add_sample`."""

    row_added: bool = False
    delay_changed: bool = False

    def to_dict(self) -> dict[str, bool]:
        """TS-shaped dict."""
        return {"rowAdded": self.row_added, "delayChanged": self.delay_changed}


def _clamp_minutes(minutes: float) -> float:
    return min(EMITTER_DELAY["MAX_MINUTES"], max(0, minutes)) if _is_finite_number(minutes) else 0


def _round4(value: float) -> float:
    return js_round_to(value, 4)


class EmitterDelayEstimator:
    """Learns the emitter delay by least squares over hourly rows (one filter per candidate).

    Rows, the hour accumulator and the last evaluation are kept as TS-shaped dicts so the
    persisted state is identical to the TypeScript ``getState()``.
    """

    CANDIDATES = (0, 15, 30, 45, 60, 90, 120, 150, 180, 240, 300, 360)
    MAX_ROWS = 168
    MIN_ROWS = 72
    MIN_SAMPLES_PER_HOUR = 10
    MAX_GAP_MINUTES = 7.5
    FILTER_RESET_GAP_MINUTES = 60
    EVALUATE_EVERY_HOURS = 6
    MIN_MEAN_POWER_KW = 0.3
    TOLERANCE = 0.002

    def __init__(self, start_minutes: float) -> None:
        """Create an estimator with the start value from the settings."""
        self._start_minutes = _clamp_minutes(start_minutes)
        self._learned_minutes: float | None = None
        self._filters: list[float] | None = None
        self._last: dict[str, float] | None = None
        self._current: dict[str, Any] | None = None
        self._rows: list[dict[str, Any]] = []
        self._hours_since_evaluation = 0
        self._evaluation_pending = False
        self._last_evaluation: dict[str, Any] | None = None

    def get_delay_minutes(self) -> float:
        """Active delay: learned, otherwise the start value."""
        return self._learned_minutes if self._learned_minutes is not None else self._start_minutes

    def get_source(self) -> Literal["learned", "start"]:
        """Whether the active delay is learned or the start value."""
        return "start" if self._learned_minutes is None else "learned"

    def set_start_minutes(self, minutes: float) -> bool:
        """Set a new start value, dropping the learned choice; True when the active delay changed."""
        before = self.get_delay_minutes()
        self._start_minutes = _clamp_minutes(minutes)
        self._learned_minutes = None
        self._evaluation_pending = True
        return self.get_delay_minutes() != before

    def interrupt(self) -> None:
        """Break the current hour (a sample did not reach the learner)."""
        if self._current is not None:
            self._current["broken"] = True

    def add_sample(self, sample: EmitterDelaySample) -> EmitterDelayAddResult:
        """Feed one sample; returns whether a row was added and whether the delay changed."""
        result = EmitterDelayAddResult()
        timestamp, t_indoor, t_outdoor = sample.timestamp, sample.t_indoor, sample.t_outdoor
        p_heating = sample.p_heating
        if not (
            _is_finite_number(timestamp)
            and _is_finite_number(t_indoor)
            and _is_finite_number(t_outdoor)
            and _is_finite_number(p_heating)
        ):
            return result
        p = max(0, p_heating)
        solar_kw = (
            max(0, sample.solar_radiation) / 1000
            if _is_finite_number(sample.solar_radiation)
            else 0
        )
        multiplier = sample.p_int_multiplier if _is_finite_number(sample.p_int_multiplier) else 1
        assert multiplier is not None

        gap_minutes = (timestamp - self._last["timestamp"]) / 60000 if self._last else math.inf
        if gap_minutes <= 0:
            return result

        if self._filters is None or gap_minutes > self.FILTER_RESET_GAP_MINUTES:
            self._filters = [p for _ in self.CANDIDATES]
        else:
            new_filters: list[float] = []
            for i, f in enumerate(self._filters):
                tau = self.CANDIDATES[i]
                new_filters.append(
                    p if tau <= 0 else f + (1 - math.exp(-gap_minutes / tau)) * (p - f)
                )
            self._filters = new_filters

        hour = math.floor(timestamp / MS_PER_HOUR)
        contiguous = gap_minutes <= self.MAX_GAP_MINUTES
        if self._current is not None and self._current["hour"] != hour:
            done = self._current
            self._current = None
            if (
                contiguous
                and hour == done["hour"] + 1
                and not done["broken"]
                and done["count"] >= self.MIN_SAMPLES_PER_HOUR
            ):
                count = done["count"]
                sum_mult = done.get("sumMult")
                self._rows.append(
                    {
                        "hour": done["hour"],
                        "p": [s / count for s in done["sums"]],
                        "d": done["sumDiff"] / count,
                        "s": done["sumSolar"] / count,
                        "m": (sum_mult if sum_mult is not None else count) / count,
                        "dT": t_indoor - done["tInStart"],
                    }
                )
                result.row_added = True
            self._hours_since_evaluation += 1
        elif self._current is not None and not contiguous:
            self._current["broken"] = True

        if self._current is None:
            self._current = {
                "hour": hour,
                "count": 0,
                "tInStart": t_indoor,
                "sums": [0 for _ in self.CANDIDATES],
                "sumDiff": 0,
                "sumSolar": 0,
                "sumMult": 0,
                "broken": False,
            }
        acc = self._current
        acc["count"] += 1
        for i, f in enumerate(self._filters):
            acc["sums"][i] += f
        acc["sumDiff"] += t_outdoor - t_indoor
        acc["sumSolar"] += solar_kw
        acc["sumMult"] = (acc.get("sumMult") or 0) + multiplier
        self._last = {"timestamp": timestamp, "tIndoor": t_indoor}

        oldest = hour - self.MAX_ROWS
        self._rows = [row for row in self._rows if row["hour"] >= oldest][-self.MAX_ROWS :]

        if result.row_added and (
            self._evaluation_pending or self._hours_since_evaluation >= self.EVALUATE_EVERY_HOURS
        ):
            before = self.get_delay_minutes()
            self._evaluate(timestamp)
            result.delay_changed = self.get_delay_minutes() != before
        return result

    def _evaluate(self, now: float) -> None:
        rows = self._rows
        mean_power = 0.0
        if rows:
            total = 0.0
            for row in rows:
                total = total + row["p"][0]
            mean_power = total / len(rows)
        evaluation: dict[str, Any] = {
            "at": now,
            "rows": len(rows),
            "meanPowerKw": mean_power,
            "bestMinutes": None,
            "sseBest": None,
            "sseZero": None,
            "shortestGoodMinutes": None,
            "adopted": False,
            "reason": "kept",
        }
        self._last_evaluation = evaluation
        if len(rows) < self.MIN_ROWS:
            evaluation["reason"] = "too_few_hours"
            return
        self._hours_since_evaluation = 0
        self._evaluation_pending = False
        if mean_power < self.MIN_MEAN_POWER_KW:
            evaluation["reason"] = "low_power"
            return

        sse = [self._fit_residual(rows, i) for i in range(len(self.CANDIDATES))]
        best = -1
        for i, value in enumerate(sse):
            if math.isfinite(value) and (best < 0 or value < sse[best]):
                best = i
        evaluation["sseZero"] = sse[0] if math.isfinite(sse[0]) else None
        if best < 0:
            evaluation["reason"] = "no_fit"
            return
        evaluation["bestMinutes"] = self.CANDIDATES[best]
        evaluation["sseBest"] = sse[best]

        limit = sse[best] * (1 + self.TOLERANCE)
        good = [c for i, c in enumerate(self.CANDIDATES) if sse[i] <= limit]
        target = good[0]
        evaluation["shortestGoodMinutes"] = target
        if self._learned_minutes is None or self._learned_minutes not in good:
            if self._learned_minutes != target:
                _LOGGER.debug(
                    "EmitterDelayEstimator: delay %s -> %s min (%s hours)",
                    self.get_delay_minutes(),
                    target,
                    len(rows),
                )
            self._learned_minutes = target
            evaluation["adopted"] = True
            evaluation["reason"] = "adopted"

    @staticmethod
    def _fit_residual(rows: list[dict[str, Any]], candidate: int) -> float:
        def varies(values: list[float]) -> bool:
            total = 0.0
            for v in values:
                total = total + v
            mean = total / len(values)
            return any(abs(v - mean) > 1e-4 for v in values)

        use_solar = varies([row["s"] for row in rows])
        use_rhythm = varies([row["m"] if row.get("m") is not None else 1 for row in rows])
        x_rows: list[list[float]] = []
        for row in rows:
            m = row.get("m")
            x = [row["p"][candidate], row["d"]]
            if use_solar:
                x.append(row["s"])
            if use_rhythm:
                x.append(m if m is not None else 1)
            x.append(1)
            x_rows.append(x)
        y = [row["dT"] for row in rows]
        theta = EmitterDelayEstimator._least_squares(x_rows, y)
        if theta is None or not theta[0] > 0:
            return math.inf
        total = 0.0
        for r, x in enumerate(x_rows):
            acc = 0.0
            for j, v in enumerate(x):
                acc = acc + v * theta[j]
            e = y[r] - acc
            total = total + e * e
        return total

    @staticmethod
    def _least_squares(x_rows: list[list[float]], y: list[float]) -> list[float] | None:
        n = len(x_rows[0])
        m = [[0.0] * (n + 1) for _ in range(n)]
        for r, x in enumerate(x_rows):
            for i in range(n):
                for j in range(n):
                    m[i][j] += x[i] * x[j]
                m[i][n] += x[i] * y[r]
        scale = max(*(abs(row[i]) for i, row in enumerate(m)), 1e-12)
        for i in range(n):
            pivot = i
            for k in range(i + 1, n):
                if abs(m[k][i]) > abs(m[pivot][i]):
                    pivot = k
            if abs(m[pivot][i]) < 1e-10 * scale:
                return None
            m[i], m[pivot] = m[pivot], m[i]
            for k in range(n):
                if k == i:
                    continue
                factor = m[k][i] / m[i][i]
                for j in range(i, n + 1):
                    m[k][j] -= factor * m[i][j]
        return [row[n] / row[i] for i, row in enumerate(m)]

    def get_diagnostics(self) -> dict[str, Any]:
        """Active delay, source, start value, usable hours and the last evaluation."""
        return {
            "delayMinutes": self.get_delay_minutes(),
            "source": self.get_source(),
            "startMinutes": self._start_minutes,
            "usableHours": len(self._rows),
            "lastEvaluation": copy.deepcopy(self._last_evaluation),
        }

    def get_state(self) -> dict[str, Any]:
        """Return persistable state (TS ``getState()`` layout, values rounded to 4 decimals)."""
        return {
            "version": 1,
            "learnedMinutes": self._learned_minutes,
            "filters": [_round4(f) for f in self._filters] if self._filters is not None else None,
            "last": copy.deepcopy(self._last),
            "current": copy.deepcopy(self._current),
            "rows": [
                {
                    "hour": row["hour"],
                    "p": [_round4(v) for v in row["p"]],
                    "d": _round4(row["d"]),
                    "s": _round4(row["s"]),
                    "m": _round4(row["m"] if row.get("m") is not None else 1),
                    "dT": _round4(row["dT"]),
                }
                for row in self._rows
            ],
            "hoursSinceEvaluation": self._hours_since_evaluation,
            "evaluationPending": self._evaluation_pending,
            "lastEvaluation": copy.deepcopy(self._last_evaluation),
        }

    to_dict = get_state

    def restore_state(self, state: object) -> bool:
        """Restore a persisted state; an unusable one is ignored. True when restored."""
        n = len(self.CANDIDATES)
        if (
            not isinstance(state, Mapping)
            or state.get("version") != 1
            or not isinstance(state.get("rows"), list)
        ):
            return False
        rows = state["rows"]
        for row in rows:
            if (
                not isinstance(row, Mapping)
                or not isinstance(row.get("p"), list)
                or len(row["p"]) != n
            ):
                return False
            if not all(
                _is_finite_number(v)
                for v in (row.get("hour"), row.get("d"), row.get("s"), row.get("dT"), *row["p"])
            ):
                return False
        filters = state.get("filters")
        if filters is not None and (
            len(filters) != n or not all(_is_finite_number(v) for v in filters)
        ):
            return False
        current = state.get("current")
        if current is not None and (
            not isinstance(current.get("sums"), list) or len(current["sums"]) != n
        ):
            return False
        learned = state.get("learnedMinutes")
        self._learned_minutes = (
            learned if learned is not None and learned in self.CANDIDATES else None
        )
        self._filters = list(filters) if filters is not None else None
        last = state.get("last")
        self._last = dict(last) if last is not None else None
        self._current = copy.deepcopy(dict(current)) if current is not None else None
        self._rows = [copy.deepcopy(dict(row)) for row in rows][-self.MAX_ROWS :]
        self._hours_since_evaluation = state.get("hoursSinceEvaluation") or 0
        self._evaluation_pending = bool(state.get("evaluationPending") or False)
        last_eval = state.get("lastEvaluation")
        self._last_evaluation = copy.deepcopy(dict(last_eval)) if last_eval is not None else None
        return True

    @property
    def start_minutes(self) -> float:
        """Current start value (minutes)."""
        return self._start_minutes


class EmitterDelayTracker:
    """Device-side wrapper: start value from settings + heat-pump mode, persistence by the caller.

    ``settings`` is a mapping holding (some of) :data:`EMITTER_DELAY_SETTING_KEYS`;
    ``heat_pump_mode`` is the current mode enum value, or ``None`` when the model's modes do not
    tell floor heating from radiators.
    """

    STORE_KEY = "building_model_emitter_delay"

    def __init__(self, settings: Mapping[str, Any], heat_pump_mode: object = None) -> None:
        """Create the estimator with the start value resolved from the settings."""
        self._emitter_type: EmitterType | None = None
        emitter_type, minutes = self._resolve_start(settings, heat_pump_mode)
        self._emitter_type = emitter_type
        self.estimator = EmitterDelayEstimator(minutes)

    def _resolve_start(
        self, settings: Mapping[str, Any], heat_pump_mode: object
    ) -> tuple[EmitterType, float]:
        emitter_type = resolve_emitter_type(
            settings.get("building_model_emitter_type"),
            settings.get("adaptive_control_mode"),
            heat_pump_mode,
        )
        if (
            emitter_type == "unknown"
            and self._emitter_type is not None
            and self._emitter_type != "unknown"
        ):
            emitter_type = self._emitter_type
        return emitter_type, emitter_delay_start_minutes(
            emitter_type, settings.get("building_model_buffer_volume")
        )

    def restore(self, state: object) -> bool:
        """Restore a persisted estimator state (fresh start when unusable)."""
        try:
            return self.estimator.restore_state(state)
        except TypeError, KeyError, ValueError, AttributeError:
            _LOGGER.debug("EmitterDelayTracker: restore failed, fresh start", exc_info=True)
            return False

    def get_state(self) -> dict[str, Any]:
        """State to persist under :attr:`STORE_KEY`."""
        return self.estimator.get_state()

    def refresh_start(self, settings: Mapping[str, Any], heat_pump_mode: object = None) -> bool:
        """Recompute the start value; True when the active delay changed."""
        emitter_type, minutes = self._resolve_start(settings, heat_pump_mode)
        if emitter_type == self._emitter_type and minutes == self.estimator.start_minutes:
            return False
        self._emitter_type = emitter_type
        return self.estimator.set_start_minutes(minutes)

    def add_sample(
        self, sample: EmitterDelaySample, settings: Mapping[str, Any], heat_pump_mode: object = None
    ) -> EmitterDelayAddResult:
        """Feed one accepted sample; persist :meth:`get_state` when ``row_added`` is true."""
        result = self.estimator.add_sample(sample)
        if result.row_added and self.refresh_start(settings, heat_pump_mode):
            result.delay_changed = True
        return result

    def interrupt(self) -> None:
        """Break the current hour."""
        self.estimator.interrupt()

    def get_delay_minutes(self) -> float:
        """Active delay (minutes)."""
        return self.estimator.get_delay_minutes()

    def get_diagnostics(self) -> dict[str, Any]:
        """Estimator diagnostics plus the emitter type."""
        return {**self.estimator.get_diagnostics(), "emitterType": self._emitter_type or "unknown"}
