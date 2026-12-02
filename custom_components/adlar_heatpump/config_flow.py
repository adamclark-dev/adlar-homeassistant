"""Config flow for the Adlar Heat Pump (Tuya local) integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import TYPE_CHECKING, Any, override

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.data_entry_flow import SectionConfig, section
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio

from .const import (
    CONF_DEVICE_ID,
    CONF_HEARTBEAT_INTERVAL,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DEFAULT_HEARTBEAT_INTERVAL,
    DOMAIN,
    MAX_HEARTBEAT_INTERVAL,
    MIN_HEARTBEAT_INTERVAL,
    PROTOCOL_AUTO,
    PROTOCOL_CHOICES,
    SECTION_ADVANCED,
    SECTION_CONNECTION,
)
from .profiles import PROFILES, get_profile
from .smart.options import smart_option_sections
from .tuya_client import CannotConnect, InvalidKey, ProbeResult, async_probe, probe_versions

if TYPE_CHECKING:
    from . import AdlarConfigEntry

_LOGGER = logging.getLogger(__name__)


class ModelMismatch(Exception):
    """The device status does not look like the selected model."""


def _connection_schema(include_device_id: bool) -> probatio.Schema:
    fields: dict[Any, Any] = {probatio.Required(CONF_HOST): TextSelector()}
    if include_device_id:
        fields[probatio.Required(CONF_DEVICE_ID)] = TextSelector()
    fields[probatio.Required(probatio.Secret(CONF_LOCAL_KEY))] = TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    )
    fields[probatio.Required(CONF_MODEL)] = SelectSelector(
        SelectSelectorConfig(
            options=list(PROFILES),
            translation_key=CONF_MODEL,
            mode=SelectSelectorMode.LIST,
        )
    )
    fields[probatio.Required(SECTION_ADVANCED)] = section(
        probatio.Schema(
            {
                probatio.Optional(CONF_PROTOCOL_VERSION, default=PROTOCOL_AUTO): SelectSelector(
                    SelectSelectorConfig(
                        options=list(PROTOCOL_CHOICES),
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        ),
        SectionConfig(collapsed=True),
    )
    return probatio.Schema(fields)


async def _async_validate(flow: ConfigFlow, data: Mapping[str, Any]) -> ProbeResult:
    """Connect to the device and check that it matches the selected model."""
    profile = get_profile(data[CONF_MODEL])
    protocol = data.get(SECTION_ADVANCED, {}).get(CONF_PROTOCOL_VERSION, PROTOCOL_AUTO)
    result = await async_probe(
        flow.hass,
        data[CONF_HOST].strip(),
        data[CONF_DEVICE_ID].strip(),
        data[CONF_LOCAL_KEY].strip(),
        probe_versions(protocol, profile.default_protocol),
    )
    if profile.signature_dps and not profile.signature_dps & result.dps.keys():
        raise ModelMismatch
    return result


def _errors_for(err: Exception) -> dict[str, str]:
    if isinstance(err, InvalidKey):
        return {"base": "invalid_key"}
    if isinstance(err, CannotConnect):
        return {"base": "cannot_connect"}
    if isinstance(err, ModelMismatch):
        return {"base": "model_mismatch"}
    _LOGGER.error("Unexpected error during connection test", exc_info=err)
    return {"base": "unknown"}


def _entry_data(data: Mapping[str, Any], result: ProbeResult) -> dict[str, Any]:
    return {
        CONF_HOST: data[CONF_HOST].strip(),
        CONF_DEVICE_ID: data[CONF_DEVICE_ID].strip(),
        CONF_LOCAL_KEY: data[CONF_LOCAL_KEY].strip(),
        CONF_MODEL: data[CONF_MODEL],
        CONF_PROTOCOL_VERSION: result.version,
    }


class AdlarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up an Adlar heat pump over the local Tuya protocol."""

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: AdlarConfigEntry) -> AdlarOptionsFlow:
        """Return the options flow."""
        return AdlarOptionsFlow()

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the connection details and test them."""
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID].strip())
            self._abort_if_unique_id_configured(updates={CONF_HOST: user_input[CONF_HOST].strip()})
            try:
                result = await _async_validate(self, user_input)
            except Exception as err:  # noqa: BLE001 - mapped to form errors
                errors = _errors_for(err)
            else:
                profile = get_profile(user_input[CONF_MODEL])
                return self.async_create_entry(
                    title=f"Adlar {profile.name}",
                    data=_entry_data(user_input, result),
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _connection_schema(include_device_id=True), user_input
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host, key, model or protocol of an existing entry."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, CONF_DEVICE_ID: entry.data[CONF_DEVICE_ID]}
            await self.async_set_unique_id(entry.data[CONF_DEVICE_ID])
            self._abort_if_unique_id_mismatch()
            try:
                result = await _async_validate(self, data)
            except Exception as err:  # noqa: BLE001 - mapped to form errors
                errors = _errors_for(err)
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates=_entry_data(data, result)
                )
        suggested: Mapping[str, Any] = user_input or {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_LOCAL_KEY: entry.data[CONF_LOCAL_KEY],
            CONF_MODEL: entry.data[CONF_MODEL],
            SECTION_ADVANCED: {
                CONF_PROTOCOL_VERSION: entry.data.get(CONF_PROTOCOL_VERSION, PROTOCOL_AUTO)
            },
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _connection_schema(include_device_id=False), suggested
            ),
            errors=errors,
        )


class AdlarOptionsFlow(OptionsFlowWithReload):
    """Options: connection plus the smart-feature sections relevant for the model."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})
        profile = get_profile(self.config_entry.data[CONF_MODEL])
        schema = probatio.Schema(
            {
                probatio.Required(SECTION_CONNECTION): section(
                    probatio.Schema(
                        {
                            probatio.Optional(
                                CONF_HEARTBEAT_INTERVAL,
                                default=DEFAULT_HEARTBEAT_INTERVAL,
                            ): NumberSelector(
                                NumberSelectorConfig(
                                    min=MIN_HEARTBEAT_INTERVAL,
                                    max=MAX_HEARTBEAT_INTERVAL,
                                    step=1,
                                    mode=NumberSelectorMode.BOX,
                                    unit_of_measurement="s",
                                )
                            ),
                        }
                    ),
                    SectionConfig(collapsed=True),
                ),
                **smart_option_sections(self.hass, profile.features),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options),
        )
