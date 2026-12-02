"""Port of lib/shared/measured-power.ts (select an actual, non-negative power reading)."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


@dataclass(slots=True, frozen=True)
class InternalPowerReading:
    """Power reported by the heat pump itself (W) and when it was received (epoch ms)."""

    value: float
    timestamp: float


@dataclass(slots=True, frozen=True)
class MeasuredPower:
    """Selected power reading."""

    value: float
    source: str  # 'external' | 'internal'
    confidence: str  # 'high' | 'medium'
    timestamp: float
    valid_until: float

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict."""
        return {
            "value": self.value,
            "source": self.source,
            "confidence": self.confidence,
            "timestamp": self.timestamp,
            "validUntil": self.valid_until,
        }


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def select_measured_power(
    external_value: Any,
    external_received_at: float,
    external_ttl_ms: float,
    internal: InternalPowerReading | None,
    internal_ttl_ms: float,
    now: float,
) -> MeasuredPower | None:
    """Prefer a fresh external reading, then a fresh internal one; never estimate."""
    if (
        _is_finite_number(external_value)
        and external_value >= 0
        and external_received_at > 0
        and external_received_at <= now <= external_received_at + external_ttl_ms
    ):
        return MeasuredPower(
            value=external_value,
            source="external",
            confidence="high",
            timestamp=now,
            valid_until=external_received_at + external_ttl_ms,
        )
    if (
        internal is not None
        and _is_finite_number(internal.value)
        and internal.value >= 0
        and _is_finite_number(internal.timestamp)
        and internal.timestamp > 0
        and internal.timestamp <= now <= internal.timestamp + internal_ttl_ms
    ):
        return MeasuredPower(
            value=internal.value,
            source="internal",
            confidence="medium",
            timestamp=now,
            valid_until=internal.timestamp + internal_ttl_ms,
        )
    return None
