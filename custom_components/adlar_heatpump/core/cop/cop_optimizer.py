"""Port of lib/tuya/adaptive/cop-optimizer.ts (learns the best supply temperature per outdoor bucket).

Deviation (FIX #4): a learned optimal supply temperature of 0 degC is a value, not "missing"
(the TS code used ``|| null``). Buckets that are no longer backed by history are kept, as in TS.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import json
import logging
import math
from typing import Any, TypedDict

from ..util.jscompat import iso_from_ms, js_min, js_number_str, js_round, js_to_fixed

_LOGGER = logging.getLogger(__name__)


class COPDataPoint(TypedDict):
    """One COP measurement with its conditions."""

    timestamp: float
    outdoorTemp: float
    supplyTemp: float
    cop: float
    compressorFreq: float


class COPAction(TypedDict):
    """COP-based action recommendation."""

    action: str
    magnitude: float
    priority: str
    reason: str
    currentCOP: float
    targetCOP: float


class COPOptimizerConfig(TypedDict):
    """Optimizer configuration (TS ``COPOptimizerConfig`` without the callbacks)."""

    minAcceptableCOP: float
    targetCOP: float
    strategy: str
    minSupplyTemp: float
    maxSupplyTemp: float
    historySize: int


def _bucket(temp: float) -> float:
    """2 degC bucket with JS ``Math.round`` (half towards +infinity)."""
    return js_round(temp / 2) * 2


def _js_sign(value: float) -> float:
    if math.isnan(value):
        return math.nan
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


class COPOptimizer:
    """Learns optimal supply temperatures for outdoor-temperature buckets."""

    def __init__(
        self,
        config: Mapping[str, Any],
        on_diagnostics_update: Callable[[str], None] | None = None,
    ) -> None:
        """Create the optimizer."""
        self._config: dict[str, Any] = dict(config)
        self._history: list[COPDataPoint] = []
        self._optimal_settings: dict[float, float] = {}
        self._on_diagnostics_update = on_diagnostics_update

    # ------------------------------------------------------------------ learning
    def add_measurement(self, data_point: COPDataPoint, *, now_ms: float | None = None) -> None:
        """Add a COP measurement; every 10 samples the diagnostics callback is called."""
        self._history.append(data_point)
        if len(self._history) > self._config["historySize"]:
            self._history.pop(0)
        self._update_optimal_settings()
        if len(self._history) % 10 == 0 and self._on_diagnostics_update is not None:
            stamp = now_ms if now_ms is not None else data_point["timestamp"]
            try:
                self._on_diagnostics_update(self._diagnostics_json(stamp))
            except Exception:
                _LOGGER.debug("COPOptimizer: failed to update diagnostics", exc_info=True)

    def _diagnostics_json(self, now_ms: float) -> str:
        diag = self.get_diagnostics()
        return json.dumps(
            {
                "samples": diag["samplesCollected"],
                "capacity": diag["historyCapacity"],
                "fillPercent": diag["fillPercentage"],
                "bucketsLearned": diag["bucketsLearned"],
                "buckets": [
                    {
                        "temp": b["outdoorTemp"],
                        "optimal": b["optimalSupplyTemp"],
                        "count": b["sampleCount"],
                        "conf": b["confidence"],
                    }
                    for b in diag["bucketDetails"]
                ],
                "config": diag["configuration"],
                "timestamp": iso_from_ms(now_ms),
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )

    def _update_optimal_settings(self) -> None:
        grouped: dict[float, list[COPDataPoint]] = {}
        for point in self._history:
            grouped.setdefault(_bucket(point["outdoorTemp"]), []).append(point)

        for outdoor_temp, points in grouped.items():
            if len(points) < 5:
                continue
            by_supply: dict[float, list[float]] = {}
            for p in points:
                by_supply.setdefault(_bucket(p["supplyTemp"]), []).append(p["cop"])
            best_supply: float = 40
            best_cop: float = 0
            for supply, cops in by_supply.items():
                avg = _sum(cops) / len(cops)
                if avg > best_cop:
                    best_cop = avg
                    best_supply = supply
            self._optimal_settings[outdoor_temp] = best_supply

    # ------------------------------------------------------------------ advice
    def calculate_action(
        self, current_cop: float, daily_cop: float, outdoor_temp: float, current_supply_temp: float
    ) -> COPAction:
        """Return the recommended supply-temperature action for the current COP."""
        cfg = self._config
        if current_cop < cfg["minAcceptableCOP"]:
            optimal = self._get_optimal_supply_temp(outdoor_temp)
            # FIX #4: `is not None` instead of TS truthiness (0 degC is a learned value)
            if optimal is not None and abs(current_supply_temp - optimal) > 2:
                adjustment = self._calculate_adjustment(
                    current_supply_temp, optimal, cfg["strategy"]
                )
                return {
                    "action": "increase" if adjustment > 0 else "decrease",
                    "magnitude": abs(adjustment),
                    "priority": "high",
                    "reason": (
                        f"COP {js_to_fixed(current_cop, 1)} below minimum {js_number_str(cfg['minAcceptableCOP'])}. "
                        f"Historical optimal at {js_number_str(outdoor_temp)}°C is {js_number_str(optimal)}°C supply"
                    ),
                    "currentCOP": current_cop,
                    "targetCOP": cfg["targetCOP"],
                }
            adjustment = -3 if cfg["strategy"] == "aggressive" else -2
            return {
                "action": "decrease",
                "magnitude": abs(adjustment),
                "priority": "high",
                "reason": (
                    f"COP {js_to_fixed(current_cop, 1)} below minimum. Reducing supply temp to improve efficiency"
                ),
                "currentCOP": current_cop,
                "targetCOP": cfg["targetCOP"],
            }

        if current_cop < cfg["targetCOP"] and daily_cop < cfg["targetCOP"]:
            span = cfg["targetCOP"] - cfg["minAcceptableCOP"]
            position = (
                (current_cop - cfg["minAcceptableCOP"]) / span
                if span != 0
                else _div0(current_cop - cfg["minAcceptableCOP"])
            )
            if position < 0.33:
                sub_priority = "medium-high"
            elif position < 0.67:
                sub_priority = "medium"
            else:
                sub_priority = "medium-low"
            optimal = self._get_optimal_supply_temp(outdoor_temp)
            threshold = {"medium-high": 2, "medium": 2.5, "medium-low": 3}[sub_priority]
            if optimal is not None and abs(current_supply_temp - optimal) > threshold:
                adjustment = self._calculate_adjustment(
                    current_supply_temp, optimal, cfg["strategy"]
                )
                return {
                    "action": "increase" if adjustment > 0 else "decrease",
                    "magnitude": abs(adjustment),
                    "priority": sub_priority,
                    "reason": (
                        f"COP {js_to_fixed(current_cop, 1)} below target {js_number_str(cfg['targetCOP'])} "
                        f"(priority: {sub_priority}). Optimizing toward historical best"
                    ),
                    "currentCOP": current_cop,
                    "targetCOP": cfg["targetCOP"],
                }

        return {
            "action": "maintain",
            "magnitude": 0,
            "priority": "low",
            "reason": f"COP {js_to_fixed(current_cop, 1)} is acceptable (target: {js_number_str(cfg['targetCOP'])})",
            "currentCOP": current_cop,
            "targetCOP": cfg["targetCOP"],
        }

    def _get_optimal_supply_temp(self, outdoor_temp: float) -> float | None:
        return self._optimal_settings.get(_bucket(outdoor_temp))

    @staticmethod
    def _calculate_adjustment(current: float, optimal: float, strategy: str) -> float:
        diff = optimal - current
        limit = {"conservative": 1, "balanced": 2, "aggressive": 3}.get(strategy, 2)
        return _js_sign(diff) * js_min(abs(diff), limit)

    # ------------------------------------------------------------------ queries
    def get_history(self) -> list[COPDataPoint]:
        """Return a copy of the COP history."""
        return self._history

    def get_optimal_settings(self) -> dict[float, float]:
        """Return the learned optimal supply temperature per outdoor temperature."""
        return self._optimal_settings

    def get_estimated_cop_at_temp(self, outdoor_temp: float) -> float | None:
        """Estimated COP from learned buckets: exact, interpolated or extrapolated."""
        bucket_cop = self._average_cop_per_bucket()
        if not bucket_cop:
            return None
        query = _bucket(outdoor_temp)
        if query in bucket_cop:
            return bucket_cop[query]
        ordered = sorted(bucket_cop.items(), key=lambda item: item[0])
        if len(ordered) < 2:
            return ordered[0][1]

        lower: tuple[float, float] | None = None
        upper: tuple[float, float] | None = None
        for entry in ordered:
            if entry[0] <= query:
                lower = entry
            if entry[0] >= query and upper is None:
                upper = entry
        if lower is not None and upper is not None and lower[0] != upper[0]:
            fraction = (outdoor_temp - lower[0]) / (upper[0] - lower[0])
            return lower[1] + fraction * (upper[1] - lower[1])

        if outdoor_temp < ordered[0][0]:
            (t1, cop1), (t2, cop2) = ordered[0], ordered[1]
            slope = (cop2 - cop1) / (t2 - t1)
            return cop1 + slope * (outdoor_temp - t1)
        (ta, cop_a), (tb, cop_b) = ordered[-2], ordered[-1]
        slope = (cop_b - cop_a) / (tb - ta)
        return cop_b + slope * (outdoor_temp - tb)

    def _average_cop_per_bucket(self) -> dict[float, float]:
        grouped: dict[float, list[float]] = {}
        for point in self._history:
            grouped.setdefault(_bucket(point["outdoorTemp"]), []).append(point["cop"])
        return {
            bucket: _sum(cops) / len(cops) for bucket, cops in grouped.items() if len(cops) >= 5
        }

    # ------------------------------------------------------------------ persistence
    def get_state(self) -> dict[str, Any]:
        """State for persistence: history and optimal settings as [bucket, supply] pairs."""
        return {
            "history": self._history,
            "optimalSettings": [[k, v] for k, v in self._optimal_settings.items()],
        }

    def restore_state(self, state: Mapping[str, Any]) -> None:
        """Restore persisted state."""
        self._history = list(state.get("history") or [])
        self._optimal_settings = dict(state.get("optimalSettings") or [])

    # ------------------------------------------------------------------ diagnostics
    def get_diagnostics(self) -> dict[str, Any]:
        """Return diagnostics of the optimizer."""
        bucket_samples: dict[float, int] = {}
        for point in self._history:
            b = _bucket(point["outdoorTemp"])
            bucket_samples[b] = bucket_samples.get(b, 0) + 1

        details: list[dict[str, Any]] = []
        for outdoor_temp, optimal in self._optimal_settings.items():
            count = bucket_samples.get(outdoor_temp, 0)
            if count < 10:
                confidence = "low"
            elif count < 30:
                confidence = "medium"
            else:
                confidence = "high"
            details.append(
                {
                    "outdoorTemp": outdoor_temp,
                    "optimalSupplyTemp": optimal,
                    "sampleCount": count,
                    "confidence": confidence,
                }
            )
        details.sort(key=lambda d: d["outdoorTemp"])
        cfg = self._config
        return {
            "samplesCollected": len(self._history),
            "historyCapacity": cfg["historySize"],
            "fillPercentage": js_round((len(self._history) / cfg["historySize"]) * 100),
            "bucketsLearned": len(self._optimal_settings),
            "bucketDetails": details,
            "configuration": {
                "minAcceptableCOP": cfg["minAcceptableCOP"],
                "targetCOP": cfg["targetCOP"],
                "strategy": cfg["strategy"],
                "tempRange": f"{js_number_str(cfg['minSupplyTemp'])}-{js_number_str(cfg['maxSupplyTemp'])}°C",
            },
        }

    # ------------------------------------------------------------------ settings
    def update_min_supply_temp(self, value: float) -> None:
        """Set the minimum supply temperature."""
        self._config["minSupplyTemp"] = value

    def update_max_supply_temp(self, value: float) -> None:
        """Set the maximum supply temperature."""
        self._config["maxSupplyTemp"] = value

    def update_min_acceptable_cop(self, value: float) -> None:
        """Set the minimum acceptable COP."""
        self._config["minAcceptableCOP"] = value

    def update_target_cop(self, value: float) -> None:
        """Set the target COP."""
        self._config["targetCOP"] = value

    def update_strategy(self, strategy: str) -> None:
        """Set the optimization strategy."""
        self._config["strategy"] = strategy

    def destroy(self) -> None:
        """Release resources (kept for parity with the TypeScript API)."""
        self._history = []
        self._optimal_settings.clear()


def _sum(values: list[float]) -> float:
    total: float = 0
    for value in values:
        total += value
    return total


def _div0(numerator: float) -> float:
    """JS division by zero: +-Infinity, or NaN for 0/0."""
    if numerator == 0 or math.isnan(numerator):
        return math.nan
    return math.inf if numerator > 0 else -math.inf
