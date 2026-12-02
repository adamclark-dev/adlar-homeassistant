"""Port of lib/shared/cop-diagnostics.ts (describe a COP calculation for diagnostics)."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Protocol

from ..util.jscompat import js_round


class _CalculationResult(Protocol):
    cop: float
    method: str
    is_outlier: bool
    outlier_reason: str | None


@dataclass(slots=True, frozen=True)
class COPDiagnostic:
    """Accepted/rejected COP calculation, kept separately from accepted measurements."""

    timestamp: float
    quality: str  # 'valid' | 'idle' | 'outlier' | 'insufficient_data'
    accepted_cop: float | None
    raw_cop: float | None
    reason: str | None
    method: str
    electrical_power_w: float | None
    flow_lpm: float | None
    delta_t_c: float | None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "timestamp": self.timestamp,
            "quality": self.quality,
            "acceptedCOP": self.accepted_cop,
            "rawCOP": self.raw_cop,
            "reason": self.reason,
            "method": self.method,
            "electricalPowerW": self.electrical_power_w,
            "flowLpm": self.flow_lpm,
            "deltaTC": self.delta_t_c,
        }


def describe_cop(
    result: _CalculationResult,
    now_ms: float,
    *,
    electrical_power: float | None = None,
    water_flow_rate: float | None = None,
    inlet_temperature: float | None = None,
    outlet_temperature: float | None = None,
) -> COPDiagnostic:
    """Classify a COP calculation result (valid / idle / outlier / insufficient_data)."""
    cop = result.cop
    finite = math.isfinite(cop)
    idle = result.method == "idle_mode" and cop == 0 and not result.is_outlier
    quality = "insufficient_data"
    if idle:
        quality = "idle"
    elif result.is_outlier:
        quality = "outlier"
    elif finite and cop > 0:
        quality = "valid"
    raw_cop = js_round(cop * 100) / 100 if finite and quality != "insufficient_data" else None
    delta_t = (
        outlet_temperature - inlet_temperature
        if outlet_temperature is not None and inlet_temperature is not None
        else None
    )
    return COPDiagnostic(
        timestamp=now_ms,
        quality=quality,
        accepted_cop=raw_cop if quality == "valid" or idle else None,
        raw_cop=raw_cop,
        reason=result.outlier_reason,
        method=result.method,
        electrical_power_w=electrical_power,
        flow_lpm=water_flow_rate,
        delta_t_c=delta_t,
    )
