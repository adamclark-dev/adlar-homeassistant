"""Buttons of the Adlar heat pump (smart-feature resets)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import extra_entities

if TYPE_CHECKING:
    from . import AdlarConfigEntry

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdlarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons contributed by the smart features."""
    async_add_entities(extra_entities(entry, Platform.BUTTON))
