"""Supported heat pump models (data-only DPS definitions)."""

from collections.abc import Mapping
from typing import Any

from ..const import CONF_HOT_WATER_TANK, SECTION_INSTALLATION
from .aurora import AURORA
from .base import (
    ClimateDef,
    DpsDef,
    DpsValueError,
    EnumOption,
    IntervalEnergyDef,
    ModeComponents,
    ModeModel,
    Profile,
    WaterHeaterDef,
    decode,
    encode,
)
from .fjord import FJORD, FJORD_PRO

PROFILES: dict[str, Profile] = {
    AURORA.id: AURORA,
    FJORD_PRO.id: FJORD_PRO,
    FJORD.id: FJORD,
}


def get_profile(profile_id: str) -> Profile:
    """Return the profile for a model id (KeyError if unsupported)."""
    return PROFILES[profile_id]


def dhw_enabled(profile: Profile, options: Mapping[str, Any]) -> bool:
    """Whether the hot water side is used (entities, options, operating modes).

    Only profiles with both space heating and hot water (Aurora) have the "heats a hot water
    tank" option; it defaults to on. Hot-water-only profiles (Fjord) always use it.
    """
    if not profile.dhw_optional:
        return "dhw" in profile.features
    installation = options.get(SECTION_INSTALLATION)
    if not isinstance(installation, Mapping):
        return True
    return installation.get(CONF_HOT_WATER_TANK) is not False


__all__ = [
    "AURORA",
    "FJORD",
    "FJORD_PRO",
    "PROFILES",
    "ClimateDef",
    "DpsDef",
    "DpsValueError",
    "EnumOption",
    "IntervalEnergyDef",
    "ModeComponents",
    "ModeModel",
    "Profile",
    "WaterHeaterDef",
    "decode",
    "dhw_enabled",
    "encode",
    "get_profile",
]
