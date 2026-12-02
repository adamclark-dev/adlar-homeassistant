"""Supported heat pump models (data-only DPS definitions)."""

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
    "encode",
    "get_profile",
]
