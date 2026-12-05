"""Entities of the heating hub.

House entities (on the heat pump device): the *Heating hub* and *Holiday mode* switches, the
heat demand, demand room and flow adjustment sensors and (with presence entities configured)
the *Someone home* binary sensor. Per room (a device per room, via the heat pump): a
climate entity, *Calling for heat* and *Window open* binary sensors, a *Valve* sensor and a
diagnostic *Heat-up rate* sensor (learned °C/h, 0.8.0). 0.10.0: diagnostic *Compressor starts
(24 h)* house sensor (median run / off time and the cycle guard as attributes).
Rooms created later are added through the platforms' remembered ``async_add_entities``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import (
    ATTR_TEMPERATURE,
    PERCENTAGE,
    PRECISION_TENTHS,
    EntityCategory,
    Platform,
    UnitOfTemperature,
)
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from ..const import DOMAIN, MANUFACTURER
from ..core.hub.model import ROOM_TEMP_MAX, ROOM_TEMP_MIN, Room
from .const import (
    COMPRESSOR_STARTS_KEY,
    HOLIDAY_KEY,
    SOMEONE_HOME_KEY,
    room_device_identifier,
    room_unique_id,
)
from .manager import iso_from_ms

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from .manager import HubManager

PRESETS = ["comfort", "eco", "boost"]
RATE_UNIT = "°C/h"


class HubEntity(Entity):
    """Base: values come from the hub manager; re-rendered when the hub notifies."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: HubManager, unique_id: str, translation_key: str) -> None:
        """Initialise."""
        self.hub = hub
        self._attr_unique_id = unique_id
        self._attr_translation_key = translation_key
        self._last_written: Any = None

    async def async_added_to_hass(self) -> None:
        """Subscribe to hub updates."""
        self.async_on_remove(self.hub.async_add_listener(self._handle_hub_update))

    def _snapshot(self) -> Any:
        return None

    @callback
    def _handle_hub_update(self) -> None:
        snapshot = (self.available, self._snapshot())
        if snapshot == self._last_written:
            return
        self._last_written = snapshot
        self.async_write_ha_state()


# ------------------------------------------------------------------ house entities


class HouseEntity(HubEntity):
    """House entity on the heat pump device."""

    def __init__(self, hub: HubManager, key: str) -> None:
        """Initialise (unique id = <device id>_<key>)."""
        super().__init__(hub, f"{hub.device_id}_{key}", key)
        self._attr_device_info = hub.coordinator.device_info


class HeatingHubSwitch(HouseEntity, SwitchEntity):
    """Master switch of the heating hub."""

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, "heating_hub")

    @property
    def is_on(self) -> bool:
        """Hub enabled."""
        return self.hub.config.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the hub."""
        await self.hub.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the hub."""
        await self.hub.async_set_enabled(False)

    def _snapshot(self) -> Any:
        return self.is_on


class HolidaySwitch(HouseEntity, SwitchEntity):
    """House holiday mode (on = indefinite; an end time is set from the panel / action)."""

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, HOLIDAY_KEY)

    @property
    def is_on(self) -> bool:
        """Holiday mode on."""
        return self.hub.config.holiday.enabled

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """End of the holiday (None = indefinite)."""
        return {"until": self.hub.config.holiday.to_dict()["until"]}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Holiday mode on, indefinitely."""
        await self.hub.async_set_holiday(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Holiday mode off."""
        await self.hub.async_set_holiday(False)

    def _snapshot(self) -> Any:
        return (self.is_on, repr(self.extra_state_attributes))


class SomeoneHomeSensor(HouseEntity, BinarySensorEntity):
    """Presence: someone is home (after the away delay; only with presence entities)."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, SOMEONE_HOME_KEY)
        hub.presence_entity_created()

    @property
    def is_on(self) -> bool:
        """Someone home."""
        return self.hub.house_home

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """When everyone left (while away)."""
        return {"away_since": iso_from_ms(self.hub.presence.away_since_ms)}

    def _snapshot(self) -> Any:
        return (self.is_on, repr(self.extra_state_attributes))


class HeatDemandSensor(HouseEntity, SensorEntity):
    """House heat demand (%)."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, "hub_heat_demand")

    @property
    def native_value(self) -> int:
        """Demand 0-100 %."""
        return self.hub.demand.demand_pct

    def _snapshot(self) -> Any:
        return self.native_value


