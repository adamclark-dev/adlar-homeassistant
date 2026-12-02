"""Port of lib/tuya/adaptive/heating-controller.ts (classic incremental PI controller)."""

from __future__ import annotations

from collections.abc import Sequence
import logging
from typing import Any, TypedDict

from ..util.jscompat import js_max, js_min, js_number_str, js_to_fixed

_LOGGER = logging.getLogger(__name__)

DEFAULT_KP = 5.0
DEFAULT_KI = 1.5
DEFAULT_DEADBAND = 0.3


class ControllerAction(TypedDict):
    """Setpoint action recommended by the PI controller."""

    temperatureAdjustment: float
    reason: str
    priority: str
    controller: str


class PIControllerStatus(TypedDict):
    """Status as reported by ``getStatus`` (TS keys, used in diagnostics JSON)."""

    Kp: float
    Ki: float
    deadband: float
    historySize: int
    currentError: float
    averageError: float
    maxHistorySize: int


class HeatingController:
    """PI controller with dead band, +-3 degC clamp and a 24-point error history."""

    MAX_HISTORY_SIZE = 24  # 2 hours at 5-minute intervals

    def __init__(
        self,
        kp: float | None = None,
        ki: float | None = None,
        deadband: float | None = None,
    ) -> None:
        """Create the controller with its PI parameters."""
        self._kp: float = DEFAULT_KP if kp is None else kp
        self._ki: float = DEFAULT_KI if ki is None else ki
        self._deadband: float = DEFAULT_DEADBAND if deadband is None else deadband
        self._error_history: list[float] = []
        self._thermal_inertia: float = 0  # tau in hours, overshoot prevention
        self._dynamic_deadband_ua: float = 0  # UA for the dynamic dead band

    def calculate_action(self, indoor_temp: float, target_temp: float) -> ControllerAction | None:
        """Temperature adjustment from the PI algorithm, or None within the dead band."""
        error = target_temp - indoor_temp

        effective_deadband = (
            js_max(0.3, js_min(0.8, self._dynamic_deadband_ua * 0.5 + 0.25))
            if self._dynamic_deadband_ua > 0
            else self._deadband
        )

        # Overshoot prevention based on thermal inertia (tau capped at 8 h, ADR-027)
        if self._thermal_inertia > 0 and 0 < error < 2.0:
            heating_rate = 0.3
            effective_tau = js_min(self._thermal_inertia, 8)
            overshoot_margin = effective_tau * heating_rate * 0.2
            if error < overshoot_margin:
                _LOGGER.debug("HeatingController: overshoot prevention, error %.2f", error)
                return None

        if abs(error) < effective_deadband:
            return None

        self._error_history.append(error)
        if len(self._error_history) > self.MAX_HISTORY_SIZE:
            self._error_history.pop(0)

        p_term = self._kp * error
        avg_error = _js_sum(self._error_history) / len(self._error_history)
        i_term = self._ki * avg_error
        adjustment = p_term + i_term
        clamped = js_max(-3, js_min(3, adjustment))

        if abs(clamped) < 0.1:
            return None

        priority = "medium"
        if abs(error) > 2.0:
            priority = "high"
        elif abs(error) < 0.5:
            priority = "low"

        return {
            "temperatureAdjustment": clamped,
            "reason": (
                f"PI Control: Error={js_to_fixed(error, 1)}°C, P={js_to_fixed(p_term, 1)}°C, "
                f"I={js_to_fixed(i_term, 1)}°C"
            ),
            "priority": priority,
            "controller": "heating",
        }

    def update_parameters(self, kp: float, ki: float, deadband: float) -> None:
        """Update Kp/Ki/dead band; raises ValueError outside 0.1-10 / 0.1-10 / 0.1-2."""
        if kp < 0.1 or kp > 10.0:
            raise ValueError(f"Invalid Kp: {js_number_str(kp)} (must be 0.1-10.0)")
        if ki < 0.1 or ki > 10.0:
            raise ValueError(f"Invalid Ki: {js_number_str(ki)} (must be 0.1-10.0)")
        if deadband < 0.1 or deadband > 2.0:
            raise ValueError(f"Invalid deadband: {js_number_str(deadband)} (must be 0.1-2.0)")
        self._kp = kp
        self._ki = ki
        self._deadband = deadband

    def set_thermal_inertia(self, tau: float) -> None:
        """Set tau (hours) for overshoot prevention (0 = disabled)."""
        self._thermal_inertia = js_max(0, tau)

    def set_dynamic_deadband_ua(self, ua: float) -> None:
        """Set UA (kW/degC) for the dynamic dead band (0 = static dead band)."""
        self._dynamic_deadband_ua = js_max(0, ua)

    def reset_history(self) -> None:
        """Clear the error history."""
        self._error_history = []

    def get_status(self) -> PIControllerStatus:
        """Return the controller status for diagnostics."""
        history = self._error_history
        return {
            "Kp": self._kp,
            "Ki": self._ki,
            "deadband": self._deadband,
            "historySize": len(history),
            "currentError": history[-1] if history else 0,
            "averageError": _js_sum(history) / len(history) if history else 0,
            "maxHistorySize": self.MAX_HISTORY_SIZE,
        }

    def get_error_history(self) -> list[float]:
        """Return a copy of the error history."""
        return list(self._error_history)

    def restore_history(self, history: Any) -> None:
        """Restore a persisted error history (ignored when not a list), keeping the last 24."""
        if not isinstance(history, Sequence) or isinstance(history, str):
            return
        self._error_history = list(history)[-self.MAX_HISTORY_SIZE :]

    def destroy(self) -> None:
        """Release resources (kept for parity with the TypeScript API)."""
        self._error_history = []


def _js_sum(values: Sequence[float]) -> float:
    """``reduce((s, e) => s + e, 0)`` (left-to-right, like JS)."""
    total: float = 0
    for value in values:
        total += value
    return total
