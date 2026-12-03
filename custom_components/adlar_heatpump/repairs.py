"""Repair flows of the Adlar Heat Pump integration."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow, RepairsFlowResult
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
import probatio

from .const import ISSUE_ELECTRIC_ONLY
from .profiles.base import parse_bool

if TYPE_CHECKING:
    from . import AdlarConfigEntry
    from .coordinator import DpsUpdate

_LOGGER = logging.getLogger(__name__)

CONFIRM_TIMEOUT = 10.0  # seconds to wait for the device to report the heat pump enabled
HEAT_PUMP_ENABLED_KEY = "heat_pump_enabled"


class ElectricOnlyRepairFlow(RepairsFlow):
    """Enable the heat pump (Fjord DPS 111) and wait until the device confirms it."""

    def __init__(self, entry_id: str | None) -> None:
        """Remember the config entry of the issue."""
        self._entry_id = entry_id

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> RepairsFlowResult:
        """Start with the confirmation."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        """Explain the issue; on confirm, enable the heat pump."""
        entry: AdlarConfigEntry | None = (
            self.hass.config_entries.async_get_entry(self._entry_id) if self._entry_id else None
        )
        if user_input is None:
            return self.async_show_form(
                step_id="confirm",
                data_schema=probatio.Schema({}),
                description_placeholders={"name": entry.title if entry else ""},
            )
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="device_unavailable")
        coordinator = entry.runtime_data.coordinator
        dp = coordinator.profile.get(HEAT_PUMP_ENABLED_KEY).dp
        confirmed: asyncio.Future[None] = asyncio.get_running_loop().create_future()

        @callback
        def _on_dps(update: DpsUpdate) -> None:
            # the optimistic copy of our own write does not count; the device must report it
            if (
                not update.optimistic
                and parse_bool(update.received.get(dp)) is True
                and not confirmed.done()
            ):
                confirmed.set_result(None)

        unsubscribe = coordinator.async_add_dps_listener(_on_dps)
        try:
            try:
                await coordinator.async_write_values({HEAT_PUMP_ENABLED_KEY: True})
            except HomeAssistantError as err:
                _LOGGER.debug("Enabling the heat pump failed: %s", err)
                return self.async_abort(reason="device_unavailable")
            try:
                async with asyncio.timeout(CONFIRM_TIMEOUT):
                    await confirmed
            except TimeoutError:
                return self.async_abort(reason="not_confirmed")
        finally:
            unsubscribe()
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the fix flow of a fixable issue."""
    if issue_id.startswith(ISSUE_ELECTRIC_ONLY):
        entry_id = data.get("entry_id") if data else None
        return ElectricOnlyRepairFlow(str(entry_id) if entry_id else None)
    return ConfirmRepairFlow()