class DemandRoomSensor(HouseEntity, SensorEntity):
    """Room with the highest heat need."""

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, "hub_demand_room")

    @property
    def native_value(self) -> str | None:
        """Room name."""
        room_id = self.hub.demand.demand_room_id
        room = self.hub.room(room_id) if room_id else None
        return room.name if room is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Room id."""
        return {"room_id": self.hub.demand.demand_room_id}

    def _snapshot(self) -> Any:
        return (self.native_value, self.hub.demand.demand_room_id)


class FlowAdjustmentSensor(HouseEntity, SensorEntity):
    """Valve-led flow temperature adjustment (°C, a temperature difference)."""

    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, "hub_flow_adjustment")

    @property
    def native_value(self) -> float:
        """Adjustment in °C."""
        return self.hub.flow.adjustment_c

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Reason and next control step."""
        return {
            "reason": self.hub.flow_reason,
            "next_step_at": iso_from_ms(self.hub.flow.next_step_at(self.hub.settings))
            if self.hub.flow_active
            else None,
        }

    def _snapshot(self) -> Any:
        return (self.native_value, repr(self.extra_state_attributes))


class CompressorStartsSensor(HouseEntity, SensorEntity):
    """Compressor starts in the last 24 hours (diagnostic)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hub: HubManager) -> None:
        """Initialise."""
        super().__init__(hub, COMPRESSOR_STARTS_KEY)

    @property
    def native_value(self) -> int:
        """Starts in the last 24 h."""
        return int(self.hub.cycling_status()["starts_24h"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Starts in the last 2 h, median run / off time (last 10 runs) and the cycle guard."""
        status = self.hub.cycling_status()
        return {
            key: status[key]
            for key in (
                "starts_2h",
                "median_run_min",
                "median_off_min",
                "guard_active",
                "guard_until",
            )
        }

    def _snapshot(self) -> Any:
        return (self.native_value, repr(self.extra_state_attributes))


# ------------------------------------------------------------------ room entities


class RoomEntity(HubEntity):
    """Entity of one room (own device, via the heat pump)."""

    def __init__(self, hub: HubManager, room: Room, kind: str, translation_key: str) -> None:
        """Initialise."""
        super().__init__(hub, room_unique_id(hub.device_id, room.id, kind), translation_key)
        self.room_id = room.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, room_device_identifier(hub.device_id, room.id))},
            manufacturer=MANUFACTURER,
            model="Heating hub room",
            name=room.name,
            via_device_id=hub.heat_pump_device_registry_id(),
        )

    @property
    def room(self) -> Room | None:
        """The configured room (None after deletion)."""
        return self.hub.room(self.room_id)

    @property
    def available(self) -> bool:
        """Available while the room exists."""
        return self.room is not None


