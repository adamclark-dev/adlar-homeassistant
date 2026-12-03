"""Tests for the Smart Life / Tuya Smart QR sign-in in the config and reconfigure flows.

tuya_sharing (``LoginControl`` / ``Manager``) and ``tinytuya.find_device`` are replaced at the
library boundary, so no network or UDP traffic happens; the connection test at the end runs
against the fake tinytuya device of ``conftest``.
"""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass
import logging
import threading
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.helpers import config_validation as cv
import probatio
import pytest

from custom_components.adlar_heatpump.cloud import (
    TUYA_CLIENT_ID,
    TUYA_SCHEMA,
    CloudDevice,
    guess_model,
)
from custom_components.adlar_heatpump.const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PROTOCOL_VERSION,
    DOMAIN,
    SECTION_ADVANCED,
)
from custom_components.adlar_heatpump.discovery import LanDevice, protocol_from_version

from .conftest import DEVICE_ID, HOST, LOCAL_KEY, FakeTuya, make_entry, wait_for

USER_CODE = "AbCd123"
NEW_KEY = "fedcba9876543210"
NEW_HOST = "192.168.1.77"

LOGIN_INFO: dict[str, Any] = {
    "access_token": "secret-access",
    "refresh_token": "secret-refresh",
    "expire_time": 7200,
    "uid": "eu123",
    "terminal_id": "terminal-1",
    "endpoint": "https://apigw.tuyaeu.com",
    "username": "user@example.com",
    "t": 1_700_000_000_000,
}


def _device(
    dev_id: str = DEVICE_ID,
    *,
    name: str = "Warmtepomp",
    local_key: str | None = LOCAL_KEY,
    product_name: str = "Adlar Aurora II",
    product_id: str = "aurora01",
    category: str = "rs",
    online: bool = True,
    sub: bool = False,
) -> SimpleNamespace:
    """A tuya_sharing CustomerDevice stand-in (missing local_key = attribute absent)."""
    device = SimpleNamespace(
        id=dev_id,
        name=name,
        product_name=product_name,
        product_id=product_id,
        category=category,
        online=online,
        sub=sub,
        ip="203.0.113.10",  # WAN address from the cloud, must never be used
    )
    if local_key is not None:
        device.local_key = local_key
    return device


