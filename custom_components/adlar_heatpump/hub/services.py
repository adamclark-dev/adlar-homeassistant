"""Heating hub actions: ``hub_set_override``, ``hub_clear_override``, ``hub_set_holiday``.

Override actions target room climate entities (entity, device or area targets; other
entities are ignored, no room climate at all is an error). ``hub_set_holiday`` targets a heat
pump like the other actions (``device_id`` / ``config_entry_id``, optional with one).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids
import probatio

from ..const import DOMAIN
from ..core.hub.errors import HubValidationError
from ..core.hub.model import (
    OVERRIDE_DURATIONS,
    OVERRIDE_MODES,
    ROOM_TEMP_MAX,
    ROOM_TEMP_MIN,
)

if TYPE_CHECKING:
    from .manager import HubManager

SERVICE_SET_OVERRIDE = "hub_set_override"
SERVICE_CLEAR_OVERRIDE = "hub_clear_override"
SERVICE_SET_HOLIDAY = "hub_set_holiday"

ROOM_CLIMATE_INFIX = "_hub_room_"
ROOM_CLIMATE_SUFFIX = "_climate"

SET_OVERRIDE_SCHEMA = probatio.Schema(
    {
        **cv.ENTITY_SERVICE_FIELDS,
        probatio.Optional("temperature"): probatio.All(
            probatio.Coerce(float), probatio.Range(min=ROOM_TEMP_MIN, max=ROOM_TEMP_MAX)
        ),
        probatio.Optional("mode"): probatio.In(OVERRIDE_MODES),
        probatio.Optional("duration"): probatio.In(OVERRIDE_DURATIONS),
    }
)
CLEAR_OVERRIDE_SCHEMA = probatio.Schema(cv.ENTITY_SERVICE_FIELDS)
SET_HOLIDAY_SCHEMA = probatio.Schema(
    {
        probatio.Optional("device_id"): cv.string,
        probatio.Optional("config_entry_id"): cv.string,
        probatio.Required("enabled"): cv.boolean,
        probatio.Optional("until"): probatio.Any(None, cv.string),
    }
)


def _error(key: str, **placeholders: Any) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={k: str(v) for k, v in placeholders.items()} or None,
    )


def _entry_hub(hass: HomeAssistant, entry_id: str | None) -> HubManager:
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry is None or entry.domain != DOMAIN:
        raise _error("invalid_target")
    if entry.state is not ConfigEntryState.LOADED:
        raise _error("entry_not_loaded", name=entry.title)
    hub: HubManager | None = getattr(entry.runtime_data, "hub", None)
    if hub is None:
        raise _error("hub_unavailable", name=entry.title)
    return hub


def _room_targets(hass: HomeAssistant, call: ServiceCall) -> list[tuple[HubManager, str]]:
    """(hub, room id) of every targeted room climate entity."""
    selected = async_extract_referenced_entity_ids(hass, TargetSelection(call.data))
    registry = er.async_get(hass)
    targets: list[tuple[HubManager, str]] = []
    for entity_id in sorted(selected.referenced | selected.indirectly_referenced):
        entry = registry.async_get(entity_id)
        if (
            entry is None
            or entry.platform != DOMAIN
            or entry.domain != Platform.CLIMATE
            or ROOM_CLIMATE_INFIX not in entry.unique_id
            or not entry.unique_id.endswith(ROOM_CLIMATE_SUFFIX)
        ):
            continue
        room_id = entry.unique_id.split(ROOM_CLIMATE_INFIX, 1)[1].removesuffix(ROOM_CLIMATE_SUFFIX)
        hub = _entry_hub(hass, entry.config_entry_id)
        if hub.room(room_id) is not None:
            targets.append((hub, room_id))
    if not targets:
        raise _error("no_hub_room")
    return targets


async def _set_override(hass: HomeAssistant, call: ServiceCall) -> None:
    for hub, room_id in _room_targets(hass, call):
        try:
            await hub.async_set_override(
                room_id,
                target=call.data.get("temperature"),
                mode=call.data.get("mode"),
                duration=call.data.get("duration"),
            )
        except HubValidationError as err:
            raise _error("invalid_hub_input", error=err) from err


async def _clear_override(hass: HomeAssistant, call: ServiceCall) -> None:
    for hub, room_id in _room_targets(hass, call):
        await hub.async_clear_override(room_id)


async def _set_holiday(hass: HomeAssistant, call: ServiceCall) -> None:
    entry_id: str | None = call.data.get("config_entry_id")
    if entry_id is None and (device_id := call.data.get("device_id")) is not None:
        device = dr.async_get(hass).async_get(device_id)
        if device is not None:
            entry_id = next(
                (
                    eid
                    for eid in device.config_entries
                    if (e := hass.config_entries.async_get_entry(eid)) and e.domain == DOMAIN
                ),
                None,
            )
    if entry_id is None and "device_id" not in call.data:
        hubs = [
            entry.entry_id
            for entry in hass.config_entries.async_loaded_entries(DOMAIN)
            if getattr(entry.runtime_data, "hub", None) is not None
        ]
        if len(hubs) == 1:
            entry_id = hubs[0]
    hub = _entry_hub(hass, entry_id)
    try:
        await hub.async_set_holiday(call.data["enabled"], call.data.get("until"))
    except HubValidationError as err:
        raise _error("invalid_hub_input", error=err) from err


@callback
def async_register_hub_services(hass: HomeAssistant) -> None:
    """Register the heating hub actions (integration-wide, in ``async_setup``)."""

    def _bind(handler: Any) -> Any:
        async def _call(call: ServiceCall) -> None:
            await handler(hass, call)

        return _call

    register = hass.services.async_register
    register(DOMAIN, SERVICE_SET_OVERRIDE, _bind(_set_override), SET_OVERRIDE_SCHEMA)
    register(DOMAIN, SERVICE_CLEAR_OVERRIDE, _bind(_clear_override), CLEAR_OVERRIDE_SCHEMA)
    register(DOMAIN, SERVICE_SET_HOLIDAY, _bind(_set_holiday), SET_HOLIDAY_SCHEMA)
