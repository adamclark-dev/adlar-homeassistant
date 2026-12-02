"""Sensors of the Adlar heat pump."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import Platform, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AdlarCoordinator
from .entity import AdlarDpsEntity, AdlarEntity, dps_definitions, extra_entities
from .profiles import DpsDef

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
    async_add_entities([*entities, *extra_entities(entry, Platform.SENSOR)])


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
