"""Water heater entity (domestic hot water).

* Aurora: secondary entity "Hot water". DHW is part of the combined DPS 2 mode;
  operation ``heat_pump`` adds hot water to the mode, ``off`` removes it (keeping space
  heating / cooling; when nothing remains the unit is powered off). Target = DPS 101.
* Fjord / Fjord Pro: main entity. Operation modes eco / auto / boost via DPS 5 and
  ``off`` via DPS 1; away mode = vacation (DPS 126); target = DPS 116 (sent as int).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.water_heater import (
    STATE_HEAT_PUMP,
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.const import (
    ATTR_TEMPERATURE,
    PRECISION_WHOLE,
    STATE_OFF,
    Platform,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import AdlarCoordinator
from .entity import AdlarEntity, async_write_mode, extra_entities, mode_state
from .profiles import WaterHeaterDef
from .profiles.base import parse_bool, scale_number

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 1

WATER_HEATER_KEY = "water_heater"  # unique-id key


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the water heater entity when the profile has one and DHW is used."""
    coordinator = entry.runtime_data.coordinator
    entities: list[Any] = []
    if (heater := coordinator.profile.water_heater) is not None and coordinator.dhw_enabled:
        entities.append(AdlarWaterHeater(coordinator, heater))
    async_add_entities([*entities, *extra_entities(entry, Platform.WATER_HEATER)])


class AdlarWaterHeater(AdlarEntity, WaterHeaterEntity):
    """Domestic hot water."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_WHOLE

    def __init__(self, coordinator: AdlarCoordinator, heater: WaterHeaterDef) -> None:
        """Initialise from the profile water heater definition."""
        super().__init__(coordinator, WATER_HEATER_KEY)
        self._def = heater
        profile = coordinator.profile
        if heater.is_main:
            self._attr_name = None
            self._attr_translation_key = "dhw_heat_pump"
        else:
            self._attr_translation_key = "hot_water"
        self._attr_min_temp = heater.min_temp
        self._attr_max_temp = heater.max_temp
        self._attr_target_temperature_step = heater.step
        self._target_key = profile.writable_for_dp(heater.target_dp).key
        self._power_key = profile.writable_for_dp(heater.power_dp).key
        features = (
            WaterHeaterEntityFeature.TARGET_TEMPERATURE
            | WaterHeaterEntityFeature.OPERATION_MODE
            | WaterHeaterEntityFeature.ON_OFF
        )
        if heater.operation_key is not None:
            self._attr_operation_list = [
                *(opt.key for opt in profile.get(heater.operation_key).options or ()),
                STATE_OFF,
            ]
        else:
            self._attr_operation_list = [STATE_HEAT_PUMP, STATE_OFF]
        if heater.away_dp is not None and coordinator.has_dp(heater.away_dp):
            features |= WaterHeaterEntityFeature.AWAY_MODE
            self._away_key: str | None = profile.writable_for_dp(heater.away_dp).key
        else:
            self._away_key = None
        self._attr_supported_features = features

    def _number(self, dp: int) -> float | None:
        value = scale_number(self.coordinator.get_raw(dp), 0)
        return float(value) if value is not None else None

    @property
    def native_current_temperature(self) -> float | None:
        """Return the tank / water temperature."""
        raw = self.coordinator.get_raw(self._def.current_dp)
        if raw == -1000:
            return None
        return self._number(self._def.current_dp)

    @property
    def native_target_temperature(self) -> float | None:
        """Return the DHW setpoint."""
        return self._number(self._def.target_dp)

    @property
    def current_operation(self) -> str | None:
        """Return the current operation mode."""
        if self._def.mode is not None:
            power, comp = mode_state(self.coordinator, self._def.mode, self._def.power_dp)
            if not power:
                return STATE_OFF
            if comp is None:
                return None
            return STATE_HEAT_PUMP if comp.dhw else STATE_OFF
        if not parse_bool(self.coordinator.get_raw(self._def.power_dp)):
            return STATE_OFF
        if self._def.operation_key is None:
            return None
        value = self.coordinator.get_value(self._def.operation_key)
        return value if isinstance(value, str) and value != "unknown" else None

    @property
    def is_away_mode_on(self) -> bool | None:
        """Return vacation mode."""
        if self._def.away_dp is None:
            return None
        return parse_bool(self.coordinator.get_raw(self._def.away_dp))

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the DHW setpoint (validated, sent as int)."""
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_write_values({self._target_key: temperature})

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        """Set the operation mode."""
        if self._def.mode is not None:
            power, comp = mode_state(self.coordinator, self._def.mode, self._def.power_dp)
            space = comp.space if power and comp is not None else None
            await async_write_mode(
                self.coordinator,
                self._def.mode,
                self._def.power_dp,
                space,
                operation_mode != STATE_OFF,
            )
            return
        if operation_mode == STATE_OFF:
            await self.coordinator.async_write_values({self._power_key: False})
            return
        if self._def.operation_key is None or operation_mode not in (
            self._attr_operation_list or []
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={
                    "key": "operation_mode",
                    "value": operation_mode,
                    "options": ", ".join(self._attr_operation_list or []),
                },
            )
        values: dict[str, Any] = {self._def.operation_key: operation_mode}
        if not parse_bool(self.coordinator.get_raw(self._def.power_dp)):
            values[self._power_key] = True
        await self.coordinator.async_write_values(values)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn hot water on."""
        if self._def.mode is not None:
            await self.async_set_operation_mode(STATE_HEAT_PUMP)
        else:
            await self.coordinator.async_write_values({self._power_key: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn hot water off."""
        await self.async_set_operation_mode(STATE_OFF)

    async def async_turn_away_mode_on(self) -> None:
        """Enable vacation mode."""
        if self._away_key is not None:
            await self.coordinator.async_write_values({self._away_key: True})

    async def async_turn_away_mode_off(self) -> None:
        """Disable vacation mode."""
        if self._away_key is not None:
            await self.coordinator.async_write_values({self._away_key: False})
