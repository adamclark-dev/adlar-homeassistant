"""Entities of the smart features (registered through ``register_entity_provider``).

Values come from :class:`~.manager.SmartManager` (``manager.values`` / ``manager.attrs``),
not from the DPS coordinator; entities re-render when the manager notifies a change.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.button import ButtonEntity
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import (
    MATCH_ALL,
    PERCENTAGE,
    EntityCategory,
    Platform,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import callback
from homeassistant.helpers.entity import Entity

from ..entity import AdlarEntity
from .const import (
    COP_METHOD_STATES,
    COP_TREND_STATES,
    GROUP_ADAPTIVE,
    GROUP_BUILDING,
    GROUP_COP,
    GROUP_COST,
    GROUP_DEFROST,
    GROUP_ENERGY,
    GROUP_FORECAST,
    GROUP_HEAT_PRODUCED,
    GROUP_HOT_WATER_COP,
    GROUP_INDOOR,
    GROUP_INSIGHTS,
    GROUP_LEDGER,
    GROUP_LEDGER_SPLIT,
    GROUP_PRICE,
    GROUP_REPORT,
    GROUP_SYSTEM_COP,
    PRICE_CATEGORY_STATES,
)

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from .manager import SmartManager

# pseudo group: current/next price + category (Aurora: price optimizer on; Fjord: price entity set)
GROUP_PRICE_BASIC = "price_basic"

MEAS = SensorStateClass.MEASUREMENT
DIAG = EntityCategory.DIAGNOSTIC
CURRENCY_PER_KWH = "currency_per_kwh"  # resolved to "<currency>/kWh"
CURRENCY = "currency"  # resolved to hass.config.currency


@dataclass(frozen=True, slots=True, kw_only=True)
class SmartSensorDef:
    """A smart sensor."""

    key: str
    group: str
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    category: EntityCategory | None = None
    precision: int | None = None
    options: tuple[str, ...] | None = None
    enabled_default: bool = True
    unrecorded: bool = False
    # state_class total with last_reset = local midnight (a daily total that resets then)
    daily_reset: bool = False
    # unavailable while the value is None (energy-based COP below 0.1 kWh in its window)
    needs_value: bool = False


SENSORS: tuple[SmartSensorDef, ...] = (
    # energy (external meter) and cost
    SmartSensorDef(
        key="measured_power",
        group=GROUP_ENERGY,
        unit=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        precision=0,
    ),
    SmartSensorDef(
        key="external_energy_total",
        group=GROUP_ENERGY,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        precision=3,
    ),
    SmartSensorDef(
        key="external_energy_daily",
        group=GROUP_ENERGY,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        precision=3,
    ),
    SmartSensorDef(
        key="energy_cost_hourly",
        group=GROUP_COST,
        unit=CURRENCY,
        device_class=SensorDeviceClass.MONETARY,
        precision=2,
    ),
    # monetary allows only state_class total (HA 2026.11 DEVICE_CLASS_STATE_CLASSES); the daily
    # reset is announced with last_reset so it gets long-term statistics (0.10.0)
    SmartSensorDef(
        key="energy_cost_daily",
        group=GROUP_COST,
        unit=CURRENCY,
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        precision=2,
        daily_reset=True,
    ),
    # prices
    SmartSensorDef(
        key="energy_price_current",
        group=GROUP_PRICE_BASIC,
        unit=CURRENCY_PER_KWH,
        state_class=MEAS,
        precision=4,
    ),
    SmartSensorDef(
        key="energy_price_next",
        group=GROUP_PRICE_BASIC,
        unit=CURRENCY_PER_KWH,
        state_class=MEAS,
        precision=4,
    ),
    SmartSensorDef(
        key="energy_price_category",
        group=GROUP_PRICE_BASIC,
        device_class=SensorDeviceClass.ENUM,
        options=PRICE_CATEGORY_STATES,
    ),
    SmartSensorDef(
        key="price_forecast_4h",
        group=GROUP_PRICE,
        unit=CURRENCY_PER_KWH,
        state_class=MEAS,
        precision=4,
    ),
    SmartSensorDef(
        key="price_forecast_24h",
        group=GROUP_PRICE,
        unit=CURRENCY_PER_KWH,
        state_class=MEAS,
        precision=4,
    ),
    SmartSensorDef(
        key="cheapest_block_start",
        group=GROUP_PRICE,
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SmartSensorDef(
        key="price_savings_potential",
        group=GROUP_PRICE,
        unit=CURRENCY,
        device_class=SensorDeviceClass.MONETARY,
        precision=2,
    ),
    # COP
    SmartSensorDef(key="cop", group=GROUP_COP, state_class=MEAS, precision=2),
    SmartSensorDef(
        key="cop_method",
        group=GROUP_COP,
        device_class=SensorDeviceClass.ENUM,
        options=COP_METHOD_STATES,
        category=DIAG,
        unrecorded=True,
    ),
    SmartSensorDef(key="cop_daily", group=GROUP_COP, state_class=MEAS, precision=2),
    SmartSensorDef(key="cop_weekly", group=GROUP_COP, state_class=MEAS, precision=2),
    SmartSensorDef(key="cop_monthly", group=GROUP_COP, state_class=MEAS, precision=2),
    SmartSensorDef(
        key="cop_trend",
        group=GROUP_COP,
        device_class=SensorDeviceClass.ENUM,
        options=COP_TREND_STATES,
    ),
    SmartSensorDef(key="scop", group=GROUP_COP, state_class=MEAS, precision=1),
    SmartSensorDef(key="scop_quality", group=GROUP_COP, category=DIAG),
    # building model
    SmartSensorDef(
        key="building_thermal_mass",
        group=GROUP_BUILDING,
        unit="kWh/°C",
        state_class=MEAS,
        precision=1,
    ),
    SmartSensorDef(
        key="building_heat_loss",
        group=GROUP_BUILDING,
        unit="kW/°C",
        state_class=MEAS,
        precision=3,
    ),
    SmartSensorDef(
        key="building_time_constant",
        group=GROUP_BUILDING,
        unit=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=MEAS,
        precision=1,
    ),
    SmartSensorDef(key="building_solar_gain", group=GROUP_BUILDING, state_class=MEAS, precision=3),
    SmartSensorDef(
        key="building_internal_gains",
        group=GROUP_BUILDING,
        unit=UnitOfPower.KILO_WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        precision=2,
    ),
    SmartSensorDef(
        key="building_emitter_delay",
        group=GROUP_BUILDING,
        unit=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=MEAS,
        precision=0,
    ),
    SmartSensorDef(
        key="building_confidence",
        group=GROUP_BUILDING,
        unit=PERCENTAGE,
        state_class=MEAS,
        precision=0,
    ),
    SmartSensorDef(
        key="building_model_diagnostics",
        group=GROUP_BUILDING,
        category=DIAG,
        unrecorded=True,
    ),
    # insights
    SmartSensorDef(key="building_insight_insulation", group=GROUP_INSIGHTS),
    SmartSensorDef(key="building_insight_preheating", group=GROUP_INSIGHTS),
    SmartSensorDef(key="building_insight_thermal_storage", group=GROUP_INSIGHTS),
    SmartSensorDef(key="building_insight_profile", group=GROUP_INSIGHTS),
    SmartSensorDef(
        key="building_insights_diagnostics",
        group=GROUP_INSIGHTS,
        category=DIAG,
        unrecorded=True,
    ),
    # weather forecast
    SmartSensorDef(key="forecast_advice", group=GROUP_FORECAST),
    SmartSensorDef(
        key="optimal_delay",
        group=GROUP_FORECAST,
        unit=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        precision=0,
    ),
    SmartSensorDef(
        key="forecast_cop_correction",
        group=GROUP_FORECAST,
        unit=PERCENTAGE,
        state_class=MEAS,
        precision=1,
    ),
    # adaptive control
    SmartSensorDef(
        key="adaptive_diagnostics",
        group=GROUP_ADAPTIVE,
        category=DIAG,
        unrecorded=True,
    ),
    SmartSensorDef(
        key="adaptive_simulated_target",
        group=GROUP_ADAPTIVE,
        unit=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=MEAS,
        precision=1,
    ),
    SmartSensorDef(
        key="recommended_setpoint",
        group=GROUP_ADAPTIVE,
        unit=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=MEAS,
        precision=0,
    ),
    SmartSensorDef(
        key="indoor_temperature",
        group=GROUP_INDOOR,
        unit=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=MEAS,
        precision=1,
    ),
    # performance report and defrost statistics
    SmartSensorDef(
        key="performance_score",
        group=GROUP_REPORT,
        state_class=MEAS,
        precision=0,
        unrecorded=True,
    ),
    SmartSensorDef(key="defrost_count_24h", group=GROUP_DEFROST, state_class=MEAS, precision=0),
    SmartSensorDef(
        key="defrost_minutes_24h",
        group=GROUP_DEFROST,
        unit=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=MEAS,
        precision=1,
    ),
    # hot water COP estimate per heating cycle (Fjord)
    SmartSensorDef(
        key="hot_water_cop_last_cycle", group=GROUP_HOT_WATER_COP, state_class=MEAS, precision=2
    ),
    SmartSensorDef(
        key="hot_water_cop_7d", group=GROUP_HOT_WATER_COP, state_class=MEAS, precision=2
    ),
    SmartSensorDef(
        key="hot_water_heat_delivered",
        group=GROUP_HOT_WATER_COP,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        precision=2,
    ),
    # energy-based COP of the ledger (0.11.0): Σheat ÷ Σelectricity incl. standby and defrost
    *(
        SmartSensorDef(key=key, group=group, state_class=MEAS, precision=2, needs_value=True)
        for key, group in (
            ("cop_24h", GROUP_LEDGER),
            ("cop_7d", GROUP_LEDGER),
            ("cop_30d", GROUP_LEDGER),
            ("space_heating_cop_7d", GROUP_LEDGER_SPLIT),
            ("dhw_cop_7d", GROUP_LEDGER_SPLIT),
            ("system_cop_24h", GROUP_SYSTEM_COP),
            ("system_cop_7d", GROUP_SYSTEM_COP),
            ("system_cop_30d", GROUP_SYSTEM_COP),
        )
    ),
    SmartSensorDef(
        key="heat_produced",
        group=GROUP_HEAT_PRODUCED,
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        precision=2,
    ),
)


def active_groups(manager: SmartManager) -> set[str]:
    """Return groups of this entry plus the pseudo price group."""
    groups = set(manager.groups)
    if (manager.full and GROUP_PRICE in groups) or (
        not manager.full and manager.sources.price_entity
    ):
        groups.add(GROUP_PRICE_BASIC)
    return groups


class SmartEntity(AdlarEntity):
    """Base of the smart entities: always available, updated by the manager."""

    def __init__(self, manager: SmartManager, key: str) -> None:
        """Initialise (unique_id = <device id>_<key>, translation_key = key)."""
        super().__init__(manager.coordinator, key)
        self.manager = manager
        self.key = key
        self._attr_translation_key = key
        self._last_written: Any = None

    @property
    def available(self) -> bool:
        """Derived values stay available while the heat pump is offline."""
        return True

    async def async_added_to_hass(self) -> None:
        """Subscribe to manager updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.async_add_listener(self._handle_manager_update))

    @callback
    def _handle_coordinator_update(self) -> None:
        """DPS updates do not change smart values directly."""

    def _snapshot(self) -> Any:
        return None

    @callback
    def _handle_manager_update(self) -> None:
        snapshot = self._snapshot()
        if snapshot == self._last_written:
            return
        self._last_written = snapshot
        self.async_write_ha_state()


