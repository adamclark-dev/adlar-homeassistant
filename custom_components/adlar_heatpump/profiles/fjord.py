"""Adlar Fjord DHW cylinder heat pumps (generic Tuya DHW controller schema).

One schema shared by two profiles:

* ``fjord_pro`` - Adlar Fjord Pro (Tuya product f18e1s), verified;
* ``fjord`` - plain Fjord I/II, same controller family, experimental.

Source: the Tuya thing model of f18e1s (identical to Energie Aquapura 000004bw48) and
Korkuttum/tuya_heat_pump models/f18e1s.py. Notes:

* DPS 116 (p01) is the real compressor setpoint; DPS 4 (temp_set) is NOT and is never
  exposed. Setpoints MUST be sent as int (a float made the display show 52 as 520).
* DPS 124 (reset parameters), 161-164 and 166-168 (unknown meaning) are never exposed.
* Probes 106-108 report -1000 when not connected (decoded as unavailable).
* Only DPS present in the first status reply get entities (``only_present_dps``).
* DPS 159/160 are per-15-minute energy deltas, accumulated by the coordinator.
* DPS 155 is the controller's error *log* (last fault), not a live problem state: live
  problems are the compressor protection states of DPS 114 (Fjord Pro Technical Manual,
  chapter 15).
"""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfTemperature, UnitOfTime

from .base import DpsDef, EnumOption, IntervalEnergyDef, Profile, WaterHeaterDef

C = UnitOfTemperature.CELSIUS
NOT_CONNECTED = (-1000,)


def _enum(*raw_values: str) -> tuple[EnumOption, ...]:
    return tuple(EnumOption(raw.lower(), (raw,)) for raw in raw_values)


WORK_MODE_OPTIONS = _enum("Eco", "Auto", "Boost")  # "NA" decodes as unknown (None)

# DPS 114 values in which the compressor stopped to protect itself (live problem)
COMPRESSOR_PROTECTION_STATES = ("lp", "hp", "temp")
FAULT_NONE = "ERR_NONE"

FAULT_CODES = (
    "ERR_NONE",
    *(f"ERR_0{i}_S{i}" for i in range(1, 7)),
    *(f"ERR_1{i}_S{i}" for i in range(1, 7)),
    "ERR_20_TA",
    "ERR_21_DF",
    "ERR_22_LT",
    "ERR_23_LP",
    "ERR_24_HP",
    "ERR_25_FS",
    "ERR_30_FLUX",
    "ERR_31_TEMPB",
    "ERR_40_LAT",
    "ERR_41_DEF",
    "ERR_42_PV",
)


def _temp(dp: int, key: str, *, probe: bool = False) -> DpsDef:
    return DpsDef(
        dp=dp,
        key=key,
        kind="number",
        platform="sensor",
        unit=C,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category="diagnostic" if probe else None,
        enabled_default=not probe,
        unavailable_values=NOT_CONNECTED,
        suggested_display_precision=0,
    )


def _number(
    dp: int, key: str, lo: float, hi: float, *, enabled: bool = True, unit: str | None = C
) -> DpsDef:
    return DpsDef(
        dp=dp,
        key=key,
        kind="number",
        platform="number",
        writable=True,
        min_value=lo,
        max_value=hi,
        step=1,
        write_int=True,
        unit=unit,
        entity_category="config",
        enabled_default=enabled,
    )


def _switch(dp: int, key: str, *, config: bool = True, enabled: bool = True) -> DpsDef:
    return DpsDef(
        dp=dp,
        key=key,
        kind="bool",
        platform="switch",
        writable=True,
        entity_category="config" if config else None,
        enabled_default=enabled,
    )


def _enum_sensor(
    dp: int,
    key: str,
    options: tuple[EnumOption, ...],
    *,
    diagnostic: bool = False,
    translation_key: str | None = None,
) -> DpsDef:
    # diagnostic enums are hidden by default
    return DpsDef(
        dp=dp,
        key=key,
        kind="enum",
        platform="sensor",
        device_class=SensorDeviceClass.ENUM,
        options=options,
        unknown_option="unknown",
        entity_category="diagnostic" if diagnostic else None,
        enabled_default=not diagnostic,
        translation_key=translation_key,
    )


def _interval(dp: int, key: str) -> DpsDef:
    return DpsDef(
        dp=dp,
        key=key,
        kind="number",
        platform="sensor",
        scale=3,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        entity_category="diagnostic",
        enabled_default=False,
        suggested_display_precision=3,
    )