@dataclass
class CloudMocks:
    """Mocks at the tuya_sharing / tinytuya boundary."""

    login: MagicMock
    manager_cls: MagicMock
    manager: MagicMock
    find_device: MagicMock


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Do not set up the entry after the flow."""
    with patch("custom_components.adlar_heatpump.async_setup_entry", return_value=True) as mock:
        yield mock


@pytest.fixture
def cloud() -> Generator[CloudMocks]:
    """Patch the Smart Life cloud and the LAN scan."""
    login = MagicMock()
    login.qr_code.return_value = {"success": True, "result": {"qrcode": "token-1"}}
    login.login_result.return_value = (True, dict(LOGIN_INFO))
    manager = MagicMock()
    manager.device_map = {
        DEVICE_ID: _device(),
        "plug1": _device(
            "plug1", name="Plug", local_key="k2", product_name="Smart plug", online=False
        ),
    }
    find = MagicMock(
        return_value={
            "ip": HOST,
            "version": 3.3,
            "id": DEVICE_ID,
            "product_id": "aurora01",
            "data": {},
        }
    )
    with (
        patch("custom_components.adlar_heatpump.cloud.LoginControl", return_value=login),
        patch(
            "custom_components.adlar_heatpump.cloud.Manager", return_value=manager
        ) as manager_cls,
        patch("custom_components.adlar_heatpump.discovery.tinytuya.find_device", find),
    ):
        yield CloudMocks(login, manager_cls, manager, find)


def _suggested(result: dict[str, Any]) -> dict[str, Any]:
    """Suggested values of a form (one level of sections)."""

    def _value(key: Any) -> Any:
        return (getattr(key, "description", None) or {}).get("suggested_value")

    values: dict[str, Any] = {}
    for key, val in result["data_schema"].schema.items():
        if isinstance(val, section):
            values[str(key)] = {str(k): _value(k) for k in val.schema.schema}
        else:
            values[str(key)] = _value(key)
    return values


def _qr_data(result: dict[str, Any]) -> str:
    selector = next(iter(result["data_schema"].schema.values()))
    return str(selector.config["data"])


def _device_options(result: dict[str, Any]) -> list[dict[str, str]]:
    selector = next(iter(result["data_schema"].schema.values()))
    return list(selector.config["options"])


async def _to_scan(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cloud"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": f" {USER_CODE} "}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "scan"
    return result


async def _discover(hass: HomeAssistant, result: dict[str, Any], dev_id: str) -> dict[str, Any]:
    """Pick a device and let the LAN scan (progress step) finish."""
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device": dev_id})
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["step_id"] == "discover"
    assert result["progress_action"] == "discover"
    await hass.async_block_till_done()
    return await hass.config_entries.flow.async_configure(result["flow_id"])


async def _to_confirm(hass: HomeAssistant) -> dict[str, Any]:
    result = await _to_scan(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "pick_device"
    result = await _discover(hass, result, DEVICE_ID)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm"
    return result


async def test_cloud_happy_path(
    hass: HomeAssistant, aurora_fake: FakeTuya, cloud: CloudMocks
) -> None:
    """Menu -> user code -> scan -> pick -> LAN scan -> pre-filled form -> entry."""
    result = await _to_scan(hass)
    cloud.login.qr_code.assert_called_once_with(TUYA_CLIENT_ID, TUYA_SCHEMA, USER_CODE)
    assert _qr_data(result) == "tuyaSmart--qrLogin?token=token-1"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pick_device"
    cloud.login.login_result.assert_called_once_with("token-1", TUYA_CLIENT_ID, USER_CODE)
    args = cloud.manager_cls.call_args.args
    assert args[:4] == (TUYA_CLIENT_ID, USER_CODE, "terminal-1", "https://apigw.tuyaeu.com")
    assert args[4] == {
        "t": LOGIN_INFO["t"],
        "uid": "eu123",
        "expire_time": 7200,
        "access_token": "secret-access",
        "refresh_token": "secret-refresh",
    }
    cloud.manager.update_device_cache.assert_called_once()
    cloud.manager.refresh_mq.assert_not_called()
    options = _device_options(result)
    assert [option["value"] for option in options] == [DEVICE_ID, "plug1"]  # online first
    assert options[0]["label"] == "Warmtepomp — Adlar Aurora II — online"
    assert options[1]["label"] == "Plug — Smart plug — offline"

    result = await _discover(hass, result, DEVICE_ID)
    assert result["step_id"] == "confirm"
    cloud.find_device.assert_called_once_with(dev_id=DEVICE_ID)
    assert result["description_placeholders"] == {"name": "Warmtepomp"}
    assert _suggested(result) == {
        CONF_HOST: HOST,
        CONF_DEVICE_ID: DEVICE_ID,
        CONF_LOCAL_KEY: LOCAL_KEY,
        CONF_MODEL: "aurora",
        SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.3"},
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: HOST,
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_LOCAL_KEY: LOCAL_KEY,
            CONF_MODEL: "aurora",
            SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.3"},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Adlar Aurora II"
    assert result["result"].unique_id == DEVICE_ID
    # Only local connection data: no cloud tokens or user code are stored.
    assert result["data"] == {
        CONF_HOST: HOST,
        CONF_DEVICE_ID: DEVICE_ID,
        CONF_LOCAL_KEY: LOCAL_KEY,
        CONF_MODEL: "aurora",
        CONF_PROTOCOL_VERSION: "3.3",
    }
    assert "secret" not in repr(result["result"].as_dict())


async def test_cloud_qr_request_failure(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """A failed QR request shows the cloud message; the user can retry."""
    cloud.login.qr_code.return_value = {"success": False, "code": 1004, "msg": "sign invalid"}
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": USER_CODE}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cloud"
    assert result["errors"] == {"base": "cannot_get_qr"}
    assert result["description_placeholders"] == {"msg": "sign invalid"}

    cloud.login.qr_code.return_value = {"success": True, "result": {"qrcode": "token-1"}}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": USER_CODE}
    )
    assert result["step_id"] == "scan"


async def test_cloud_qr_request_network_error(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """A network error while requesting the QR code maps to the same form error."""
    cloud.login.qr_code.side_effect = OSError("no route")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": USER_CODE}
    )
    assert result["errors"] == {"base": "cannot_get_qr"}
    assert result["description_placeholders"] == {"msg": "no route"}


async def test_cloud_login_failure_new_qr(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """A login that was not confirmed shows an error and a fresh QR code."""
    result = await _to_scan(hass)
    cloud.login.qr_code.return_value = {"success": True, "result": {"qrcode": "token-2"}}
    cloud.login.login_result.return_value = (
        False,
        {"success": False, "code": 1010, "msg": "token invalid"},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "scan"
    assert result["errors"] == {"base": "login_failed"}
    assert result["description_placeholders"] == {"msg": "token invalid"}
    assert _qr_data(result) == "tuyaSmart--qrLogin?token=token-2"

    cloud.login.login_result.return_value = (True, dict(LOGIN_INFO))
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "pick_device"
    cloud.login.login_result.assert_called_with("token-2", TUYA_CLIENT_ID, USER_CODE)


async def test_cloud_login_failure_qr_refresh_fails(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """When no new QR code can be fetched after a failed login, the flow aborts."""
    result = await _to_scan(hass)
    cloud.login.login_result.return_value = (False, {"success": False, "msg": "expired"})
    cloud.login.qr_code.return_value = {"success": False, "msg": "rate limited"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_get_qr"


async def test_cloud_white_label_app(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """Accounts of branded apps get a dedicated error, at login and at the QR request."""
    result = await _to_scan(hass)
    cloud.login.login_result.return_value = (
        False,
        {"success": False, "code": 1106, "msg": "Please use the designated APP to scan the code"},
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "scan"
    assert result["errors"] == {"base": "white_label_app"}

    cloud.login.qr_code.return_value = {
        "success": False,
        "msg": "Please use the designated APP",
    }
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": USER_CODE}
    )
    assert result["step_id"] == "cloud"
    assert result["errors"] == {"base": "white_label_app"}


async def test_cloud_no_usable_devices(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """Devices without local key, sub-devices and hubs are filtered; none left aborts."""
    cloud.manager.device_map = {
        "nokey": _device("nokey", local_key=None),
        "emptykey": _device("emptykey", local_key=""),
        "sub": _device("sub", sub=True),
        "hub": _device("hub", category="wg2"),
    }
    result = await _to_scan(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices"


async def test_cloud_listing_fails(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """A failing device query aborts with the cloud message."""
    cloud.manager.update_device_cache.side_effect = RuntimeError("server busy")
    result = await _to_scan(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_list_devices"
    assert result["description_placeholders"] == {"msg": "server busy"}


@pytest.mark.parametrize(
    "find_kwargs",
    [
        {"return_value": {"ip": None, "version": None, "id": None, "product_id": None, "data": {}}},
        {"side_effect": TimeoutError},
        {"side_effect": OSError("address in use")},
    ],
    ids=["not_found", "timeout", "os_error"],
)
async def test_cloud_discovery_without_result(
    hass: HomeAssistant, cloud: CloudMocks, find_kwargs: dict[str, Any]
) -> None:
    """When the LAN scan finds nothing, the host stays empty and the protocol is auto."""
    cloud.find_device.configure_mock(**find_kwargs)
    result = await _to_confirm(hass)
    suggested = _suggested(result)
    assert suggested[CONF_HOST] is None
    assert suggested[CONF_DEVICE_ID] == DEVICE_ID
    assert suggested[CONF_LOCAL_KEY] == LOCAL_KEY
    assert suggested[SECTION_ADVANCED] == {CONF_PROTOCOL_VERSION: "auto"}


async def test_cloud_discovery_protocol_and_unknown_model(
    hass: HomeAssistant, cloud: CloudMocks
) -> None:
    """The broadcast version becomes the protocol; an unclear product preselects no model."""
    cloud.manager.device_map = {DEVICE_ID: _device(product_name="Heat pump")}
    cloud.find_device.return_value = {"ip": HOST, "version": "3.5", "id": DEVICE_ID, "data": {}}
    result = await _to_confirm(hass)
    suggested = _suggested(result)
    assert suggested[CONF_MODEL] is None
    assert suggested[SECTION_ADVANCED] == {CONF_PROTOCOL_VERSION: "3.5"}


@pytest.mark.parametrize(
    ("product_name", "product_id", "model"),
    [
        ("Adlar Aurora II", "x1", "aurora"),
        ("Fjord Pro", "x2", "fjord_pro"),
        ("Hot water heat pump", "f18e1s", "fjord_pro"),
        ("Adlar Fjord", "x3", "fjord"),
        ("Heat pump", "x4", None),
        ("", "", None),
    ],
)
def test_guess_model(product_name: str, product_id: str, model: str | None) -> None:
    """The model is only preselected when the product names it."""
    device = CloudDevice(
        id=DEVICE_ID,
        name="x",
        local_key=LOCAL_KEY,
        product_name=product_name,
        product_id=product_id,
        category="rs",
        online=True,
    )
    assert guess_model(device) == model


@pytest.mark.parametrize(
    ("version", "protocol"),
    [(3.3, "3.3"), ("3.4", "3.4"), (3.5, "3.5"), (3.1, "auto"), (None, "auto"), ("x", "auto")],
)
def test_protocol_from_version(version: Any, protocol: str) -> None:
    """Broadcast versions map to the protocol options."""
    assert protocol_from_version(version) == protocol


async def test_cloud_already_configured(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """Picking a device that is already set up aborts before the LAN scan."""
    make_entry().add_to_hass(hass)
    result = await _to_scan(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device": DEVICE_ID}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    cloud.find_device.assert_not_called()


async def _reconfigure_to_pick(hass: HomeAssistant, entry: Any) -> dict[str, Any]:
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["cloud", "reconfigure_manual"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": USER_CODE}
    )
    assert result["step_id"] == "scan"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pick_device"
    return result


async def test_reconfigure_cloud_same_device(
    hass: HomeAssistant, aurora_fake: FakeTuya, cloud: CloudMocks
) -> None:
    """Reconfigure via sign-in fetches the new local key and address of the same device."""
    entry = make_entry()
    entry.add_to_hass(hass)
    cloud.manager.device_map = {
        DEVICE_ID: _device(local_key=NEW_KEY),
        "plug1": _device("plug1", local_key="k2", product_name="Plug"),
    }
    cloud.find_device.return_value = {"ip": NEW_HOST, "version": 3.4, "id": DEVICE_ID, "data": {}}

    result = await _reconfigure_to_pick(hass, entry)
    assert _suggested(result) == {"device": DEVICE_ID}
    result = await _discover(hass, result, DEVICE_ID)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_confirm"
    assert _suggested(result) == {
        CONF_HOST: NEW_HOST,
        CONF_LOCAL_KEY: NEW_KEY,
        CONF_MODEL: "aurora",
        SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.4"},
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: NEW_HOST,
            CONF_LOCAL_KEY: NEW_KEY,
            CONF_MODEL: "aurora",
            SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.4"},
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_LOCAL_KEY] == NEW_KEY
    assert entry.data[CONF_HOST] == NEW_HOST
    assert entry.data[CONF_PROTOCOL_VERSION] == "3.4"
    assert entry.data[CONF_DEVICE_ID] == DEVICE_ID
    assert entry.unique_id == DEVICE_ID


async def test_reconfigure_cloud_not_found_keeps_host(
    hass: HomeAssistant, cloud: CloudMocks
) -> None:
    """When the LAN scan finds nothing, the configured host and protocol are suggested."""
    entry = make_entry(version="3.3")
    entry.add_to_hass(hass)
    cloud.manager.device_map = {DEVICE_ID: _device(local_key=NEW_KEY)}
    cloud.find_device.return_value = {"ip": None, "version": None, "id": None, "data": {}}
    result = await _reconfigure_to_pick(hass, entry)
    result = await _discover(hass, result, DEVICE_ID)
    assert result["step_id"] == "reconfigure_confirm"
    assert _suggested(result) == {
        CONF_HOST: HOST,
        CONF_LOCAL_KEY: NEW_KEY,
        CONF_MODEL: "aurora",
        SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.3"},
    }


async def test_reconfigure_cloud_other_device_aborts(
    hass: HomeAssistant, cloud: CloudMocks
) -> None:
    """Choosing a different device than the configured one aborts the reconfigure."""
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await _reconfigure_to_pick(hass, entry)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device": "plug1"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data[CONF_LOCAL_KEY] == LOCAL_KEY
    cloud.find_device.assert_not_called()


def _serialize(result: dict[str, Any]) -> Any:
    """Serialise a form schema the way the frontend API does."""
    return probatio.to_field_list(result["data_schema"], custom_serializer=cv.custom_serializer)


async def test_cloud_forms_serialize(hass: HomeAssistant, cloud: CloudMocks) -> None:
    """Every sign-in form, including the QR code selector, serialises for the frontend."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "cloud"}
    )
    assert _serialize(result)[0]["name"] == "user_code"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"user_code": USER_CODE}
    )
    assert result["step_id"] == "scan"
    assert _serialize(result) == [
        {
            "name": "qr_code",
            "required": False,
            "optional": True,
            "selector": {
                "qr_code": {
                    "data": "tuyaSmart--qrLogin?token=token-1",
                    "scale": 5,
                    "error_correction_level": "quartile",
                }
            },
        }
    ]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "pick_device"
    assert _serialize(result)[0]["selector"]["select"]["options"][0]["value"] == DEVICE_ID
    result = await _discover(hass, result, DEVICE_ID)
    assert result["step_id"] == "confirm"
    names = [field["name"] for field in _serialize(result)]
    assert names == [CONF_HOST, CONF_DEVICE_ID, CONF_LOCAL_KEY, CONF_MODEL, SECTION_ADVANCED]


