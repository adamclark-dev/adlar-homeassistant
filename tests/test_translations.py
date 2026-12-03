"""Translation files are consistent and cover every translation key the integration uses."""

from __future__ import annotations

import json
from pathlib import Path
import re
import string
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adlar_heatpump.const import (
    DOMAIN,
    ISSUE_COMPRESSOR_PROTECTION,
    ISSUE_DEVICE_FAULT,
    ISSUE_DEVICE_UNREACHABLE,
    ISSUE_ELECTRIC_ONLY,
    ISSUE_INVALID_KEY,
)
from custom_components.adlar_heatpump.profiles.fjord import COMPRESSOR_PROTECTION_STATES

from .conftest import FakeTuya, make_entry, setup_entry

COMPONENT = Path(__file__).parent.parent / "custom_components" / DOMAIN
STRINGS: dict[str, Any] = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
LANGUAGES = ("en", "nl", "de", "fr")


def _translation(language: str) -> dict[str, Any]:
    path = COMPONENT / "translations" / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _flatten(data: Any, prefix: str = "") -> dict[str, str]:
    if isinstance(data, dict):
        out: dict[str, str] = {}
        for key, value in data.items():
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
        return out
    return {prefix: data}


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_en_matches_strings() -> None:
    """translations/en.json is a copy of strings.json."""
    assert _translation("en") == STRINGS


@pytest.mark.parametrize("language", LANGUAGES[1:])
def test_language_keys_and_placeholders(language: str) -> None:
    """Every language has exactly the keys and placeholders of strings.json."""
    reference = _flatten(STRINGS)
    other = _flatten(_translation(language))
    assert set(other) ^ set(reference) == set()
    mismatched = [
        key for key, text in reference.items() if _placeholders(text) != _placeholders(other[key])
    ]
    assert mismatched == []


def test_issue_and_exception_keys_exist() -> None:
    """Repair issue and exception translation keys used in the code exist."""
    issues = STRINGS["issues"]
    for key in (
        ISSUE_INVALID_KEY,
        ISSUE_ELECTRIC_ONLY,
        ISSUE_DEVICE_FAULT,
        ISSUE_DEVICE_UNREACHABLE,
    ):
        assert key in issues
    for state in COMPRESSOR_PROTECTION_STATES:
        assert f"{ISSUE_COMPRESSOR_PROTECTION}_{state}" in issues
    assert set(issues[ISSUE_ELECTRIC_ONLY]["fix_flow"]["abort"]) == {
        "device_unavailable",
        "not_confirmed",
    }

    pattern = re.compile(r'translation_key="([a-z0-9_]+)"')
    used = {
        key
        for path in COMPONENT.rglob("*.py")
        if "raise" in (source := path.read_text(encoding="utf-8"))
        for key in pattern.findall(source)
    }
    missing = {key for key in used if key not in STRINGS["exceptions"]}
    # translation_key="..." is also used for entities; those are checked below
    assert missing <= {key for platform in STRINGS["entity"].values() for key in platform}


def _registry_entries(hass: HomeAssistant, entry: MockConfigEntry) -> list[er.RegistryEntry]:
    return er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)


async def _assert_entity_keys(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entities = STRINGS["entity"]
    missing: list[str] = []
    for reg in _registry_entries(hass, entry):
        if reg.translation_key is None:
            continue
        platform = entities.get(reg.domain, {})
        if reg.translation_key not in platform:
            missing.append(f"{reg.domain}.{reg.translation_key}")
            continue
        options = (reg.capabilities or {}).get("options")
        if options:
            states = platform[reg.translation_key].get("state", {})
            missing.extend(
                f"{reg.domain}.{reg.translation_key}.state.{option}"
                for option in options
                if option not in states
            )
    assert missing == []


def _with_price(entry: MockConfigEntry) -> MockConfigEntry:
    return MockConfigEntry(
        domain=entry.domain,
        title=entry.title,
        unique_id=entry.unique_id,
        data=dict(entry.data),
        options={"sources": {"electricity_price_entity": "sensor.price"}},
    )


async def test_fjord_entity_keys(hass: HomeAssistant, fjord_fake: FakeTuya) -> None:
    """Every Fjord entity (incl. disabled ones) has its name and enum states translated."""
    hass.states.async_set("sensor.price", "0.25")
    entry = _with_price(make_entry("fjord_pro", "3.5"))
    await setup_entry(hass, entry)
    await _assert_entity_keys(hass, entry)


async def test_aurora_entity_keys(hass: HomeAssistant, aurora_fake: FakeTuya) -> None:
    """Every Aurora entity (incl. disabled ones) has its name and enum states translated."""
    hass.states.async_set("sensor.price", "0.25")
    entry = _with_price(make_entry("aurora", "3.3"))
    await setup_entry(hass, entry)
    await _assert_entity_keys(hass, entry)
