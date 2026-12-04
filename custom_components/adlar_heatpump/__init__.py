"""The Adlar Heat Pump integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_DEVICE_ID,
    CONF_HEARTBEAT_INTERVAL,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DEFAULT_HEARTBEAT_INTERVAL,
    DOMAIN,
    PLATFORMS,
    SECTION_CONNECTION,
    STORAGE_VERSION,
)
from .coordinator import AdlarCoordinator
from .discovery import DeviceRediscovery, async_find_device_ip, async_store_host
from .hub import async_remove_hub_store, async_restore_heating_on_removal, async_setup_hub
from .problems import ProblemMonitor
from .profiles import Profile, get_profile
from .sensor import HOT_WATER
from .smart import async_remove_smart_store, async_setup_smart
from .tuya_client import TuyaErrorKind, TuyaLocalClient
from .water_heater import WATER_HEATER_KEY

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type EntityProvider = Callable[[AdlarConfigEntry], Iterable[Entity]]


@dataclass(slots=True)
class AdlarRuntimeData:
    """Runtime objects of one configured heat pump (``entry.runtime_data``).

    ``entity_providers`` lets later layers (smart features) add entities to a platform:
    register a provider per platform before the platforms are set up; each platform's
    ``async_setup_entry`` adds ``provider(entry)`` entities next to the device entities.
    ``smart`` is the smart-features manager (``smart.manager.SmartManager``) or None.
    ``problems`` raises the repair issues and fault events (``problems.ProblemMonitor``).
    ``rediscovery`` follows the device to a new IP address (``discovery.DeviceRediscovery``).
    ``hub`` is the heating hub (``hub.manager.HubManager``, Aurora) or None.
    ``entity_adders`` are the platforms' ``async_add_entities`` (entities added later, e.g.
    heating hub rooms), remembered by :func:`.entity.extra_entities`.
    """

    coordinator: AdlarCoordinator
    client: TuyaLocalClient
    profile: Profile
    entity_providers: dict[Platform, list[EntityProvider]] = field(default_factory=dict)
    smart: Any = None
    problems: ProblemMonitor | None = None
    rediscovery: DeviceRediscovery | None = None
    hub: Any = None
    entity_adders: dict[Platform, AddConfigEntryEntitiesCallback] = field(default_factory=dict)

    @callback
    def register_entity_provider(self, platform: Platform, provider: EntityProvider) -> None:
        """Register a callable returning extra entities for a platform."""
        self.entity_providers.setdefault(platform, []).append(provider)


type AdlarConfigEntry = ConfigEntry[AdlarRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration (integration-wide actions are registered here)."""
    from .hub.services import async_register_hub_services  # noqa: PLC0415
    from .hub.websocket import async_register_websocket_commands  # noqa: PLC0415
    from .smart.services import async_register_services  # noqa: PLC0415 - keeps import light

    async_register_services(hass)
    async_register_hub_services(hass)
    async_register_websocket_commands(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AdlarConfigEntry) -> bool:
    """Set up one heat pump from a config entry."""
    profile = get_profile(entry.data[CONF_MODEL])
    connection_options = entry.options.get(SECTION_CONNECTION, {})
    client = TuyaLocalClient(
        hass,
        host=entry.data[CONF_HOST],
        device_id=entry.data[CONF_DEVICE_ID],
        local_key=entry.data[CONF_LOCAL_KEY],
        version=entry.data[CONF_PROTOCOL_VERSION],
        name=entry.title,
        heartbeat_interval=connection_options.get(
            CONF_HEARTBEAT_INTERVAL, DEFAULT_HEARTBEAT_INTERVAL
        ),
    )
    coordinator = AdlarCoordinator(hass, entry, profile, client)
    entry.runtime_data = AdlarRuntimeData(coordinator=coordinator, client=client, profile=profile)

    try:
        # first full status(): entities exist (and are available) only after data
        try:
            await coordinator.async_config_entry_first_refresh()
        except ConfigEntryNotReady:
            if not await _async_follow_new_address(hass, entry, client):
                raise
            await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        await client.async_stop()
        raise

    rediscovery = DeviceRediscovery(hass, entry, client)
    client.set_failure_callbacks(rediscovery.async_on_failure, rediscovery.async_on_connected)
    entry.runtime_data.rediscovery = rediscovery
    entry.async_on_unload(rediscovery.async_stop)

    await coordinator.async_start()

    async def _async_stop(_event: Event) -> None:
        await coordinator.async_stop()

    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _async_stop))

    if not coordinator.dhw_enabled:
        _async_remove_dhw_entities(hass, entry, coordinator)

    try:
        # smart features and the heating hub register their entity providers before the
        # platforms are set up; the hub feeds the smart manager's adaptive control
        await async_setup_smart(hass, entry)
        await async_setup_hub(hass, entry)
    except Exception:
        if entry.runtime_data.hub is not None:
            await entry.runtime_data.hub.async_stop()
        if entry.runtime_data.smart is not None:
            await entry.runtime_data.smart.async_stop()
        await coordinator.async_stop()
        raise

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    problems = ProblemMonitor(hass, entry, coordinator)
    await problems.async_start()
    entry.runtime_data.problems = problems
    entry.async_on_unload(problems.async_stop)
    return True


@callback
def _async_remove_dhw_entities(
    hass: HomeAssistant, entry: AdlarConfigEntry, coordinator: AdlarCoordinator
) -> None:
    """Remove the registry entries of the hot water entities (option "heats a tank" off).

    Matched by unique id only; switching the option on again recreates them with the same
    unique ids.
    """
    profile = coordinator.profile
    keys = {
        WATER_HEATER_KEY,
        *(defn.key for defn in profile.dps if defn.dhw_only),
        *(defn.key for defn in HOT_WATER),
    }
    unique_ids = {f"{coordinator.device_id}_{key}" for key in keys}
    registry = er.async_get(hass)
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg.unique_id in unique_ids:
            _LOGGER.debug("Removing %s: the unit does not heat a hot water tank", reg.entity_id)
            registry.async_remove(reg.entity_id)


async def _async_follow_new_address(
    hass: HomeAssistant, entry: AdlarConfigEntry, client: TuyaLocalClient
) -> bool:
    """After a connection error, look for the device at a new IP address (rate limited).

    Returns True when it was found at another address (stored in the entry data and used
    by the client), so the first refresh is worth retrying once.
    """
    error = client.last_error
    if error is None or error.kind is not TuyaErrorKind.CONNECTION:
        return False
    found = await async_find_device_ip(hass, client.device_id)
    if found is None or found[0] == client.host:
        return False
    host = found[0]
    _LOGGER.info(
        "%s: not reachable at %s but found at %s on the local network; using the new address",
        entry.title,
        client.host,
        host,
    )
    async_store_host(hass, entry, host)
    await client.async_set_host(host)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AdlarConfigEntry) -> bool:
    """Unload a config entry and close the device connection."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        if entry.runtime_data.hub is not None:
            await entry.runtime_data.hub.async_stop()
        if entry.runtime_data.smart is not None:
            await entry.runtime_data.smart.async_stop()
        await entry.runtime_data.coordinator.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: AdlarConfigEntry) -> None:
    """Remove persisted state of a deleted entry.

    Heating the heating hub switched off is switched back on first (best effort).
    """
    await async_restore_heating_on_removal(hass, entry)
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.energy")
    await store.async_remove()
    await async_remove_smart_store(hass, entry.entry_id)
    await async_remove_hub_store(hass, entry.entry_id)
