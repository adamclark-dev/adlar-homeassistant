"""Adlar / SolarEast Aurora II (Castra) Tuya heat pump profile.

Source: lib/tuya/definitions/adlar-mapping.ts and drivers/intelligent-heat-pump/device.ts,
with the voltage scale corrected (DPS 103/111/112 are ÷10, confirmed by make-all/tuya-local
solareast_aurora2_heatpump.yaml).
"""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfVolumeFlowRate,
)

from .base import (
    ClimateDef,
    DpsDef,
    EnumOption,
    ModeComponents,
    ModeModel,
    Profile,
    WaterHeaterDef,
)

TEMP = SensorDeviceClass.TEMPERATURE
MEAS = SensorStateClass.MEASUREMENT
C = UnitOfTemperature.CELSIUS

# DPS 2 operating mode. The device firmware has reported two spellings for some modes
# ("floor_heatign_and_hot_water" typo, "cold_and_hotwater" vs "cold_and_hot_water");
# all are accepted when reading, the first one is written unless the device last
# reported another spelling of the same mode.
MODE_OPTIONS = (
    EnumOption("cold", ("cold",)),
    EnumOption("heating", ("heating",)),
    EnumOption("floor_heating", ("floor_heating",)),
    EnumOption("hot_water", ("hot_water",)),
    EnumOption("cold_and_hot_water", ("cold_and_hotwater", "cold_and_hot_water")),
    EnumOption("heating_and_hot_water", ("heating_and_hot_water",)),
    EnumOption(
        "floor_heating_and_hot_water",
        ("floor_heating_and_hot_water", "floor_heatign_and_hot_water"),
    ),
)

MODE_MODEL = ModeModel(
    key="mode",
    components={
        "cold": ModeComponents("cool", False),
        "heating": ModeComponents("heat", False),
        "floor_heating": ModeComponents("floor_heat", False),
        "hot_water": ModeComponents(None, True),
        "cold_and_hot_water": ModeComponents("cool", True),
        "heating_and_hot_water": ModeComponents("heat", True),
        "floor_heating_and_hot_water": ModeComponents("floor_heat", True),
    },
)

WORK_MODE_OPTIONS = (
    EnumOption("eco", ("ECO",)),
    EnumOption("normal", ("Normal",)),
    EnumOption("boost", ("Boost",)),
)

HOT_WATER_CURVE_OPTIONS = tuple(
    EnumOption(name.lower(), (name,)) for name in ("OFF", "H1", "H2", "H3", "H4")
)
HEATING_CURVE_OPTIONS = tuple(
    EnumOption(name.lower(), (name,))
    for name in ("OFF", *(f"H{i}" for i in range(1, 9)), *(f"L{i}" for i in range(1, 9)))
)

POWER_MODULE_OPTIONS = (
    EnumOption("none", (0,)),
    EnumOption("single_phase", (1,)),
    EnumOption("three_phase", (2,)),
)

# DPS 10 "water_mode" (Tuya: "Control Temperature"): 0/1, semantics undocumented.
WATER_MODE_OPTIONS = (EnumOption("mode_0", (0,)), EnumOption("mode_1", (1,)))

# FAULT_CODE_DESCRIPTIONS from drivers/intelligent-heat-pump/device.ts
FAULT_OPTIONS = (
    EnumOption("no_fault", (0,)),
    EnumOption("high_pressure_protection", (1,)),
    EnumOption("low_pressure_protection", (2,)),
    EnumOption("compressor_overheating", (3,)),
    EnumOption("discharge_temperature_too_high", (4,)),
    EnumOption("water_flow_sensor_fault", (5,)),
    EnumOption("inlet_temperature_sensor_fault", (6,)),
    EnumOption("outlet_temperature_sensor_fault", (7,)),
    EnumOption("ambient_temperature_sensor_fault", (8,)),
    EnumOption("coil_temperature_sensor_fault", (9,)),
    EnumOption("low_water_flow_protection", (10,)),
    EnumOption("antifreeze_protection", (11,)),
    EnumOption("phase_loss_or_reverse_phase", (12,)),
    EnumOption("communication_error", (13,)),
    EnumOption("eev_valve_fault", (14,)),
    EnumOption("system_pressure_abnormal", (15,)),
)


