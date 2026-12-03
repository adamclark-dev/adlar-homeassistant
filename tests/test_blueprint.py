"""The cheap-hours hot water blueprint loads with Home Assistant's automation blueprint schema."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from homeassistant.components.automation.config import (
    AUTOMATION_BLUEPRINT_SCHEMA,
    async_validate_config_item,
)
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.water_heater import STATE_HEAT_PUMP, STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.util.yaml import load_yaml_dict

from custom_components.adlar_heatpump.profiles.fjord import WORK_MODE_OPTIONS

BLUEPRINT = (
    Path(__file__).parent.parent
    / "blueprints"
    / "automation"
    / "adlar_heatpump"
    / "cheap_hours_hot_water.yaml"
)

# operation lists of water_heater.py: Fjord work modes + off; Aurora heat_pump / off
FJORD_MODES = {*(option.key for option in WORK_MODE_OPTIONS), STATE_OFF}
AURORA_MODES = {STATE_HEAT_PUMP, STATE_OFF}


def _blueprint() -> Blueprint:
    return Blueprint(
        load_yaml_dict(BLUEPRINT),
        path=str(BLUEPRINT),
        expected_domain="automation",
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )


def _select_options(blueprint: Blueprint, key: str) -> list[str]:
    selector: dict[str, Any] = blueprint.inputs[key]["selector"]["select"]
    return list(selector["options"])


def test_blueprint_schema() -> None:
    """The blueprint passes the automation blueprint schema and its own validation."""
    blueprint = _blueprint()
    assert blueprint.validate() is None
    assert blueprint.domain == "automation"
    assert set(blueprint.inputs) == {
        "cheap_hours_sensor",
        "water_heater",
        "cheap_mode",
        "normal_mode",
        "cheap_temperature",
    }
    assert blueprint.data["mode"] == "restart"


def test_blueprint_operation_modes_match_water_heater() -> None:
    """Every offered mode exists on a water heater of the integration."""
    blueprint = _blueprint()
    for key in ("cheap_mode", "normal_mode"):
        assert set(_select_options(blueprint, key)) <= FJORD_MODES | AURORA_MODES
    assert blueprint.inputs["cheap_mode"]["default"] == "boost"
    assert blueprint.inputs["normal_mode"]["default"] == "eco"
    assert {"boost", "eco"} <= FJORD_MODES


async def test_blueprint_instance_is_a_valid_automation(hass: HomeAssistant) -> None:
    """An automation using the blueprint validates after input substitution."""
    blueprint = _blueprint()
    inputs = BlueprintInputs(
        blueprint,
        {
            "use_blueprint": {
                "path": "adlar_heatpump/cheap_hours_hot_water.yaml",
                "input": {
                    "cheap_hours_sensor": "binary_sensor.adlar_fjord_pro_cheap_hours",
                    "water_heater": "water_heater.adlar_fjord_pro",
                    "cheap_temperature": 60,
                },
            }
        },
    )
    inputs.validate()
    config = inputs.async_substitute()
    assert config["triggers"][0]["entity_id"] == "binary_sensor.adlar_fjord_pro_cheap_hours"
    validated = await async_validate_config_item(hass, "cheap_hours", config)
    assert validated is not None
    assert validated.validation_status == "ok"
