"""Port of lib/shared/services/cop-calculator.ts (COPCalculator, 7 calculation methods).

Deviations from the TypeScript:
- Randomness: the TS ``temperature_difference`` method draws ``Math.random()`` three times.
  The port is deterministic by default (every draw returns 0.5, which makes each random term
  neutral); a ``rand`` callable can be injected for parity tests.
- FIX #5: a non-finite (NaN) COP is flagged as an outlier (the TS let NaN pass because every
  comparison with NaN is false). Infinity was already flagged by the max threshold.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import math
from typing import Any, Final

from ..util.jscompat import js_template_value, js_to_fixed, js_truthy

# DeviceConstants (lib/tuya/constants.ts)
WATER_SPECIFIC_HEAT_CAPACITY: Final = 4186.0  # J/(kg·K)
CELSIUS_TO_KELVIN: Final = 273.15
MIN_VALID_COP: Final = 0.5
MAX_VALID_COP: Final = 8.0
COP_RANGES: Final = {
    "AIR_TO_WATER_MIN": 2.5,
    "AIR_TO_WATER_MAX": 4.5,
    "GROUND_SOURCE_MIN": 3.5,
    "GROUND_SOURCE_MAX": 5.5,
    "DURING_DEFROST_MIN": 1.0,
    "DURING_DEFROST_MAX": 2.0,
    "IDEAL_CONDITIONS_MIN": 4.0,
    "IDEAL_CONDITIONS_MAX": 6.0,
}
CARNOT_EFFICIENCY: Final = {
    "BASE_EFFICIENCY": 0.4,
    "FREQUENCY_FACTOR": 0.1,
    "MIN_EFFICIENCY": 0.3,
    "MAX_EFFICIENCY": 0.5,
}
POWER_ESTIMATION: Final = {
    "COMPRESSOR_BASE_POWER": 500.0,
    "COMPRESSOR_MAX_POWER": 4000.0,
    "COMPRESSOR_MIN_FREQUENCY": 20.0,
    "COMPRESSOR_MAX_FREQUENCY": 120.0,
    "COMPRESSOR_POWER_CURVE_EXPONENT": 1.8,
    "FAN_BASE_POWER": 50.0,
    "FAN_MAX_POWER": 300.0,
    "FAN_MIN_FREQUENCY": 10.0,
    "FAN_MAX_FREQUENCY": 100.0,
    "FAN_POWER_CURVE_EXPONENT": 2.2,
    "AUXILIARY_POWER_BASE": 150.0,
    "AUXILIARY_POWER_VARIABLE": 50.0,
    "DEFROST_POWER_MULTIPLIER": 1.3,
}

METHODS: Final = (
    "direct_thermal",
    "carnot_estimation",
    "temperature_difference",
    "refrigerant_circuit",
    "valve_correlation",
    "power_module",
    "power_estimation",
)

# camelCase (TS) -> snake_case (Python) field names of COPDataSources
_FIELD_MAP: Final = {
    "electricalPower": "electrical_power",
    "waterFlowRate": "water_flow_rate",
    "inletTemperature": "inlet_temperature",
    "outletTemperature": "outlet_temperature",
    "compressorFrequency": "compressor_frequency",
    "ambientTemperature": "ambient_temperature",
    "fanMotorFrequency": "fan_motor_frequency",
    "highPressureTemperature": "high_pressure_temperature",
    "lowPressureTemperature": "low_pressure_temperature",
    "suctionTemperature": "suction_temperature",
    "dischargeTemperature": "discharge_temperature",
    "economizerInletTemperature": "economizer_inlet_temperature",
    "economizerOutletTemperature": "economizer_outlet_temperature",
    "eevPulseSteps": "eev_pulse_steps",
    "eviPulseSteps": "evi_pulse_steps",
    "powerModuleType": "power_module_type",
    "voltageA": "voltage_a",
    "voltageB": "voltage_b",
    "voltageC": "voltage_c",
    "currentA": "current_a",
    "currentB": "current_b",
    "currentC": "current_c",
    "internalPower": "internal_power",
    "isDefrosting": "is_defrosting",
    "systemMode": "system_mode",
}


@dataclass(slots=True)
class COPDataSources:
    """Sensor inputs for the COP calculation (all optional)."""

    electrical_power: float | None = None  # W
    water_flow_rate: float | None = None  # L/min
    inlet_temperature: float | None = None  # °C
    outlet_temperature: float | None = None  # °C
    compressor_frequency: float | None = None  # Hz
    ambient_temperature: float | None = None  # °C
    fan_motor_frequency: float | None = None  # Hz
    high_pressure_temperature: float | None = None
    low_pressure_temperature: float | None = None
    suction_temperature: float | None = None
    discharge_temperature: float | None = None
    economizer_inlet_temperature: float | None = None
    economizer_outlet_temperature: float | None = None
    eev_pulse_steps: float | None = None
    evi_pulse_steps: float | None = None
    power_module_type: float | None = None  # 0=None, 1=single-phase, 2=three-phase
    voltage_a: float | None = None
    voltage_b: float | None = None
    voltage_c: float | None = None
    current_a: float | None = None
    current_b: float | None = None
    current_c: float | None = None
    internal_power: float | None = None
    is_defrosting: bool | None = None
    system_mode: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> COPDataSources:
        """Build from a mapping with TS (camelCase) or Python (snake_case) keys."""
        kwargs: dict[str, Any] = {}
        for key, value in data.items():
            name = _FIELD_MAP.get(key, key)
            if name in cls.__dataclass_fields__:
                kwargs[name] = value
        return cls(**kwargs)


@dataclass(slots=True)
class COPCalculationConfig:
    """Calculation overrides."""

    force_method: str | None = "auto"
    custom_outlier_thresholds: tuple[float, float] | None = None  # (min, max)
    enable_outlier_detection: bool = True

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> COPCalculationConfig:
        """Build from the TS config shape (``forceMethod``, ``customOutlierThresholds``, ...)."""
        if not data:
            return cls()
        thresholds = data.get("customOutlierThresholds", data.get("custom_outlier_thresholds"))
        custom: tuple[float, float] | None = None
        if isinstance(thresholds, Mapping):
            custom = (float(thresholds["minCOP"]), float(thresholds["maxCOP"]))
        elif isinstance(thresholds, (tuple, list)):
            custom = (float(thresholds[0]), float(thresholds[1]))
        enable = data.get("enableOutlierDetection", data.get("enable_outlier_detection"))
        return cls(
            force_method=data.get("forceMethod", data.get("force_method", "auto")),
            custom_outlier_thresholds=custom,
            enable_outlier_detection=enable is not False,
        )


@dataclass(slots=True)
class COPResult:
    """Result of a COP calculation (TS ``COPCalculationResult``)."""

    cop: float
    method: str
    confidence: str
    is_outlier: bool = False
    outlier_reason: str | None = None
    diagnostic_info: dict[str, Any] | None = None
    data_sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    calculation_details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """TS-shaped dict (camelCase, undefined fields dropped)."""
        out: dict[str, Any] = {
            "cop": self.cop,
            "method": self.method,
            "confidence": self.confidence,
            "isOutlier": self.is_outlier,
            "dataSources": {k: dict(v) for k, v in self.data_sources.items()},
        }
        if self.outlier_reason is not None:
            out["outlierReason"] = self.outlier_reason
        if self.diagnostic_info is not None:
            out["diagnosticInfo"] = dict(self.diagnostic_info)
        if self.calculation_details is not None:
            out["calculationDetails"] = {
                k: v for k, v in self.calculation_details.items() if v is not None
            }
        return out


def _rand_default() -> float:
    return 0.5


def _num(value: float | None, default: float = 0.0) -> float:
    """JS ``value || default`` for numbers."""
    return float(value) if js_truthy(value) else default  # type: ignore[arg-type]


def _present(value: Any) -> bool:
    """JS ``value !== undefined && value !== null``."""
    return value is not None


def _positive(value: float | None) -> bool:
    return value is not None and value > 0


def _source(value: Any, present: str = "device", absent: str = "estimated") -> str:
    return present if js_truthy(value) else absent


class COPCalculator:
    """COP calculator: picks the most accurate method the available data allows."""

    def __init__(self, rand: Callable[[], float] | None = None) -> None:
        """Create a calculator; ``rand`` replaces ``Math.random`` (default: always 0.5)."""
        self._rand = rand or _rand_default

    # ── public API ────────────────────────────────────────────────────────────

    def calculate_cop(
        self,
        data: COPDataSources,
        config: COPCalculationConfig | None = None,
    ) -> COPResult:
        """Calculate COP with the best available method (decision tree 1→6→7→4→2→5→3)."""
        cfg = config or COPCalculationConfig()
        if cfg.force_method and cfg.force_method != "auto":
            return self._calculate_with_method(data, cfg.force_method, cfg)

        if self._can_use_direct_thermal(data):
            return self._calculate_with_method(data, "direct_thermal", cfg)
        if self._can_use_power_module(data):
            return self._calculate_with_method(data, "power_module", cfg)
        if self._can_use_power_estimation(data):
            return self._calculate_with_method(data, "power_estimation", cfg)
        if self._can_use_refrigerant_circuit(data):
            return self._calculate_with_method(data, "refrigerant_circuit", cfg)
        if self._can_use_carnot_estimation(data):
            return self._calculate_with_method(data, "carnot_estimation", cfg)
        if self._can_use_valve_correlation(data):
            return self._calculate_with_method(data, "valve_correlation", cfg)
        if self._can_use_temperature_difference(data):
            return self._calculate_with_method(data, "temperature_difference", cfg)

        return COPResult(
            cop=0.0,
            method="insufficient_data",
            confidence="low",
            is_outlier=False,
            data_sources={},
            diagnostic_info=self._generate_diagnostic_info(data),
        )

    # ── dispatch ──────────────────────────────────────────────────────────────

    def _calculate_with_method(
        self, data: COPDataSources, method: str, config: COPCalculationConfig
    ) -> COPResult:
        handlers: dict[str, Callable[[COPDataSources], COPResult]] = {
            "direct_thermal": self._calculate_direct_thermal,
            "carnot_estimation": self._calculate_carnot_estimation,
            "temperature_difference": self._calculate_temperature_difference,
            "refrigerant_circuit": self._calculate_refrigerant_circuit,
            "valve_correlation": self._calculate_valve_correlation,
            "power_module": self._calculate_power_module,
            "power_estimation": self._calculate_power_estimation,
        }
        handler = handlers.get(method)
        if handler is None:
            result = COPResult(
                cop=0.0,
                method="insufficient_data",
                confidence="low",
                is_outlier=False,
                diagnostic_info={
                    "primaryIssue": "unknown_method",
                    "troubleshootingHint": f"Invalid COP calculation method: {method}",
                },
                data_sources={},
            )
        else:
            result = handler(data)

        if config.enable_outlier_detection is not False:
            _detect_outliers(result, config.custom_outlier_thresholds)
        return result

    # ── Method 1: direct thermal ──────────────────────────────────────────────

    def _calculate_direct_thermal(self, data: COPDataSources) -> COPResult:
        water_flow_rate = float(data.water_flow_rate)  # type: ignore[arg-type]
        inlet = float(data.inlet_temperature)  # type: ignore[arg-type]
        outlet = float(data.outlet_temperature)  # type: ignore[arg-type]
        electrical_power = float(data.electrical_power)  # type: ignore[arg-type]
        compressor_freq = _num(data.compressor_frequency)

        if compressor_freq <= 0:
            return COPResult(
                cop=0.0,
                method="idle_mode",
                confidence="high",
                is_outlier=False,
                data_sources={
                    "electricalPower": {"value": electrical_power, "source": "device"},
                    "waterFlowRate": {"value": water_flow_rate, "source": "device"},
                    "temperatureDifference": {"value": outlet - inlet, "source": "device"},
                    "compressorFrequency": {
                        "value": compressor_freq,
                        "source": _source(data.compressor_frequency),
                    },
                },
                outlier_reason=(
                    "Compressor not running - detecting backup heater operation, not heat pump"
                ),
                calculation_details={"thermalOutput": 0},
            )

        mass_flow_rate = water_flow_rate / 60
        temperature_difference = outlet - inlet
        thermal_output = mass_flow_rate * WATER_SPECIFIC_HEAT_CAPACITY * temperature_difference
        cop = _div(thermal_output, electrical_power)

        return COPResult(
            cop=cop,
            method="direct_thermal",
            confidence="high",
            is_outlier=False,
            data_sources={
                "electricalPower": {"value": electrical_power, "source": "device"},
                "waterFlowRate": {"value": water_flow_rate, "source": "device"},
                "temperatureDifference": {"value": temperature_difference, "source": "device"},
            },
            calculation_details={"thermalOutput": thermal_output, "massFlowRate": mass_flow_rate},
        )

    # ── Method 2: Carnot estimation ───────────────────────────────────────────

    def _calculate_carnot_estimation(self, data: COPDataSources) -> COPResult:
        outlet = float(data.outlet_temperature)  # type: ignore[arg-type]
        ambient = float(data.ambient_temperature)  # type: ignore[arg-type]
        compressor_freq = _num(data.compressor_frequency)

        if compressor_freq <= 0:
            return COPResult(
                cop=0.0,
                method="idle_mode",
                confidence="high",
                is_outlier=False,
                data_sources={
                    "ambientTemperature": {"value": ambient, "source": "device"},
                    "compressorFrequency": {
                        "value": compressor_freq,
                        "source": _source(data.compressor_frequency),
                    },
                },
                outlier_reason="Compressor not running (frequency ≤ 0 Hz)",
            )

        hot_k = outlet + CELSIUS_TO_KELVIN
        cold_k = ambient + CELSIUS_TO_KELVIN
        carnot_cop = _div(hot_k, hot_k - cold_k)
        efficiency_factor = min(
            max(
                CARNOT_EFFICIENCY["BASE_EFFICIENCY"]
                + (compressor_freq / 100) * CARNOT_EFFICIENCY["FREQUENCY_FACTOR"],
                CARNOT_EFFICIENCY["MIN_EFFICIENCY"],
            ),
            CARNOT_EFFICIENCY["MAX_EFFICIENCY"],
        )
        cop = carnot_cop * efficiency_factor

        return COPResult(
            cop=cop,
            method="carnot_estimation",
            confidence="medium",
            is_outlier=False,
            data_sources={
                "ambientTemperature": {"value": ambient, "source": "device"},
                "temperatureDifference": {"value": outlet - ambient, "source": "calculated"},
            },
            calculation_details={"carnotCOP": carnot_cop, "efficiencyFactor": efficiency_factor},
        )

    # ── Method 3: temperature difference (empirical) ──────────────────────────

    def _calculate_temperature_difference(self, data: COPDataSources) -> COPResult:
        inlet = float(data.inlet_temperature)  # type: ignore[arg-type]
        outlet = float(data.outlet_temperature)  # type: ignore[arg-type]
        temperature_difference = outlet - inlet

        ambient = _num(data.ambient_temperature, 10.0)
        compressor_freq = _num(data.compressor_frequency)
        is_defrosting = js_truthy(data.is_defrosting)

        if compressor_freq <= 0:
            return COPResult(
                cop=0.0,
                method="idle_mode",
                confidence="high",
                is_outlier=False,
                data_sources={
                    "temperatureDifference": {
                        "value": temperature_difference,
                        "source": "calculated",
                    },
                    "compressorFrequency": {
                        "value": compressor_freq,
                        "source": _source(data.compressor_frequency),
                    },
                },
                outlier_reason="Compressor not running (frequency ≤ 0 Hz)",
                calculation_details={"thermalOutput": 0},
            )

        base_cop = self._base_cop_from_temperature(temperature_difference)
        base_cop *= _ambient_correction(ambient)
        base_cop *= _load_correction(compressor_freq, temperature_difference)
        base_cop *= _operation_correction(outlet, ambient)
        base_cop *= self._environmental_variation(temperature_difference, ambient)

        if is_defrosting:
            base_cop = max(base_cop * 0.5, COP_RANGES["DURING_DEFROST_MIN"])

        final_cop = max(1.5, min(base_cop, 6.5))

        return COPResult(
            cop=float(js_to_fixed(final_cop, 2)),
            method="temperature_difference",
            confidence="low",
            is_outlier=False,
            data_sources={
                "temperatureDifference": {"value": temperature_difference, "source": "device"},
                "ambientTemperature": {
                    "value": ambient,
                    "source": _source(data.ambient_temperature),
                },
                "compressorFrequency": {
                    "value": compressor_freq,
                    "source": _source(data.compressor_frequency),
                },
            },
        )

    def _base_cop_from_temperature(self, temp_diff: float) -> float:
        rnd = self._rand
        if temp_diff <= 1:
            return 1.8 + rnd() * 0.4
        if temp_diff <= 3:
            return 2.2 + (temp_diff - 1) * 0.25 + (rnd() - 0.5) * 0.3
        if temp_diff <= 6:
            base = 2.7 + (temp_diff - 3) * 0.2
            return base + (rnd() - 0.5) * 0.4
        if temp_diff <= 10:
            base = 3.3 + (temp_diff - 6) * 0.15
            return base + (rnd() - 0.5) * 0.3
        if temp_diff <= 15:
            base = 3.9 + (temp_diff - 10) * 0.08
            return base + (rnd() - 0.5) * 0.25
        max_cop = 4.3
        penalty = max(0.0, (temp_diff - 15) * 0.05)
        return max(3.5, max_cop - penalty + (rnd() - 0.5) * 0.2)

    def _environmental_variation(self, temp_diff: float, ambient: float) -> float:
        variation_range = 0.08
        if ambient < 0 or ambient > 25:
            variation_range *= 1.3
        if temp_diff < 2 or temp_diff > 12:
            variation_range *= 1.2
        variation1 = (self._rand() - 0.5) * 2
        variation2 = (self._rand() - 0.5) * 2
        normal_variation = (variation1 + variation2) / 2
        return 1.0 + normal_variation * variation_range

    # ── Method 4: refrigerant circuit ─────────────────────────────────────────

    def _calculate_refrigerant_circuit(self, data: COPDataSources) -> COPResult:
        hp = float(data.high_pressure_temperature)  # type: ignore[arg-type]
        lp = float(data.low_pressure_temperature)  # type: ignore[arg-type]
        suction = float(data.suction_temperature)  # type: ignore[arg-type]
        discharge = float(data.discharge_temperature)  # type: ignore[arg-type]
        compressor_freq = _num(data.compressor_frequency)

        if compressor_freq <= 0:
            return COPResult(
                cop=0.0,
                method="idle_mode",
                confidence="high",
                is_outlier=False,
                data_sources={
                    "refrigerantCircuit": {
                        "value": "No circulation - compressor off",
                        "source": "calculated",
                    },
                    "compressorFrequency": {
                        "value": compressor_freq,
                        "source": _source(data.compressor_frequency),
                    },
                },
                outlier_reason="Compressor not running (frequency ≤ 0 Hz)",
                calculation_details={"thermalOutput": 0, "refrigerantEfficiency": 0},
            )

        hp_k = hp + CELSIUS_TO_KELVIN
        lp_k = lp + CELSIUS_TO_KELVIN
        suction_k = suction + CELSIUS_TO_KELVIN
        discharge_k = discharge + CELSIUS_TO_KELVIN
        temperature_span = discharge_k - suction_k
        theoretical_cop = _div(hp_k, hp_k - lp_k)

        efficiency = 0.45
        if temperature_span > 60:
            efficiency *= 0.9
        elif temperature_span < 30:
            efficiency *= 0.85
        else:
            efficiency *= 1.05
        efficiency += (compressor_freq / 100 - 0.5) * 0.1
        efficiency = max(0.25, min(0.65, efficiency))

        cop = theoretical_cop * efficiency

        return COPResult(
            cop=cop,
            method="refrigerant_circuit",
            confidence="high",
            is_outlier=False,
            data_sources={
                "refrigerantCircuit": {
                    "value": f"HP:{js_template_value(hp)}°C LP:{js_template_value(lp)}°C",
                    "source": "internal",
                },
                "temperatureDifference": {
                    "value": temperature_span - CELSIUS_TO_KELVIN,
                    "source": "calculated",
                },
            },
            calculation_details={
                "carnotCOP": theoretical_cop,
                "refrigerantEfficiency": efficiency,
                "efficiencyFactor": efficiency,
            },
        )

    # ── Method 5: valve correlation ───────────────────────────────────────────

    def _calculate_valve_correlation(self, data: COPDataSources) -> COPResult:
        eev = float(data.eev_pulse_steps)  # type: ignore[arg-type]
        evi = float(data.evi_pulse_steps)  # type: ignore[arg-type]
        inlet = float(data.inlet_temperature)  # type: ignore[arg-type]
        outlet = float(data.outlet_temperature)  # type: ignore[arg-type]
        compressor_freq = _num(data.compressor_frequency)

        if compressor_freq <= 0:
            return COPResult(
                cop=0.0,
                method="idle_mode",
                confidence="high",
                is_outlier=False,
                data_sources={
                    "valvePositions": {
                        "value": (
                            f"EEV:{js_template_value(eev)}, EVI:{js_template_value(evi)}"
                            " (no operation)"
                        ),
                        "source": "device",
                    },
                    "compressorFrequency": {
                        "value": compressor_freq,
                        "source": _source(data.compressor_frequency),
                    },
                },
                outlier_reason="Compressor not running (frequency ≤ 0 Hz)",
                calculation_details={"thermalOutput": 0, "valveEfficiencyFactor": 0},
            )

        temperature_difference = outlet - inlet
        factor = 1.0
        if eev < 100:
            factor *= 0.7
        elif eev > 450:
            factor *= 0.8
        else:
            factor *= 1.0 + math.sin(((eev - 100) / 350) * math.pi) * 0.15

        if evi < 50:
            factor *= 0.85
        elif evi > 350:
            factor *= 0.9
        else:
            factor *= 1.0 + math.sin(((evi - 50) / 300) * math.pi) * 0.1

        base_cop = 2.0
        if temperature_difference > 5:
            base_cop = 2.5 + (temperature_difference - 5) * 0.12

        cop = min(base_cop * factor, 6.5)
        frequency_factor = 0.9 + (compressor_freq / 100) * 0.2
        adjusted = cop * frequency_factor

        return COPResult(
            cop=adjusted,
            method="valve_correlation",
            confidence="medium",
            is_outlier=False,
            data_sources={
                "valvePositions": {
                    "value": f"EEV:{js_template_value(eev)} EVI:{js_template_value(evi)}",
                    "source": "internal",
                },
                "temperatureDifference": {"value": temperature_difference, "source": "internal"},
            },
            calculation_details={
                "valveEfficiencyFactor": factor,
                "efficiencyFactor": frequency_factor,
            },
        )

    # ── Method 6: power module ────────────────────────────────────────────────

    def _calculate_power_module(self, data: COPDataSources) -> COPResult:
        compressor_freq = _num(data.compressor_frequency)
        if compressor_freq <= 0:
            return COPResult(
                cop=0.0,
                method="idle_mode",
                confidence="high",
                is_outlier=False,
                data_sources={
                    "compressorFrequency": {"value": compressor_freq, "source": "internal"},
                },
                calculation_details={"calculatedPower": 0},
                outlier_reason=(
                    "Compressor not running (frequency ≤ 0 Hz) - detected backup heater operation"
                ),
            )

        calculated_power = 0.0
        power_source = "unknown"
        if (
            data.power_module_type == 1
            and js_truthy(data.internal_power)
            and float(data.internal_power) > 0  # type: ignore[arg-type]
        ):
            calculated_power = float(data.internal_power)  # type: ignore[arg-type]
            power_source = "single_phase_internal"
        elif data.power_module_type == 2:
            avg_voltage = (_num(data.voltage_a) + _num(data.voltage_b) + _num(data.voltage_c)) / 3
            avg_current = (_num(data.current_a) + _num(data.current_b) + _num(data.current_c)) / 3
            calculated_power = math.sqrt(3) * avg_voltage * avg_current * 0.85
            power_source = "three_phase_calculated"

        water_flow_rate = float(data.water_flow_rate)  # type: ignore[arg-type]
        inlet = float(data.inlet_temperature)  # type: ignore[arg-type]
        outlet = float(data.outlet_temperature)  # type: ignore[arg-type]
        mass_flow_rate = water_flow_rate / 60
        temperature_difference = outlet - inlet
        thermal_output = mass_flow_rate * WATER_SPECIFIC_HEAT_CAPACITY * temperature_difference
        cop = _div(thermal_output, calculated_power)

        return COPResult(
            cop=cop,
            method="power_module",
            confidence="high",
            is_outlier=False,
            data_sources={
                "powerModule": {
                    "value": f"{js_template_value(calculated_power)}W ({power_source})",
                    "source": "internal",
                },
                "waterFlowRate": {"value": water_flow_rate, "source": "internal"},
                "temperatureDifference": {"value": temperature_difference, "source": "internal"},
            },
            calculation_details={
                "thermalOutput": thermal_output,
                "calculatedPower": calculated_power,
                "massFlowRate": mass_flow_rate,
                "powerFactor": 0.85 if data.power_module_type == 2 else None,
            },
        )

    # ── Method 7: power estimation ────────────────────────────────────────────

    def _calculate_power_estimation(self, data: COPDataSources) -> COPResult:
        compressor_freq = float(data.compressor_frequency)  # type: ignore[arg-type]
        fan_freq = float(data.fan_motor_frequency)  # type: ignore[arg-type]
        water_flow_rate = float(data.water_flow_rate)  # type: ignore[arg-type]
        inlet = float(data.inlet_temperature)  # type: ignore[arg-type]
        outlet = float(data.outlet_temperature)  # type: ignore[arg-type]
        is_defrosting = js_truthy(data.is_defrosting)
        c = POWER_ESTIMATION

        comp_norm = max(
            0.0,
            min(
                1.0,
                (compressor_freq - c["COMPRESSOR_MIN_FREQUENCY"])
                / (c["COMPRESSOR_MAX_FREQUENCY"] - c["COMPRESSOR_MIN_FREQUENCY"]),
            ),
        )
        compressor_power = c["COMPRESSOR_BASE_POWER"] + (
            c["COMPRESSOR_MAX_POWER"] - c["COMPRESSOR_BASE_POWER"]
        ) * (comp_norm ** c["COMPRESSOR_POWER_CURVE_EXPONENT"])

        fan_norm = max(
            0.0,
            min(
                1.0,
                (fan_freq - c["FAN_MIN_FREQUENCY"])
                / (c["FAN_MAX_FREQUENCY"] - c["FAN_MIN_FREQUENCY"]),
            ),
        )
        fan_power = c["FAN_BASE_POWER"] + (c["FAN_MAX_POWER"] - c["FAN_BASE_POWER"]) * (
            fan_norm ** c["FAN_POWER_CURVE_EXPONENT"]
        )

        flow_norm = min(1.0, water_flow_rate / 50)
        auxiliary_power = c["AUXILIARY_POWER_BASE"] + c["AUXILIARY_POWER_VARIABLE"] * flow_norm

        total_power = compressor_power + fan_power + auxiliary_power
        if is_defrosting:
            total_power *= c["DEFROST_POWER_MULTIPLIER"]

        mass_flow_rate = water_flow_rate / 60
        temperature_difference = outlet - inlet
        thermal_output = mass_flow_rate * WATER_SPECIFIC_HEAT_CAPACITY * temperature_difference
        cop = _div(thermal_output, total_power)

        return COPResult(
            cop=cop,
            method="power_estimation",
            confidence="high",
            is_outlier=False,
            data_sources={
                "electricalPower": {"value": total_power, "source": "estimated"},
                "waterFlowRate": {"value": water_flow_rate, "source": "internal"},
                "temperatureDifference": {"value": temperature_difference, "source": "internal"},
                "powerEstimation": {
                    "value": (
                        f"Comp:{js_template_value(compressor_freq)}Hz "
                        f"Fan:{js_template_value(fan_freq)}Hz"
                    ),
                    "source": "internal",
                },
            },
            calculation_details={
                "thermalOutput": thermal_output,
                "calculatedPower": total_power,
                "massFlowRate": mass_flow_rate,
                "compressorPower": compressor_power,
                "fanPower": fan_power,
                "auxiliaryPower": auxiliary_power,
                "compressorFreqNormalized": comp_norm,
                "fanFreqNormalized": fan_norm,
                "defrostMultiplier": c["DEFROST_POWER_MULTIPLIER"] if is_defrosting else 1.0,
            },
        )

    # ── availability checks ───────────────────────────────────────────────────

    @staticmethod
    def _can_use_direct_thermal(d: COPDataSources) -> bool:
        return (
            _positive(d.water_flow_rate)
            and _present(d.inlet_temperature)
            and _present(d.outlet_temperature)
            and _positive(d.electrical_power)
            and _positive(d.compressor_frequency)
        )

    @staticmethod
    def _can_use_carnot_estimation(d: COPDataSources) -> bool:
        return (
            _present(d.outlet_temperature)
            and _present(d.ambient_temperature)
            and _positive(d.compressor_frequency)
        )

    @staticmethod
    def _can_use_temperature_difference(d: COPDataSources) -> bool:
        return (
            _present(d.inlet_temperature)
            and _present(d.outlet_temperature)
            and _positive(d.compressor_frequency)
        )

    @staticmethod
    def _can_use_refrigerant_circuit(d: COPDataSources) -> bool:
        return (
            _present(d.high_pressure_temperature)
            and _present(d.low_pressure_temperature)
            and _present(d.suction_temperature)
            and _present(d.discharge_temperature)
        )

    @staticmethod
    def _can_use_valve_correlation(d: COPDataSources) -> bool:
        return (
            _present(d.eev_pulse_steps)
            and _present(d.evi_pulse_steps)
            and _present(d.inlet_temperature)
            and _present(d.outlet_temperature)
        )

    @staticmethod
    def _can_use_power_module(d: COPDataSources) -> bool:
        if not (
            _positive(d.water_flow_rate)
            and _present(d.inlet_temperature)
            and _present(d.outlet_temperature)
            and _positive(d.compressor_frequency)
        ):
            return False
        if d.power_module_type == 1 and _positive(d.internal_power):
            return True
        if d.power_module_type == 2:
            has_voltages = (
                js_truthy(d.voltage_a) and js_truthy(d.voltage_b) and js_truthy(d.voltage_c)
            )
            has_currents = (
                js_truthy(d.current_a) and js_truthy(d.current_b) and js_truthy(d.current_c)
            )
            return has_voltages and has_currents
        return False

    @staticmethod
    def _can_use_power_estimation(d: COPDataSources) -> bool:
        return (
            _positive(d.compressor_frequency)
            and _positive(d.fan_motor_frequency)
            and _positive(d.water_flow_rate)
            and _present(d.inlet_temperature)
            and _present(d.outlet_temperature)
        )

    # ── diagnostics ───────────────────────────────────────────────────────────

    @staticmethod
    def _generate_diagnostic_info(d: COPDataSources) -> dict[str, Any]:
        missing: list[str] = []
        secondary: list[str] = []

        has_power = _valid(d.electrical_power)
        has_flow = _valid(d.water_flow_rate)
        has_temp_diff = _valid(d.inlet_temperature) and _valid(d.outlet_temperature)
        has_compressor = _valid(d.compressor_frequency)
        has_ambient = _valid(d.ambient_temperature)
        has_refrigerant = _valid(d.high_pressure_temperature) and _valid(d.low_pressure_temperature)

        if not has_power:
            primary, hint = "no_power_measurement", "enable_power_monitoring"
            missing.append("electrical_power")
        elif not has_flow and not has_temp_diff:
            primary, hint = "no_thermal_measurement", "check_temperature_sensors"
            missing.append("water_flow_rate")
            missing.append("temperature_difference")
        elif not has_flow:
            primary, hint = "no_water_flow", "check_flow_sensor"
            missing.append("water_flow_rate")
        elif not has_temp_diff:
            primary, hint = "no_temperature_difference", "check_temperature_sensors"
            missing.append("temperature_difference")
        elif not has_compressor:
            primary, hint = "no_compressor_data", "check_compressor_communication"
            missing.append("compressor_frequency")
        else:
            primary, hint = "insufficient_sensor_data", "check_multiple_sensors"

        if not has_ambient:
            secondary.append("no_ambient_temperature")
        if not has_refrigerant:
            secondary.append("no_refrigerant_circuit_data")
        if not _valid(d.fan_motor_frequency):
            secondary.append("no_fan_data")

        return {
            "missingRequiredData": missing,
            "primaryIssue": primary,
            "secondaryIssues": secondary,
            "troubleshootingHint": hint,
        }


def _valid(value: Any) -> bool:
    """TS ``isValidValue``: a number > 0."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _div(a: float, b: float) -> float:
    """IEEE-754 division like JS (x/0 → ±Infinity, 0/0 → NaN)."""
    try:
        return a / b
    except ZeroDivisionError:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)