class SmartSensor(SmartEntity, SensorEntity):
    """Sensor showing one manager value."""

    def __init__(self, manager: SmartManager, defn: SmartSensorDef) -> None:
        """Initialise from a definition."""
        super().__init__(manager, defn.key)
        currency = manager.hass.config.currency
        unit = defn.unit
        if unit == CURRENCY:
            unit = currency
        elif unit == CURRENCY_PER_KWH:
            unit = f"{currency}/{UnitOfEnergy.KILO_WATT_HOUR}"
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = defn.device_class
        self._attr_state_class = defn.state_class
        self._attr_entity_category = defn.category
        self._attr_entity_registry_enabled_default = defn.enabled_default
        if defn.precision is not None:
            self._attr_suggested_display_precision = defn.precision
        if defn.options is not None:
            self._attr_options = list(defn.options)
        if defn.unrecorded:
            self._unrecorded_attributes = frozenset({MATCH_ALL})
        self._daily_reset = defn.daily_reset
        self._needs_value = defn.needs_value

    @property
    def available(self) -> bool:
        """Always available, except COP figures without enough energy in their window."""
        return not self._needs_value or self.manager.values.get(self.key) is not None

    @property
    def last_reset(self) -> datetime | None:
        """Start of today's daily total (state_class total): set when the daily reset ran."""
        return self.manager.daily_reset_at if self._daily_reset else None

    @property
    def native_value(self) -> Any:
        """Return the manager value."""
        value = self.manager.values.get(self.key)
        if self.device_class == SensorDeviceClass.ENUM and value not in (self.options or []):
            return None
        if isinstance(value, str) and len(value) > 255:
            return value[:252] + "..."
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Details (e.g. diagnostics JSON) kept out of the state."""
        return self.manager.attrs.get(self.key)

    def _snapshot(self) -> Any:
        return (self.available, self.native_value, repr(self.extra_state_attributes))


class CheapHoursBinarySensor(SmartEntity, BinarySensorEntity):
    """On during the N cheapest hours of the local day (price entity configured)."""

    def __init__(self, manager: SmartManager) -> None:
        """Initialise."""
        super().__init__(manager, "cheap_hours")

    @property
    def is_on(self) -> bool | None:
        """Return whether the current hour is one of today's cheap hours."""
        value = self.manager.values.get("cheap_hours")
        return None if value is None else bool(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Selected hours of today / tomorrow and the next start."""
        return self.manager.attrs.get("cheap_hours")

    def _snapshot(self) -> Any:
        return (self.is_on, repr(self.extra_state_attributes))


class DesiredIndoorNumber(SmartEntity, NumberEntity):
    """Desired indoor temperature for adaptive control (Homey target_temperature.indoor)."""

    _attr_native_min_value = 15
    _attr_native_max_value = 25
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX

    def __init__(self, manager: SmartManager) -> None:
        """Initialise."""
        super().__init__(manager, "desired_indoor_temperature")

    @property
    def native_value(self) -> float:
        """Return the desired indoor temperature."""
        return self.manager.desired_indoor

    async def async_set_native_value(self, value: float) -> None:
        """Set the desired indoor temperature (persisted by the manager)."""
        self.manager.set_desired_indoor(value)

    def _snapshot(self) -> Any:
        return self.native_value


class AdaptiveControlSwitch(SmartEntity, SwitchEntity):
    """Adaptive control on/off (mirrors the ``adaptive_control_enabled`` option)."""

    def __init__(self, manager: SmartManager) -> None:
        """Initialise."""
        super().__init__(manager, "adaptive_control")

    @property
    def is_on(self) -> bool:
        """Return whether adaptive control runs."""
        return self.manager.adaptive_enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start adaptive control (raises when no indoor temperature / setpoint yet)."""
        await self.manager.async_set_adaptive_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop adaptive control."""
        await self.manager.async_set_adaptive_enabled(False)

    def _snapshot(self) -> Any:
        return self.is_on


class ApplySetpointSwitch(SmartEntity, SwitchEntity):
    """Write the adaptive recommendation to the heat pump setpoint (opt-in)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: SmartManager) -> None:
        """Initialise."""
        super().__init__(manager, "apply_adaptive_setpoint")

    @property
    def is_on(self) -> bool:
        """Return whether recommendations are applied."""
        return self.manager.apply_setpoint

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Apply recommendations from the next cycle on."""
        self.manager.set_apply_setpoint(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Only recommend (simulate)."""
        self.manager.set_apply_setpoint(False)

    def _snapshot(self) -> Any:
        return self.is_on


