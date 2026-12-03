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
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity import Entity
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
from .problems import ProblemMonitor
from .profiles import Profile, get_profile
from .smart import async_remove_smart_store, async_setup_smart
from .tuya_client import TuyaLocalClient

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
    """

    coordinator: AdlarCoordinator
    client: TuyaLocalClient
    profile: Profile
    entity_providers: dict[Platform, list[EntityProvider]] = field(default_factory=dict)
    smart: Any = None
    problems: ProblemMonitor | None = None

    @callback
    def register_entity_provider(self, platform: Platform, provider: EntityProvider) -> None:
        """Register a callable returning extra entities for a platform."""
        self.entity_providers.setdefault(platform, []).append(provider)


type AdlarConfigEntry = ConfigEntry[AdlarRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration (integration-wide actions are registered here)."""
    from .smart.services import async_register_services  # noqa: PLC0415 - keeps import light

    async_register_services(hass)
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
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        await client.async_stop()
        raise

    await coordinator.async_start()

    async def _async_stop(_event: Event) -> None:
        await coordinator.async_stop()

    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _async_stop))

    try:
        # smart features register their entity providers before the platforms are set up
        await async_setup_smart(hass, entry)
    except Exception:
        await coordinator.async_stop()
        raise

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    problems = ProblemMonitor(hass, entry, coordinator)
    await problems.async_start()
    entry.runtime_data.problems = problems
    entry.async_on_unload(problems.async_stop)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AdlarConfigEntry) -> bool:
    """Unload a config entry and close the device connection."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        if entry.runtime_data.smart is not None:
            await entry.runtime_data.smart.async_stop()
        await entry.runtime_data.coordinator.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: AdlarConfigEntry) -> None:
    """Remove persisted state of a deleted entry."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.energy")
    await store.async_remove()
    await async_remove_smart_store(hass, entry.entry_id)