def _ambient_correction(ambient: float) -> float:
    if ambient >= 15:
        return 1.1 + (ambient - 15) * 0.01
    if ambient >= 5:
        return 1.0 + (ambient - 5) * 0.01
    if ambient >= -5:
        return 1.0 - (5 - ambient) * 0.02
    if ambient >= -15:
        return 0.85 - (-5 - ambient) * 0.015
    return max(0.65, 0.7 - (-15 - ambient) * 0.01)


def _load_correction(compressor_freq: float, temp_diff: float) -> float:
    normalized_freq = max(0.2, min(1.0, compressor_freq / 80))
    load_intensity = max(0.3, min(1.0, temp_diff / 12))
    combined = (normalized_freq * 0.7) + (load_intensity * 0.3)
    deviation = abs(combined - 0.7)
    if deviation <= 0.1:
        return 1.05
    if deviation <= 0.2:
        return 1.0 - deviation * 0.25
    return max(0.85, 0.95 - deviation * 0.5)


def _operation_correction(outlet: float, ambient: float) -> float:
    correction = 1.0
    lift = abs(outlet - ambient)
    if lift <= 30:
        correction *= 1.02
    elif lift >= 45:
        correction *= 0.95
    if 35 <= outlet <= 45:
        correction *= 1.01
    elif outlet >= 50:
        correction *= 0.97 - (outlet - 50) * 0.005
    return correction


