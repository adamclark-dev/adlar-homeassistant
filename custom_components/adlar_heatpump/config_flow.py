"""Config flow for the Adlar Heat Pump integration."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import logging
from typing import TYPE_CHECKING, Any, override

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.data_entry_flow import SectionConfig, section
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    QrCodeSelector,
    QrCodeSelectorConfig,
    QrErrorCorrectionLevel,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.translation import async_get_translations
import probatio

from .cloud import (
    QR_PREFIX,
    CloudDevice,
    CloudError,
    CloudLogin,
    guess_model,
    list_devices,
)
from .const import (
    CONF_CLOUD_DEVICE,
    CONF_DEVICE_ID,
    CONF_HEARTBEAT_INTERVAL,
    CONF_HOT_WATER_TANK,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    CONF_USER_CODE,
    DEFAULT_HEARTBEAT_INTERVAL,
    DOMAIN,
    LAN_DISCOVERY_TIMEOUT,
    MAX_HEARTBEAT_INTERVAL,
    MIN_HEARTBEAT_INTERVAL,
    PROTOCOL_AUTO,
    PROTOCOL_CHOICES,
    SECTION_ADVANCED,
    SECTION_CONNECTION,
    SECTION_INSTALLATION,
)
from .discovery import LanDevice, async_find_on_lan, find_on_lan
from .profiles import PROFILES, dhw_enabled, get_profile
from .smart.const import SECTION_SOURCES, SOURCE_PRICE, source_option
from .smart.options import smart_option_sections
from .smart.price_source import rejected_price_entity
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
    """Set up an Adlar heat pump over the local Tuya protocol.

    The connection details are typed in (``manual``) or read from the user's Smart Life /
    Tuya Smart account with a QR sign-in (``cloud`` -> ``scan`` -> ``pick_device`` ->
    ``discover`` -> ``confirm``). Cloud tokens are kept on this flow instance only, dropped
    once the device list is read and never stored in the entry.
    """

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialise the cloud sign-in state."""
        self._cloud: CloudLogin | None = None
        self._user_code = ""
        self._qr_token = ""
        self._login_info: dict[str, Any] | None = None
        self._devices: dict[str, CloudDevice] = {}
        self._device: CloudDevice | None = None
        self._lan: LanDevice | None = None
        self._discover_task: asyncio.Task[LanDevice] | None = None

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: AdlarConfigEntry) -> AdlarOptionsFlow:
        """Return the options flow."""
        return AdlarOptionsFlow()

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose between the Smart Life / Tuya Smart sign-in and manual entry."""
        return self.async_show_menu(step_id="user", menu_options=["cloud", "manual"])

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the connection details and test them."""
        return await self._async_new_entry_form("manual", user_input, user_input)

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the connection details read from the cloud and test them."""
        return await self._async_new_entry_form(
            "confirm",
            user_input,
            user_input or self._cloud_suggestions(),
            {"name": self._device.name if self._device else ""},
        )

    async def _async_new_entry_form(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        suggested: Mapping[str, Any] | None,
        placeholders: Mapping[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Test the connection and create the entry, or show the connection form."""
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
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                _connection_schema(include_device_id=True), suggested
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose between the Smart Life / Tuya Smart sign-in and manual entry."""
        return self.async_show_menu(
            step_id="reconfigure", menu_options=["cloud", "reconfigure_manual"]
        )

    async def async_step_reconfigure_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host, key, model or protocol of an existing entry."""
        entry = self._get_reconfigure_entry()
        suggested: Mapping[str, Any] = user_input or {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_LOCAL_KEY: entry.data[CONF_LOCAL_KEY],
            CONF_MODEL: entry.data[CONF_MODEL],
            SECTION_ADVANCED: {
                CONF_PROTOCOL_VERSION: entry.data.get(CONF_PROTOCOL_VERSION, PROTOCOL_AUTO)
            },
        }
        return await self._async_reconfigure_form("reconfigure_manual", user_input, suggested)

    async def async_step_reconfigure_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the key and address read from the cloud for the configured device."""
        entry = self._get_reconfigure_entry()
        suggested: Mapping[str, Any] | None = user_input
        if suggested is None:
            cloud = self._cloud_suggestions()
            found_host = CONF_HOST in cloud
            suggested = {
                CONF_HOST: cloud.get(CONF_HOST, entry.data[CONF_HOST]),
                CONF_LOCAL_KEY: cloud.get(CONF_LOCAL_KEY, entry.data[CONF_LOCAL_KEY]),
                CONF_MODEL: entry.data[CONF_MODEL],
                SECTION_ADVANCED: {
                    CONF_PROTOCOL_VERSION: cloud[SECTION_ADVANCED][CONF_PROTOCOL_VERSION]
                    if found_host
                    else entry.data.get(CONF_PROTOCOL_VERSION, PROTOCOL_AUTO)
                },
            }
        return await self._async_reconfigure_form(
            "reconfigure_confirm",
            user_input,
            suggested,
            {"name": self._device.name if self._device else entry.title},
        )

    async def _async_reconfigure_form(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        suggested: Mapping[str, Any],
        placeholders: Mapping[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Test the connection and update the entry, or show the connection form."""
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
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                _connection_schema(include_device_id=False), suggested
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    # ------------------------------------------------- Smart Life / Tuya Smart sign-in

    async def async_step_cloud(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the user code of the Smart Life / Tuya Smart app."""
        errors: dict[str, str] = {}
        placeholders = {"msg": ""}
        if user_input is not None:
            try:
                await self._async_request_qr(user_input[CONF_USER_CODE].strip())
            except CloudError as err:
                errors = {"base": "white_label_app" if err.white_label else "cannot_get_qr"}
                placeholders = {"msg": err.message}
            else:
                return await self.async_step_scan()
        return self.async_show_form(
            step_id="cloud",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema({probatio.Required(CONF_USER_CODE): TextSelector()}), user_input
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_scan(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the QR code; after the user confirmed it in the app, read the devices."""
        errors: dict[str, str] = {}
        placeholders = {"msg": ""}
        if user_input is not None and self._cloud is not None:
            try:
                self._login_info = await self.hass.async_add_executor_job(
                    self._cloud.login, self._qr_token, self._user_code
                )
            except CloudError as err:
                _LOGGER.debug("QR sign-in not completed (code %s)", err.code or "-")
                errors = {"base": "white_label_app" if err.white_label else "login_failed"}
                placeholders = {"msg": err.message}
                # The token is spent or expired: show a fresh QR code.
                try:
                    await self._async_request_qr(self._user_code)
                except CloudError as qr_err:
                    return self.async_abort(
                        reason="cannot_get_qr", description_placeholders={"msg": qr_err.message}
                    )
            else:
                return await self._async_load_devices()
        return self.async_show_form(
            step_id="scan",
            data_schema=probatio.Schema(
                {
                    probatio.Optional("qr_code"): QrCodeSelector(
                        QrCodeSelectorConfig(
                            data=f"{QR_PREFIX}{self._qr_token}",
                            scale=5,
                            error_correction_level=QrErrorCorrectionLevel.QUARTILE,
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_pick_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick the heat pump from the account's devices."""
        if user_input is not None:
            device = self._devices[user_input[CONF_CLOUD_DEVICE]]
            self._device = device
            _LOGGER.debug("Cloud device %s selected", device.id)
            await self.async_set_unique_id(device.id)
            if self.source == SOURCE_RECONFIGURE:
                self._abort_if_unique_id_mismatch()
            else:
                self._abort_if_unique_id_configured()
            return await self.async_step_discover()

        state = await self._async_state_labels()
        options = [
            SelectOptionDict(
                value=device.id,
                label=" — ".join(
                    filter(
                        None,
                        (
                            device.name,
                            device.product_name,
                            state["online" if device.online else "offline"],
                        ),
                    )
                ),
            )
            for device in sorted(
                self._devices.values(), key=lambda d: (not d.online, d.name.lower())
            )
        ]
        suggested: dict[str, Any] = {}
        if self.source == SOURCE_RECONFIGURE:
            configured = self._get_reconfigure_entry().data[CONF_DEVICE_ID]
            if configured in self._devices:
                suggested[CONF_CLOUD_DEVICE] = configured
        elif len(options) == 1:
            suggested[CONF_CLOUD_DEVICE] = options[0]["value"]
        return self.async_show_form(
            step_id="pick_device",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {
                        probatio.Required(CONF_CLOUD_DEVICE): SelectSelector(
                            SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST)
                        )
                    }
                ),
                suggested,
            ),
        )

    async def async_step_discover(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Look for the selected device on the local network (UDP broadcast)."""
        device = self._device
        if device is None:
            return self.async_abort(reason="unknown")
        # Always show the progress step first: when called from pick_device, returning
        # progress_done directly (the scan can finish at once, e.g. on a socket error) would
        # make the flow manager re-submit pick_device's input to the next step.
        if self._discover_task is None or not self._discover_task.done():
            if self._discover_task is None:
                self._discover_task = self.hass.async_create_task(
                    self._async_find_on_lan(device.id)
                )
            return self.async_show_progress(
                step_id="discover",
                progress_action="discover",
                progress_task=self._discover_task,
                description_placeholders={"name": device.name},
            )
        self._lan = self._discover_task.result()
        self._discover_task = None
        return self.async_show_progress_done(
            next_step_id="reconfigure_confirm" if self.source == SOURCE_RECONFIGURE else "confirm"
        )

    async def _async_request_qr(self, user_code: str) -> None:
        """Request a QR login token (raises CloudError)."""
        if self._cloud is None:
            self._cloud = CloudLogin()
        self._qr_token = await self.hass.async_add_executor_job(
            self._cloud.request_qr_token, user_code
        )
        self._user_code = user_code

    async def _async_load_devices(self) -> ConfigFlowResult:
        """Read the account's devices, then forget the tokens."""
        login_info, self._login_info = self._login_info, None
        if login_info is None:
            return self.async_abort(reason="unknown")
        try:
            devices = await self.hass.async_add_executor_job(
                list_devices, login_info, self._user_code
            )
        except CloudError as err:
            _LOGGER.debug("Listing the cloud devices failed (code %s)", err.code or "-")
            return self.async_abort(
                reason="cannot_list_devices", description_placeholders={"msg": err.message}
            )
        if not devices:
            return self.async_abort(reason="no_devices")
        self._devices = {device.id: device for device in devices}
        return await self.async_step_pick_device()

    async def _async_find_on_lan(self, device_id: str) -> LanDevice:
        """Run the LAN scan (shared with runtime rediscovery); failures leave the host empty."""
        return await async_find_on_lan(
            self.hass, device_id, timeout=LAN_DISCOVERY_TIMEOUT, scan=find_on_lan
        )

    async def _async_state_labels(self) -> dict[str, str]:
        """Return the translated online / offline labels for the device list."""
        translations = await async_get_translations(
            self.hass, self.hass.config.language, "selector", {DOMAIN}
        )
        prefix = f"component.{DOMAIN}.selector.cloud_device_state.options"
        return {
            state: translations.get(f"{prefix}.{state}", state) for state in ("online", "offline")
        }

    def _cloud_suggestions(self) -> dict[str, Any]:
        """Suggested form values from the selected cloud device and the LAN scan."""
        device, lan = self._device, self._lan
        if device is None:
            return {}
        suggested: dict[str, Any] = {
            CONF_DEVICE_ID: device.id,
            CONF_LOCAL_KEY: device.local_key,
            SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: lan.protocol if lan else PROTOCOL_AUTO},
        }
        if lan is not None and lan.host:
            suggested[CONF_HOST] = lan.host
        if model := guess_model(device):
            suggested[CONF_MODEL] = model
        return suggested


class AdlarOptionsFlow(OptionsFlowWithReload):
    """Options: connection plus the smart-feature sections relevant for the model."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options form."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if reason := self._rejected_price_entity(user_input):
                errors["base"] = f"price_entity_{reason}"
            else:
                return self.async_create_entry(data={**self.config_entry.options, **user_input})
        profile = get_profile(self.config_entry.data[CONF_MODEL])
        installation: dict[Any, Any] = {}
        if profile.dhw_optional:
            installation[probatio.Optional(SECTION_INSTALLATION)] = section(
                probatio.Schema(
                    {probatio.Optional(CONF_HOT_WATER_TANK, default=True): BooleanSelector()}
                ),
                SectionConfig(collapsed=False),
            )
        # the hot water options only apply while the unit heats a tank (stored value; a
        # change takes effect after the reload that saving the options triggers)
        features = profile.features
        if not dhw_enabled(profile, self.config_entry.options):
            features = features - {"dhw"}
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
                **installation,
                **smart_option_sections(self.hass, features),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, {**self.config_entry.options, **(user_input or {})}
            ),
            errors=errors,
        )

    def _rejected_price_entity(self, user_input: Mapping[str, Any]) -> str | None:
        """``export`` / ``gas`` when the selected price entity cannot be an import price."""
        sources = user_input.get(SECTION_SOURCES)
        if not isinstance(sources, Mapping):
            return None
        entity_id = sources.get(source_option(SOURCE_PRICE))
        if not isinstance(entity_id, str) or not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        return rejected_price_entity(entity_id, state.attributes if state else {})
