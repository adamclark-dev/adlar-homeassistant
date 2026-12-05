"""Home Assistant glue that runs the pure ``core/`` smart features.

The features are COP, adaptive control, building model, insights, prices, energy tracking
and the performance report.

Heavy modules are imported lazily so the config flow (which imports ``smart.options``)
stays light.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORE_VERSION, history_store_key, smart_store_key, stats_store_key

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from .manager import SmartManager


def has_smart_features(features: frozenset[str]) -> bool:
    """Whether a profile gets the smart-features manager."""
    return bool(features & {"adaptive", "energy"})


async def async_setup_smart(hass: HomeAssistant, entry: AdlarConfigEntry) -> SmartManager | None:
    """Create and start the manager and register its entities (before platform setup)."""
    from .entities import entity_providers  # noqa: PLC0415 - lazy, see module docstring
    from .manager import SmartManager  # noqa: PLC0415

    runtime = entry.runtime_data
    if not has_smart_features(runtime.profile.features):
        return None
    manager = SmartManager(hass, entry, runtime.coordinator, runtime.profile)
    await manager.async_start()
    runtime.smart = manager
    for platform, provider in entity_providers(manager):
        runtime.register_entity_provider(platform, provider)
    return manager


async def async_remove_smart_store(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the smart-features Stores (state, COP history, statistics) of a removed entry."""
    for key in (smart_store_key(entry_id), history_store_key(entry_id), stats_store_key(entry_id)):
        store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, key)
        await store.async_remove()


__all__ = ["async_remove_smart_store", "async_setup_smart", "has_smart_features"]
