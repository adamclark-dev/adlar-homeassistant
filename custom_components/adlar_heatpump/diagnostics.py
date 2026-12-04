"""Diagnostics for the Adlar Heat Pump integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .const import CONF_DEVICE_ID, CONF_LOCAL_KEY

if TYPE_CHECKING:
    from . import AdlarConfigEntry

TO_REDACT = {CONF_LOCAL_KEY, CONF_DEVICE_ID, CONF_HOST, "host", "device_id"}
# location and source entity ids are personal data
SMART_REDACT = {
    "forecast_location_lat",
    "forecast_location_lon",
    "latitude",
    "longitude",
    "entry_id",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AdlarConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry (credentials and address redacted)."""
    runtime = entry.runtime_data
    coordinator = runtime.coordinator
    client = runtime.client
    profile = runtime.profile
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT | SMART_REDACT),
        },
        "profile": profile.id,
        "connection": {
            "protocol_version": client.version,
            "connected": client.connected,
            "connected_since": _iso(client.connected_since),
            "last_data": _iso(client.last_data),
            "last_message": _iso(client.last_message),
            "failures": client.failures,
            "key_failures": client.key_failures,
            "reconnects": client.reconnects,
            "last_error": str(client.last_error) if client.last_error else None,
        },
        "rediscovery": runtime.rediscovery.diagnostics() if runtime.rediscovery else None,
        "present_dps": sorted(coordinator.present_dps or ()),
        "unknown_dps": sorted(set(coordinator.dps) - profile.known_dps),
        "dps": {str(dp): value for dp, value in sorted(coordinator.dps.items())},
        "interval_energy": {
            energy.key: coordinator.interval_energy_total(energy.key)
            for energy in profile.interval_energy
        },
        "smart": async_redact_data(runtime.smart.diagnostics(), SMART_REDACT)
        if runtime.smart is not None
        else None,
        "hub": runtime.hub.diagnostics() if runtime.hub is not None else None,
    }


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None
