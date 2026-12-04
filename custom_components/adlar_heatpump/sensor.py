"""Sensors of the Adlar heat pump."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, Platform, UnitOfEnergy, UnitOfPower, UnitOfVolume
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import AdlarCoordinator
from .core.energy.hot_water import HotWaterEstimate, estimate_hot_water
from .entity import AdlarDpsEntity, AdlarEntity, dps_definitions, extra_entities
from .profiles import DpsDef
from .smart.const import flatten_options

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors from the device profile."""
    coordinator = entry.runtime_data.coordinator
    profile = coordinator.profile
    entities: list[SensorEntity] = [
        AdlarDpsSensor(coordinator, defn) for defn in dps_definitions(coordinator, Platform.SENSOR)
    ]
    energy_keys = [
        energy.key for energy in profile.interval_energy if coordinator.has_dp(energy.dp)
    ]
    entities.extend(AdlarIntervalEnergySensor(coordinator, key) for key in energy_keys)
    if energy_keys and profile.energy_total_key:
        entities.append(AdlarIntervalEnergySensor(coordinator, profile.energy_total_key))
    entities.extend(
        AdlarIntervalPowerSensor(coordinator, energy.power_key, energy.key)
        for energy in profile.interval_energy
        if energy.power_key and coordinator.has_dp(energy.dp)
    )
    if energy_keys and profile.power_total_key and profile.energy_total_key:
        entities.append(
            AdlarIntervalPowerSensor(coordinator, profile.power_total_key, profile.energy_total_key)
        )
    tank = profile.find(profile.tank_temperature_key or "")
    if tank is not None and coordinator.has_dp(tank.dp) and coordinator.dhw_enabled:
        settings = flatten_options(entry.options)
        entities.extend(
            AdlarHotWaterSensor(coordinator, defn, tank.key, settings) for defn in HOT_WATER
        )
    disinfection = profile.find("disinfection_state")
    if disinfection is not None and coordinator.has_dp(disinfection.dp):
        entities.append(AdlarLastDisinfectionSensor(coordinator))
    async_add_entities([*entities, *extra_entities(entry, Platform.SENSOR, async_add_entities)])


class AdlarDpsSensor(AdlarDpsEntity, SensorEntity):
    """Sensor showing one DPS."""

    def __init__(self, coordinator: AdlarCoordinator, defn: DpsDef) -> None:
        """Initialise from a DPS definition."""
        super().__init__(coordinator, defn)
        self._attr_native_unit_of_measurement = defn.unit
        if defn.device_class is not None:
            self._attr_device_class = SensorDeviceClass(defn.device_class)
        if defn.state_class is not None:
            self._attr_state_class = SensorStateClass(defn.state_class)
        if defn.kind == "enum":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = defn.option_keys
        if defn.suggested_display_precision is not None:
            self._attr_suggested_display_precision = defn.suggested_display_precision

    @property
    def native_value(self) -> Any:
        """Return the decoded DPS value."""
        return self.dps_value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose the raw device code where useful (e.g. fault code)."""
        if not self.defn.expose_raw:
            return None
        return {"code": self.raw}


class AdlarIntervalEnergySensor(AdlarEntity, SensorEntity):
    """Persisted total of an interval-energy DPS (usable in the Energy dashboard)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator: AdlarCoordinator, key: str) -> None:
        """Initialise for an accumulator key (or the combined total key)."""
        super().__init__(coordinator, key)
        self._key = key
        self._attr_translation_key = key

    @property
    def native_value(self) -> float | None:
        """Return the accumulated kWh."""
        return self.coordinator.interval_energy_total(self._key)


class AdlarIntervalPowerSensor(AdlarEntity, SensorEntity):
    """Average power of the latest counted 15-minute energy interval (Fjord DPS 159/160).

    Shows 0 W when no new interval was counted for more than 20 minutes while connected.
    """

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: AdlarCoordinator, key: str, energy_key: str) -> None:
        """Initialise for a power key computed from an accumulator (or the total key)."""
        super().__init__(coordinator, key)
        self._energy_key = energy_key
        self._attr_translation_key = key

    @property
    def native_value(self) -> float | None:
        """Return the average power in W."""
        return self.coordinator.interval_power(self._energy_key)


@dataclass(frozen=True, slots=True, kw_only=True)
class HotWaterSensorDef:
    """One value of the hot water estimate."""

    key: str
    attr: str
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    precision: int


HOT_WATER: tuple[HotWaterSensorDef, ...] = (
    HotWaterSensorDef(
        key="hot_water_available",
        attr="litres",
        unit=UnitOfVolume.LITERS,
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        precision=0,
    ),
    HotWaterSensorDef(key="showers_available", attr="showers", precision=0),
    HotWaterSensorDef(
        key="hot_water_energy_stored",
        attr="stored_kwh",
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        precision=2,
    ),
)

HOT_WATER_SETTINGS = (
    "tank_volume_l",
    "cold_water_temp",
    "shower_temp",
    "shower_flow_lpm",
    "shower_minutes",
)


class AdlarHotWaterSensor(AdlarEntity, SensorEntity):
    """Conservative mixed-tank estimate of the usable hot water (options: hot_water)."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: AdlarCoordinator,
        defn: HotWaterSensorDef,
        tank_key: str,
        settings: dict[str, Any],
    ) -> None:
        """Initialise with the tank temperature key and the hot water options."""
        super().__init__(coordinator, defn.key)
        self._defn = defn
        self._tank_key = tank_key
        self._settings = {key: float(settings[key]) for key in HOT_WATER_SETTINGS}
        self._attr_translation_key = defn.key
        self._attr_native_unit_of_measurement = defn.unit
        self._attr_device_class = defn.device_class
        self._attr_suggested_display_precision = defn.precision
        self._attr_extra_state_attributes = {"model": "mixed_tank", **self._settings}

    def _estimate(self) -> HotWaterEstimate | None:
        tank = self.coordinator.get_value(self._tank_key)
        if isinstance(tank, bool) or not isinstance(tank, (int, float)):
            return None
        s = self._settings
        return estimate_hot_water(
            float(tank),
            s["tank_volume_l"],
            s["cold_water_temp"],
            s["shower_temp"],
            s["shower_flow_lpm"],
            s["shower_minutes"],
        )

    @property
    def native_value(self) -> float | int | None:
        """Return the estimated value."""
        estimate = self._estimate()
        if estimate is None:
            return None
        value: float | int = getattr(estimate, self._defn.attr)
        return value if isinstance(value, int) else round(value, 2)


class AdlarLastDisinfectionSensor(AdlarEntity, RestoreSensor):
    """When the last disinfection (DPS 128 "active") ended; restored after restarts."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "last_disinfection"

    def __init__(self, coordinator: AdlarCoordinator) -> None:
        """Initialise."""
        super().__init__(coordinator, "last_disinfection")
        self._attr_native_value: datetime | None = None
        self._previous: Any = None

    @property
    def available(self) -> bool:
        """A past timestamp stays valid while the heat pump is offline."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last timestamp and remember the current disinfection state."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None and isinstance(
            last.native_value, datetime
        ):
            self._attr_native_value = last.native_value
        self._previous = self.coordinator.get_value("disinfection_state")

    @callback
    def _handle_coordinator_update(self) -> None:
        current = self.coordinator.get_value("disinfection_state")
        if self._previous == "active" and current not in (None, "active", "unknown"):
            self._attr_native_value = dt_util.utcnow()
        if current is not None:
            self._previous = current
        super()._handle_coordinator_update()