FJORD_DPS: tuple[DpsDef, ...] = (
    # main entity (water_heater) datapoints
    DpsDef(dp=1, key="power", kind="bool", writable=True),
    DpsDef(dp=5, key="work_mode", kind="enum", writable=True, options=WORK_MODE_OPTIONS),
    DpsDef(
        dp=116,
        key="compressor_setpoint",
        kind="number",
        writable=True,
        min_value=10,
        max_value=63,
        step=1,
        write_int=True,
        unit=C,
    ),
    # temperatures
    _temp(105, "water_temperature"),
    _temp(106, "probe_2_temperature", probe=True),
    _temp(107, "probe_3_temperature", probe=True),
    _temp(108, "probe_4_temperature", probe=True),
    # switches
    _switch(111, "heat_pump_enabled"),
    _switch(112, "electric_heater_enabled"),
    _switch(126, "vacation", config=False),
    # raw disinfection switch (hidden; the start_disinfection button is the user control)
    _switch(129, "disinfection", enabled=False),
    DpsDef(
        dp=129,
        key="start_disinfection",
        kind="bool",
        platform="button",
        writable=True,
        press_value=True,
    ),
    # binary sensors
    DpsDef(dp=113, key="pv_input", kind="bool", platform="binary_sensor"),
    DpsDef(
        dp=114,
        key="compressor_running",
        kind="enum",
        platform="binary_sensor",
        device_class=BinarySensorDeviceClass.RUNNING,
        on_values=("active",),
    ),
    DpsDef(dp=114, key="defrost", kind="enum", platform="binary_sensor", on_values=("df",)),
    DpsDef(
        dp=115,
        key="heater_running",
        kind="enum",
        platform="binary_sensor",
        device_class=BinarySensorDeviceClass.RUNNING,
        # "ma" is reported while the electric heater is heating (observed on a real unit);
        # "tc" / "ta" are the backup modes (long heat pump run / tank too cold).
        on_values=("active", "ma", "tc", "ta"),
    ),
    DpsDef(
        dp=114,
        key="fault_active",
        kind="enum",
        platform="binary_sensor",
        device_class=BinarySensorDeviceClass.PROBLEM,
        on_values=COMPRESSOR_PROTECTION_STATES,
    ),
    # enum sensors
    _enum_sensor(
        114,
        "compressor_state",
        _enum("disabled", "enabled", "timer", "active", "lp", "hp", "temp", "lat", "df"),
    ),
    _enum_sensor(
        115, "heater_state", _enum("disabled", "enabled", "timer", "active", "tc", "ma", "ta")
    ),
    _enum_sensor(128, "disinfection_state", _enum("disabled", "enabled", "active")),
    _enum_sensor(
        139,
        "aux_state",
        _enum("disabled", "enabled", "timer", "active", "error"),
        diagnostic=True,
    ),
    _enum_sensor(155, "fault", _enum(*FAULT_CODES), translation_key="last_fault"),
    _enum_sensor(156, "heat_pump_state", _enum("disabled", "enable", "active"), diagnostic=True),
    _enum_sensor(157, "cp_state", _enum("disabled", "enabled", "active", "none"), diagnostic=True),
    _enum_sensor(
        165, "fan_state", _enum("disabled", "enabled", "loading", "active"), diagnostic=True
    ),
    # numbers (config)
    _number(117, "compressor_differential", 2, 20, enabled=False),
    _number(118, "heater_setpoint", 1, 75),
    _number(119, "heater_differential", 2, 20, enabled=False),
    _number(120, "pv_compressor_setpoint", 1, 63, enabled=False),
    _number(121, "pv_compressor_differential", 2, 20, enabled=False),
    _number(122, "pv_heater_setpoint", 1, 75, enabled=False),
    _number(123, "pv_heater_differential", 2, 20, enabled=False),
    _number(158, "vacation_days", 2, 99, unit=UnitOfTime.DAYS),
    # energy (per-15-minute deltas; totals are accumulated by the coordinator)
    _interval(159, "heater_energy_interval"),
    _interval(160, "compressor_energy_interval"),
)

_WATER_HEATER = WaterHeaterDef(
    power_dp=1,
    target_dp=116,
    current_dp=105,
    min_temp=10,
    max_temp=63,
    step=1,
    operation_key="work_mode",
    away_dp=126,
    is_main=True,
)

_INTERVAL_ENERGY = (
    IntervalEnergyDef(dp=159, key="heater_energy", scale=3, power_key="heater_power"),
    IntervalEnergyDef(dp=160, key="compressor_energy", scale=3, power_key="compressor_power"),
)

FJORD_PRO = Profile(
    id="fjord_pro",
    name="Fjord Pro",
    model="Fjord Pro (Tuya f18e1s)",
    dps=FJORD_DPS,
    features=frozenset({"dhw", "energy"}),
    water_heater=_WATER_HEATER,
    interval_energy=_INTERVAL_ENERGY,
    energy_total_key="energy_total",
    power_total_key="total_power",
    tank_temperature_key="water_temperature",
    signature_dps=frozenset({116, 155}),
    only_present_dps=True,
    default_protocol="3.5",
)

FJORD = Profile(
    id="fjord",
    name="Fjord",
    model="Fjord (Tuya DHW controller)",
    dps=FJORD_DPS,
    features=frozenset({"dhw", "energy"}),
    water_heater=_WATER_HEATER,
    interval_energy=_INTERVAL_ENERGY,
    energy_total_key="energy_total",
    power_total_key="total_power",
    tank_temperature_key="water_temperature",
    signature_dps=frozenset({116, 155}),
    only_present_dps=True,
    default_protocol="3.5",
    experimental=True,
)