class SmartButton(SmartEntity, ButtonEntity):
    """A reset action (formerly a Homey checkbox setting)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: SmartManager, key: str, action: Callable[[], None]) -> None:
        """Initialise with the action to run."""
        super().__init__(manager, key)
        self._action = action

    async def async_press(self) -> None:
        """Run the reset."""
        self._action()


def _sensors(manager: SmartManager) -> list[Entity]:
    groups = active_groups(manager)
    return [SmartSensor(manager, defn) for defn in SENSORS if defn.group in groups]


def _binary_sensors(manager: SmartManager) -> list[Entity]:
    return [CheapHoursBinarySensor(manager)] if manager.sources.price_entity else []


def _numbers(manager: SmartManager) -> list[Entity]:
    return [DesiredIndoorNumber(manager)] if manager.full else []


def _switches(manager: SmartManager) -> list[Entity]:
    if not manager.full:
        return []
    return [AdaptiveControlSwitch(manager), ApplySetpointSwitch(manager)]


def _buttons(manager: SmartManager) -> list[Entity]:
    entities: list[Entity] = [
        SmartButton(
            manager,
            "reset_external_energy_total",
            lambda: manager.reset_external_energy(total=True),
        ),
        SmartButton(
            manager,
            "reset_external_energy_daily",
            lambda: manager.reset_external_energy(total=False),
        ),
    ]
    if manager.sampler is not None:
        entities.append(SmartButton(manager, "reset_building_model", manager.reset_building_model))
    return entities


def entity_providers(
    manager: SmartManager,
) -> Iterable[tuple[Platform, Callable[[AdlarConfigEntry], Iterable[Entity]]]]:
    """(platform, provider) pairs to register on the runtime data."""
    return (
        (Platform.SENSOR, lambda _entry: _sensors(manager)),
        (Platform.BINARY_SENSOR, lambda _entry: _binary_sensors(manager)),
        (Platform.NUMBER, lambda _entry: _numbers(manager)),
        (Platform.SWITCH, lambda _entry: _switches(manager)),
        (Platform.BUTTON, lambda _entry: _buttons(manager)),
    )