def _detect_outliers(result: COPResult, custom: tuple[float, float] | None) -> None:
    min_cop = custom[0] if custom is not None else MIN_VALID_COP
    max_cop = custom[1] if custom is not None else MAX_VALID_COP

    if (
        result.cop == 0
        and result.outlier_reason
        and "Compressor not running" in (result.outlier_reason)
    ):
        return

    if result.cop < min_cop:
        result.is_outlier = True
        result.outlier_reason = (
            f"COP {js_to_fixed(result.cop, 2)} below minimum threshold "
            f"({js_template_value(min_cop)})"
        )
    elif result.cop > max_cop:
        result.is_outlier = True
        result.outlier_reason = (
            f"COP {js_to_fixed(result.cop, 2)} above maximum threshold "
            f"({js_template_value(max_cop)})"
        )
    elif math.isnan(result.cop):
        # FIX #5: NaN is not a usable COP (TS let it through).
        result.is_outlier = True
        result.outlier_reason = "COP NaN is not a finite number"

    if result.method == "direct_thermal" and result.cop > 12:
        result.is_outlier = True
        result.outlier_reason = (
            "Extremely high COP suggests measurement error (flow meter or power meter malfunction)"
        )


def get_method_description(method: str) -> str:
    """Human-readable description of a calculation method."""
    return _DESCRIPTIONS.get(method, "Unknown calculation method")