async def test_cloud_secrets_not_logged(
    hass: HomeAssistant,
    aurora_fake: FakeTuya,
    cloud: CloudMocks,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Tokens and local keys never reach the log, even at debug level."""
    caplog.set_level(logging.DEBUG)
    result = await _to_confirm(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: HOST,
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_LOCAL_KEY: LOCAL_KEY,
            CONF_MODEL: "aurora",
            SECTION_ADVANCED: {CONF_PROTOCOL_VERSION: "3.3"},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    for secret in ("secret-access", "secret-refresh", LOCAL_KEY, "k2", "token-1"):
        assert secret not in caplog.text
    # The SDK logs decrypted responses at debug level: it must stay silenced.
    assert logging.getLogger("tuya_sharing").getEffectiveLevel() == logging.CRITICAL


@pytest.fixture
def blocking_scan() -> Generator[threading.Event]:
    """Replace the LAN scan by one that blocks until the test releases it."""
    release = threading.Event()

    def _find(device_id: str) -> LanDevice:
        release.wait(5)
        return LanDevice(NEW_HOST, "3.4")

    with patch("custom_components.adlar_heatpump.config_flow.find_on_lan", _find):
        yield release
    release.set()


async def test_cloud_discovery_times_out(
    hass: HomeAssistant, cloud: CloudMocks, blocking_scan: threading.Event
) -> None:
    """A scan that outlives the discovery timeout leaves the host empty."""
    with patch("custom_components.adlar_heatpump.config_flow.LAN_DISCOVERY_TIMEOUT", 0.05):
        result = await _to_scan(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"device": DEVICE_ID}
        )
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        flow_id = result["flow_id"]
        await wait_for(lambda: hass.config_entries.flow.async_get(flow_id)["step_id"] == "confirm")
    result = await hass.config_entries.flow.async_configure(flow_id)
    assert result["step_id"] == "confirm"
    assert _suggested(result)[CONF_HOST] is None
    assert _suggested(result)[SECTION_ADVANCED] == {CONF_PROTOCOL_VERSION: "auto"}
    blocking_scan.set()
    await hass.async_block_till_done()


async def test_cloud_abort_during_discovery(
    hass: HomeAssistant, cloud: CloudMocks, blocking_scan: threading.Event
) -> None:
    """Closing the dialog while scanning cancels the background task."""
    result = await _to_scan(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device": DEVICE_ID}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    flow_id = result["flow_id"]
    task = hass.config_entries.flow._progress[flow_id].async_get_progress_task()
    assert task is not None
    assert not task.done()

    hass.config_entries.flow.async_abort(flow_id)
    blocking_scan.set()
    await hass.async_block_till_done()
    assert task.cancelled()
    assert not hass.config_entries.flow.async_progress()
