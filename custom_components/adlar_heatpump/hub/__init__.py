"""Heating hub (Aurora): rooms, TRVs and valve-led flow control, plus the *Heating* panel.

See :mod:`.manager` for the control precedence with adaptive control. Heavy modules are
imported lazily so the config flow stays light.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from ..const import CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_MODEL, CONF_PROTOCOL_VERSION
from .const import HUB_STORE_VERSION, hub_store_key

_LOGGER = logging.getLogger(__name__)

RESTORE_TIMEOUT = 30.0  # seconds for the one-off connection on removal
HEATING_SPACES = frozenset({"heat", "floor_heat"})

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
    from .report import WeeklyReporter  # noqa: PLC0415

    runtime = entry.runtime_data
    if not has_hub(runtime.profile.features):
        return None
    hub = HubManager(hass, entry, runtime.coordinator, runtime.smart)
    await hub.async_start()
    runtime.hub = hub
    for platform, provider in entity_providers(hub):
        runtime.register_entity_provider(platform, provider)
    if runtime.smart is not None:  # weekly report delivery (0.10.0)
        reporter = WeeklyReporter(hass, entry, hub)
        reporter.async_start()
        entry.async_on_unload(reporter.async_stop)
    # release first: a failing registration (or a later setup step) must not leave this
    # entry counted as a panel user (on_unload callbacks also run after a failed setup)
    entry.async_on_unload(lambda: async_release_panel(hass, entry.entry_id))
    await async_acquire_panel(hass, entry.entry_id)
    return hub


async def async_restore_heating_on_removal(hass: HomeAssistant, entry: AdlarConfigEntry) -> None:
    """Switch space heating back on when the removed entry's hub had switched it off.

    Called from ``async_remove_entry`` (the entry is already unloaded, its connection closed):
    reads the saved hub state, opens a one-off local connection and writes the mode the hub
    switched away from (hot water part kept). Best effort: failures are logged, never raised.
    """
    from ..core.hub.flow import FlowState  # noqa: PLC0415 - lazy, see module docstring
    from ..profiles import decode, dhw_enabled, encode, get_profile  # noqa: PLC0415
    from ..profiles.base import parse_bool  # noqa: PLC0415
    from ..tuya_client import TuyaLocalClient  # noqa: PLC0415
    from .manager import HubStore  # noqa: PLC0415

    try:
        data = await HubStore(hass, HUB_STORE_VERSION, hub_store_key(entry.entry_id)).async_load()
    except Exception:
        _LOGGER.warning("%s: reading the heating hub state failed", entry.title, exc_info=True)
        return
    flow = FlowState.from_dict((data or {}).get("flow"))
    if not flow.heat_off_by_hub:
        return
    profile = get_profile(entry.data[CONF_MODEL])
    climate = profile.climate
    if climate is None:
        return
    client = TuyaLocalClient(
        hass,
        host=entry.data[CONF_HOST],
        device_id=entry.data[CONF_DEVICE_ID],
        local_key=entry.data[CONF_LOCAL_KEY],
        version=entry.data[CONF_PROTOCOL_VERSION],
        name=entry.title,
    )
    try:
        async with asyncio.timeout(RESTORE_TIMEOUT):
            dps = await client.async_fetch_status()
            mode_def = profile.get(climate.mode.key)
            power_def = profile.writable_for_dp(climate.power_dp)
            power = bool(parse_bool(dps.get(climate.power_dp)))
            current = decode(mode_def, dps.get(mode_def.dp))
            comp = climate.mode.components.get(current) if current is not None else None
            if comp is not None and comp.space == "cool":
                return  # the user switched to cooling meanwhile
            if power and comp is not None and comp.space in HEATING_SPACES:
                return  # already heating
            dhw = dhw_enabled(profile, entry.options) and bool(power and comp and comp.dhw)
            new_mode = climate.mode.compose(flow.space_before_off or "heat", dhw)
            if new_mode is None:
                return
            raw: dict[int, Any] = {}
            if current != new_mode:
                raw[mode_def.dp] = encode(mode_def, new_mode, dps.get(mode_def.dp))
            if not power:
                raw[climate.power_dp] = encode(power_def, True, dps.get(climate.power_dp))
            await client.async_set_dps(raw)
            _LOGGER.info(
                "%s: integration removed; switched space heating back on (the heating hub had "
                "switched it off)",
                entry.title,
            )
    except Exception as err:  # noqa: BLE001 - best effort, removal must go on
        _LOGGER.warning(
            "%s: switching space heating back on after removal failed (%s); "
            "switch it on at the heat pump",
            entry.title,
            err,
        )
    finally:
        await client.async_stop()


async def async_remove_hub_store(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the hub Store of a removed entry."""
    store: Store[dict[str, Any]] = Store(hass, HUB_STORE_VERSION, hub_store_key(entry_id))
    await store.async_remove()


__all__ = [
    "async_remove_hub_store",
    "async_restore_heating_on_removal",
    "async_setup_hub",
    "has_hub",
]