_DESCRIPTIONS: Final = {
    "idle_mode": "Heat pump idle - compressor not running (COP = 0, no heat pump operation)",
    "direct_thermal": (
        "Direct thermal calculation using water flow and temperature difference (±5% accuracy)"
    ),
    "power_module": (
        "Internal power module calculation using built-in power monitoring (±8% accuracy)"
    ),
    "power_estimation": (
        "Power estimation using compressor/fan frequencies and system modeling (±10% accuracy)"
    ),
    "refrigerant_circuit": (
        "Refrigerant circuit analysis using pressure/temperature relationships (±12% accuracy)"
    ),
    "carnot_estimation": (
        "Carnot-based estimation using compressor frequency and ambient temperature (±15% accuracy)"
    ),
    "valve_correlation": (
        "Valve position correlation using EEV/EVI positions and temperatures (±20% accuracy)"
    ),
    "temperature_difference": (
        "Temperature difference estimation using empirical relationships (±30% accuracy)"
    ),
    "insufficient_data": "Insufficient data for COP calculation",
}


def calculate_cop(
    data: COPDataSources | Mapping[str, Any],
    config: COPCalculationConfig | Mapping[str, Any] | None = None,
    rand: Callable[[], float] | None = None,
) -> COPResult:
    """Module-level convenience wrapper around :class:`COPCalculator`."""
    sources = data if isinstance(data, COPDataSources) else COPDataSources.from_dict(data)
    cfg = (
        config
        if isinstance(config, COPCalculationConfig)
        else COPCalculationConfig.from_dict(config)
    )
    return COPCalculator(rand).calculate_cop(sources, cfg)
