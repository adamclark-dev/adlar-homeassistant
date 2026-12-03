"""Conservative estimate of the usable hot water in a domestic hot water tank.

Mixed-tank model: the whole tank is assumed to be at the measured temperature (no
stratification), and hot water is mixed with cold mains water down to the shower
temperature. A stratified tank usually holds more usable water than this estimate.

* litres at shower temperature = V × (T_tank − T_cold) / (T_shower − T_cold), when the tank
  is hotter than the shower temperature, otherwise 0;
* showers = floor(litres / (flow × minutes));
* stored energy (kWh) above cold water = V × 4.186 × (T_tank − T_cold) / 3600.

Pure logic, no Home Assistant imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

WATER_HEAT_CAPACITY_KJ_PER_L_K = 4.186


@dataclass(frozen=True, slots=True)
class HotWaterEstimate:
    """Usable hot water of a tank."""

    litres: float
    """Litres available at the shower temperature."""
    showers: int
    """Whole showers of ``flow × minutes`` litres."""
    stored_kwh: float
    """Heat stored above the cold water temperature (kWh)."""


def estimate_hot_water(
    tank_temp: float,
    tank_volume_l: float,
    cold_temp: float,
    shower_temp: float,
    shower_flow_lpm: float,
    shower_minutes: float,
) -> HotWaterEstimate | None:
    """Estimate the usable hot water; None for invalid (non-finite / non-positive) input."""
    values = (tank_temp, tank_volume_l, cold_temp, shower_temp, shower_flow_lpm, shower_minutes)
    if not all(math.isfinite(v) for v in values):
        return None
    if tank_volume_l <= 0 or shower_flow_lpm <= 0 or shower_minutes <= 0:
        return None
    if shower_temp <= cold_temp:
        return None
    litres = 0.0
    if tank_temp > shower_temp:
        litres = tank_volume_l * (tank_temp - cold_temp) / (shower_temp - cold_temp)
    showers = math.floor(litres / (shower_flow_lpm * shower_minutes))
    kj = tank_volume_l * WATER_HEAT_CAPACITY_KJ_PER_L_K * (tank_temp - cold_temp)
    stored = max(0.0, kj / 3600)
    return HotWaterEstimate(litres=litres, showers=showers, stored_kwh=stored)