def _temp(
    dp: int, key: str, *, diagnostic: bool = False, enabled: bool = True, dhw_only: bool = False
) -> DpsDef:
    return DpsDef(
        dp=dp,
        key=key,
        kind="number",
        platform="sensor",
        unit=C,
        device_class=TEMP,
        state_class=MEAS,
        entity_category="diagnostic" if diagnostic else None,
        enabled_default=enabled,
        suggested_display_precision=0,
        dhw_only=dhw_only,
    )


AURORA_DPS: tuple[DpsDef, ...] = (
    # --- controls ---------------------------------------------------------------
    DpsDef(dp=1, key="power", kind="bool", platform="switch", writable=True),
    DpsDef(
        dp=2,
        key="mode",
        kind="enum",
        platform="select",
        writable=True,
        options=MODE_OPTIONS,
    ),
    DpsDef(
        dp=4,
        key="target_temperature",
        kind="number",
        writable=True,
        min_value=5,
        max_value=75,
        step=1,
        write_int=True,
        unit=C,
    ),
    DpsDef(dp=5, key="work_mode", kind="enum", writable=True, options=WORK_MODE_OPTIONS),
    DpsDef(
        dp=10,
        key="water_mode",
        kind="enum",
        platform="select",
        writable=True,
        options=WATER_MODE_OPTIONS,
        entity_category="config",
        enabled_default=False,
    ),
    DpsDef(
        dp=11,
        key="hot_water_curve",
        kind="enum",
        platform="select",
        writable=True,
        options=HOT_WATER_CURVE_OPTIONS,
        entity_category="config",
        dhw_only=True,
    ),
    DpsDef(
        dp=13,
        key="heating_curve",
        kind="enum",
        platform="select",
        writable=True,
        options=HEATING_CURVE_OPTIONS,
        entity_category="config",
    ),
    DpsDef(
        dp=101,
        key="hot_water_target_temperature",
        kind="number",
        writable=True,
        min_value=35,
        max_value=75,
        step=1,
        write_int=True,
        unit=C,
        dhw_only=True,
    ),
    DpsDef(
        dp=106,
        key="power_module",
        kind="enum",
        platform="select",
        writable=True,
        options=POWER_MODULE_OPTIONS,
        entity_category="config",
    ),
    # --- status -----------------------------------------------------------------
    DpsDef(
        dp=14,
        key="firmware",
        kind="string",
        platform="sensor",
        transform="firmware",
        entity_category="diagnostic",
    ),
    DpsDef(
        dp=15,
        key="fault",
        kind="enum",
        platform="sensor",
        device_class=SensorDeviceClass.ENUM,
        options=FAULT_OPTIONS,
        unknown_option="unknown",
        expose_raw=True,
    ),
    DpsDef(
        dp=15,
        key="fault_active",
        kind="number",
        platform="binary_sensor",
        device_class=BinarySensorDeviceClass.PROBLEM,
        off_values=(0, "0"),
    ),
    DpsDef(
        dp=27,
        key="compressor",
        kind="bool",
        platform="binary_sensor",
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    DpsDef(
        dp=31,
        key="backwater",
        kind="bool",
        platform="binary_sensor",
        entity_category="diagnostic",
    ),
    DpsDef(dp=33, key="defrost", kind="bool", platform="binary_sensor"),
    # --- measurements -------------------------------------------------------------
    DpsDef(
        dp=16,
        key="eev_steps",
        kind="number",
        platform="sensor",
        state_class=MEAS,
        entity_category="diagnostic",
        enabled_default=False,
    ),
    DpsDef(
        dp=18,
        key="energy_today",
        kind="number",
        platform="sensor",
        scale=2,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    DpsDef(
        dp=20,
        key="compressor_frequency",
        kind="number",
        platform="sensor",
        unit=UnitOfFrequency.HERTZ,
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=MEAS,
    ),
    _temp(21, "inlet_temperature"),
    _temp(22, "outlet_temperature"),
    _temp(23, "coil_temperature", diagnostic=True),
    _temp(24, "discharge_temperature", diagnostic=True),
    DpsDef(
        dp=25,
        key="evi_steps",
        kind="number",
        platform="sensor",
        state_class=MEAS,
        entity_category="diagnostic",
        enabled_default=False,
    ),
    _temp(26, "ambient_temperature"),
    _temp(35, "high_pressure_temperature", diagnostic=True),
    _temp(36, "low_pressure_temperature", diagnostic=True),
    _temp(37, "condenser_temperature", diagnostic=True),
    _temp(38, "tank_temperature", dhw_only=True),
    DpsDef(
        dp=39,
        key="water_flow",
        kind="number",
        platform="sensor",
        unit=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        state_class=MEAS,
    ),
    DpsDef(
        dp=40,
        key="fan_frequency",
        kind="number",
        platform="sensor",
        unit=UnitOfFrequency.HERTZ,
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=MEAS,
        entity_category="diagnostic",
    ),
    _temp(41, "suction_temperature", diagnostic=True),
    _temp(107, "economizer_inlet_temperature", diagnostic=True),
    _temp(108, "economizer_outlet_temperature", diagnostic=True),
    # --- power module (DPS 102-112; only populated when a module is installed) ----
    DpsDef(
        dp=102,
        key="current_a",
        kind="number",
        platform="sensor",
        scale=3,
        unit=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=MEAS,
        suggested_display_precision=2,
    ),
    DpsDef(
        dp=103,
        key="voltage_a",
        kind="number",
        platform="sensor",
        scale=1,
        unit=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=MEAS,
        suggested_display_precision=1,
    ),
    DpsDef(
        dp=104,
        key="electric_power",
        kind="number",
        platform="sensor",
        scale=1,
        unit=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        suggested_display_precision=0,
    ),
    DpsDef(
        dp=105,
        key="energy_total",
        kind="number",
        platform="sensor",
        scale=2,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    DpsDef(
        dp=109,
        key="current_b",
        kind="number",
        platform="sensor",
        scale=3,
        unit=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=MEAS,
        suggested_display_precision=2,
    ),
    DpsDef(
        dp=110,
        key="current_c",
        kind="number",
        platform="sensor",
        scale=3,
        unit=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=MEAS,
        suggested_display_precision=2,
    ),
    DpsDef(
        dp=111,
        key="voltage_b",
        kind="number",
        platform="sensor",
        scale=1,
        unit=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=MEAS,
        suggested_display_precision=1,
    ),
    DpsDef(
        dp=112,
        key="voltage_c",
        kind="number",
        platform="sensor",
        scale=1,
        unit=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=MEAS,
        suggested_display_precision=1,
    ),
)

AURORA = Profile(
    id="aurora",
    name="Aurora II",
    model="Aurora II (Tuya)",
    dps=AURORA_DPS,
    features=frozenset(
        {
            "space_heating",
            "dhw",
            "cop",
            "adaptive",
            "building_model",
            "price",
            "power_module",
            "curves",
        }
    ),
    climate=ClimateDef(
        power_dp=1,
        target_dp=4,
        current_dp=21,
        mode=MODE_MODEL,
        preset_key="work_mode",
        compressor_dp=27,
        defrost_dp=33,
        min_temp=5,
        max_temp=75,
        step=1,
    ),
    water_heater=WaterHeaterDef(
        power_dp=1,
        target_dp=101,
        current_dp=38,
        min_temp=35,
        max_temp=75,
        step=1,
        mode=MODE_MODEL,
    ),
    firmware_key="firmware",
    tank_temperature_key="tank_temperature",
    signature_dps=frozenset({2, 21}),
)
