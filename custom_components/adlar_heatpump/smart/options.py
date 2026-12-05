"""Options-flow sections of the smart features (port of driver.settings.compose.json)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import SectionConfig, section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    EntityWithDeviceFilterSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
import probatio

from .const import SMART_SECTIONS, OptionDef, default_settings, options_for


def _selector(opt: OptionDef) -> Any:
    match opt.kind:
        case "bool":
            return BooleanSelector()
        case "number":
            # the selector schema rejects None values and steps below 0.001
            # (Homey used 0.0001 for some prices/factors)
            config = NumberSelectorConfig(
                step=opt.step if opt.step and opt.step >= 1e-3 else "any",
                mode=NumberSelectorMode.BOX,
            )
            if opt.min is not None:
                config["min"] = opt.min
            if opt.max is not None:
                config["max"] = opt.max
            if opt.unit is not None:
                config["unit_of_measurement"] = opt.unit
            return NumberSelector(config)
        case "select":
            return SelectSelector(
                SelectSelectorConfig(
                    options=list(opt.options),
                    translation_key=opt.key,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        case "entity" | "entities":
            filters: list[EntityWithDeviceFilterSelectorConfig] = []
            for domain in opt.domains:
                if domain == "sensor" and opt.device_classes:
                    filters.append(
                        EntityWithDeviceFilterSelectorConfig(
                            domain="sensor", device_class=list(opt.device_classes)
                        )
                    )
                else:
                    filters.append(EntityWithDeviceFilterSelectorConfig(domain=domain))
            return EntitySelector(
                EntitySelectorConfig(filter=filters, multiple=opt.kind == "entities")
            )
        case _:
            return TextSelector()


def smart_option_sections(hass: HomeAssistant, features: frozenset[str]) -> dict[Any, Any]:
    """Collapsible sections with the options relevant for a profile.

    Section keys are optional: a submitted form that leaves a section out keeps the stored
    values of that section (the options flow merges per section).
    """
    defaults = default_settings(hass.config.latitude, hass.config.longitude)
    relevant = options_for(features)
    sections: dict[Any, Any] = {}
    for name in SMART_SECTIONS:
        fields: dict[Any, Any] = {}
        for opt in relevant:
            if opt.section != name:
                continue
            if opt.kind in ("entity", "entities"):
                fields[probatio.Optional(opt.key)] = _selector(opt)
            else:
                fields[probatio.Optional(opt.key, default=defaults[opt.key])] = _selector(opt)
        if fields:
            sections[probatio.Optional(name)] = section(
                probatio.Schema(fields), SectionConfig(collapsed=True)
            )
    return sections