class RoomClimate(RoomEntity, ClimateEntity):
    """Room thermostat.

    HVAC modes: ``auto`` (follow the schedule), ``heat`` (manual comfort / eco by preset),
    ``off``. Presets comfort / eco / boost (in auto the preset shows the scheduled mode; picking
    comfort / eco switches to manual). Setting a temperature creates an override with the
    settings' default duration. Away / holiday / override show in ``effective_mode``.
    """

    _attr_name = None
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]  # noqa: RUF012
    _attr_preset_modes = PRESETS
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_TENTHS
    _attr_target_temperature_step = 0.5
    _attr_min_temp = ROOM_TEMP_MIN
    _attr_max_temp = ROOM_TEMP_MAX
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, hub: HubManager, room: Room) -> None:
        """Initialise."""
        super().__init__(hub, room, "climate", "hub_room")

    @property
    def native_current_temperature(self) -> float | None:
        """Room temperature."""
        state = self.hub.room_state(self.room_id)
        return state.temperature if state else None

    @property
    def native_target_temperature(self) -> float | None:
        """Effective target (None when off)."""
        room = self.room
        if room is None or room.mode == "off":
            return None
        state = self.hub.room_state(self.room_id)
        if state is not None and state.target is not None:
            return state.target
        return room.eco_temp if room.mode == "eco" else room.comfort_temp

    @property
    def hvac_mode(self) -> HVACMode | None:
        """Auto (schedule), heat (manual) or off."""
        room = self.room
        if room is None:
            return None
        if room.mode == "off":
            return HVACMode.OFF
        return HVACMode.AUTO if room.mode == "auto" else HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        """Heating while calling for heat."""
        state = self.hub.room_state(self.room_id)
        if state is None:
            return None
        if state.target is None:
            return HVACAction.OFF
        return HVACAction.HEATING if state.calling else HVACAction.IDLE

    @property
    def preset_mode(self) -> str | None:
        """Boost, comfort or eco."""
        room = self.room
        if room is None or room.mode == "off":
            return None
        if self.hub.boost_active(self.room_id):
            return "boost"
        if room.mode == "auto":
            rt = self.hub.rooms_rt.get(self.room_id)
            return rt.scheduled if rt is not None and rt.scheduled else "eco"
        return room.mode

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Effective mode, window, valve, calling, next schedule change, override end."""
        state = self.hub.room_state(self.room_id)
        rt = self.hub.rooms_rt.get(self.room_id)
        change = rt.next_change if rt else None
        override = rt.override if rt else None
        return {
            "effective_mode": state.effective_mode if state else None,
            "calling_for_heat": state.calling if state else None,
            "valve_pct": state.valve_pct if state else None,
            "boost_until": iso_from_ms(rt.boost_until_ms) if rt else None,
            "next_change": iso_from_ms(change[0]) if change else None,
            "next_change_mode": change[1] if change else None,
            "override_until": iso_from_ms(override.until_ms) if override else None,
            "preheat_active": rt.preheat.active if rt else False,
        }

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Override the target (settings' default duration); optionally set the HVAC mode."""
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(HVACMode(hvac_mode))
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.hub.async_set_override(self.room_id, target=float(temperature))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Off, auto (schedule) or heat (the last manual comfort / eco mode)."""
        room = self.room
        if room is None:
            return
        rt = self.hub.runtime(self.room_id)
        if hvac_mode == HVACMode.OFF:
            target = "off"
        elif hvac_mode == HVACMode.AUTO:
            target = "auto"
        else:
            target = room.mode if room.mode in ("comfort", "eco") else rt.last_manual_mode
        if target != room.mode:
            await self.hub.async_set_mode(self.room_id, target)

    async def async_turn_on(self) -> None:
        """Back to the last mode other than off."""
        room = self.room
        if room is not None and room.mode == "off":
            await self.hub.async_set_mode(self.room_id, self.hub.runtime(self.room_id).last_on_mode)

    async def async_turn_off(self) -> None:
        """Off."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Boost (setting's duration) or comfort / eco (cancels a boost)."""
        if preset_mode == "boost":
            room = self.room
            if room is not None and room.mode == "off":
                await self.hub.async_set_mode(self.room_id, "comfort")
            await self.hub.async_set_boost(self.room_id, None)
        else:
            await self.hub.async_set_mode(self.room_id, preset_mode)

    def _snapshot(self) -> Any:
        return (
            self.native_current_temperature,
            self.native_target_temperature,
            self.hvac_mode,
            self.hvac_action,
            self.preset_mode,
            repr(self.extra_state_attributes),
        )


