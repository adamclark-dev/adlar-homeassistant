"""Heating hub (Aurora): rooms, TRVs and valve-led flow control, plus the *Heating* panel.

See :mod:`.manager` for the control precedence with adaptive control. Heavy modules are
imported lazily so the config flow stays light.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import HUB_STORE_VERSION, hub_store_key

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from .manager import HubManager


def has_hub(features: frozenset[str]) -> bool:
    """Whether a profile gets a heating hub (space heating)."""
    return "space_heating" in features


async def async_setup_hub(hass: HomeAssistant, entry: AdlarConfigEntry) -> HubManager | None:
    """Create and start the hub, register its entities (before platform setup) and the panel."""
    from .entities import entity_providers  # noqa: PLC0415 - lazy, see module docstring
    from .manager import HubManager  # noqa: PLC0415
    from .panel import async_acquire_panel, async_release_panel  # noqa: PLC0415

    runtime = entry.runtime_data
    if not has_hub(runtime.profile.features):
        return None
    hub = HubManager(hass, entry, runtime.coordinator, runtime.smart)
    await hub.async_start()
    runtime.hub = hub
    for platform, provider in entity_providers(hub):
        runtime.register_entity_provider(platform, provider)
    # release first: a failing registration (or a later setup step) must not leave this
    # entry counted as a panel user (on_unload callbacks also run after a failed setup)
    entry.async_on_unload(lambda: async_release_panel(hass, entry.entry_id))
    await async_acquire_panel(hass, entry.entry_id)
    return hub


async def async_remove_hub_store(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the hub Store of a removed entry."""
    store: Store[dict[str, Any]] = Store(hass, HUB_STORE_VERSION, hub_store_key(entry_id))
    await store.async_remove()


__all__ = ["async_remove_hub_store", "async_setup_hub", "has_hub"]
