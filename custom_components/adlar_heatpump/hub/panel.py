"""Sidebar panel *Heating* and the static path serving its bundle.

The static path is registered once per Home Assistant run (it cannot be removed); the panel
is registered when the first heating hub loads and removed when the last one unloads.
The bundle is built from the repository's ``frontend/`` folder into ``frontend/`` here.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN
from .const import (
    PANEL_COMPONENT,
    PANEL_FILE,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_URL,
)

_LOGGER = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
STATIC_REGISTERED: HassKey[bool] = HassKey(f"{DOMAIN}_hub_static")
PANEL_USERS: HassKey[set[str]] = HassKey(f"{DOMAIN}_hub_panel_users")


async def _async_register_static(hass: HomeAssistant) -> None:
    if hass.data.get(STATIC_REGISTERED) or hass.http is None:
        return
    # aiohttp refuses a missing directory; the bundle may not be built in a dev checkout
    await hass.async_add_executor_job(lambda: FRONTEND_DIR.mkdir(exist_ok=True))
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), cache_headers=False)]
    )
    hass.data[STATIC_REGISTERED] = True


async def async_acquire_panel(hass: HomeAssistant, entry_id: str) -> None:
    """Register the static path and (for the first hub) the sidebar panel."""
    users = hass.data.setdefault(PANEL_USERS, set())
    first = not users
    users.add(entry_id)
    if not first:
        return
    try:
        await _async_register_static(hass)
        version = (await async_get_integration(hass, DOMAIN)).version
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL_PATH,
            webcomponent_name=PANEL_COMPONENT,
            sidebar_title=PANEL_TITLE,
            sidebar_icon=PANEL_ICON,
            module_url=f"{STATIC_URL}/{PANEL_FILE}?v={version}",
            require_admin=False,
        )
    except (OSError, ValueError) as err:
        _LOGGER.warning("Registering the Heating panel failed: %s", err)


def async_release_panel(hass: HomeAssistant, entry_id: str) -> None:
    """Remove the sidebar panel when the last hub unloads."""
    users = hass.data.get(PANEL_USERS)
    if not users or entry_id not in users:
        return
    users.discard(entry_id)
    if not users:
        frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