class CallingForHeatSensor(RoomEntity, BinarySensorEntity):
    """The room calls for heat."""

    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, hub: HubManager, room: Room) -> None:
        """Initialise."""
        super().__init__(hub, room, "calling", "hub_calling_for_heat")

    @property
    def is_on(self) -> bool | None:
        """Calling."""
        state = self.hub.room_state(self.room_id)
        return state.calling if state else None

    def _snapshot(self) -> Any:
        return self.is_on


class WindowOpenSensor(RoomEntity, BinarySensorEntity):
    """A window of the room is open (after the open delay)."""

    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, hub: HubManager, room: Room) -> None:
        """Initialise."""
        super().__init__(hub, room, "window", "hub_window_open")

    @property
    def is_on(self) -> bool | None:
        """Window open."""
        rt = self.hub.rooms_rt.get(self.room_id)
        return rt.window.effective if rt else None

    def _snapshot(self) -> Any:
        return self.is_on


class ValveSensor(RoomEntity, SensorEntity):
    """Most-open TRV valve of the room (%), when the TRVs report it."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, hub: HubManager, room: Room) -> None:
        """Initialise."""
        super().__init__(hub, room, "valve", "hub_valve")

    @property
    def native_value(self) -> float | None:
        """Valve opening."""
        state = self.hub.room_state(self.room_id)
        return state.valve_pct if state else None

    def _snapshot(self) -> Any:
        return self.native_value


class HeatUpRateSensor(RoomEntity, SensorEntity):
    """Learned heat-up rate of the room (°C/h at the current indoor - outdoor difference)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = RATE_UNIT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, hub: HubManager, room: Room) -> None:
        """Initialise."""
        super().__init__(hub, room, "rate", "hub_heat_up_rate")

    @property
    def native_value(self) -> float | None:
        """Rate in °C/h."""
        rt = self.hub.rooms_rt.get(self.room_id)
        return self.hub.rate_estimate(rt).rate_c_per_h if rt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Sample count and confidence (low / medium / high)."""
        rt = self.hub.rooms_rt.get(self.room_id)
        estimate = self.hub.rate_estimate(rt) if rt else None
        return {
            "samples": estimate.samples if estimate else 0,
            "confidence": estimate.confidence if estimate else None,
        }

    def _snapshot(self) -> Any:
        return (self.native_value, repr(self.extra_state_attributes))


# ------------------------------------------------------------------ providers


def room_entities(hub: HubManager, room: Room, platform: Platform) -> list[Entity]:
    """Entities of one room on a platform."""
    if platform == Platform.CLIMATE:
        return [RoomClimate(hub, room)]
    if platform == Platform.BINARY_SENSOR:
        return [CallingForHeatSensor(hub, room), WindowOpenSensor(hub, room)]
    if platform == Platform.SENSOR:
        return [ValveSensor(hub, room), HeatUpRateSensor(hub, room)]
    return []


def _provider(hub: HubManager, platform: Platform) -> Callable[[AdlarConfigEntry], list[Entity]]:
    def provide(_entry: AdlarConfigEntry) -> list[Entity]:
        entities: list[Entity] = []
        if platform == Platform.SWITCH:
            entities.extend((HeatingHubSwitch(hub), HolidaySwitch(hub)))
        elif platform == Platform.BINARY_SENSOR and hub.settings.presence_configured:
            entities.append(SomeoneHomeSensor(hub))
        elif platform == Platform.SENSOR:
            entities.extend(
                (
                    HeatDemandSensor(hub),
                    DemandRoomSensor(hub),
                    FlowAdjustmentSensor(hub),
                    CompressorStartsSensor(hub),
                )
            )
        for room in hub.config.rooms:
            entities.extend(room_entities(hub, room, platform))
        return entities

    return provide


def entity_providers(
    hub: HubManager,
) -> Iterable[tuple[Platform, Callable[[AdlarConfigEntry], list[Entity]]]]:
    """(platform, provider) pairs to register on the runtime data."""
    return tuple(
        (platform, _provider(hub, platform))
        for platform in (Platform.SWITCH, Platform.SENSOR, Platform.BINARY_SENSOR, Platform.CLIMATE)
    )
