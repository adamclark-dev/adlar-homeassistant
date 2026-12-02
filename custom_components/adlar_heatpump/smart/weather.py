"""Open-Meteo forecast fetch (HTTP part of lib/shared/services/weather-forecast-service.ts).

The URL building, parsing and cache fallback live in core/forecast/weather_advice.py.
"""

from __future__ import annotations

import asyncio
import logging

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..core.forecast.weather_advice import (
    HTTP_TIMEOUT_S,
    WeatherForecast,
    build_open_meteo_url,
    cached_forecast_fallback,
    parse_open_meteo_response,
)

_LOGGER = logging.getLogger(__name__)


async def async_fetch_forecast(
    hass: HomeAssistant,
    latitude: float | None,
    longitude: float | None,
    cached: WeatherForecast | None,
    now_ms: float,
) -> WeatherForecast | None:
    """Fetch the 48 h forecast; on failure return the cache while younger than 6 h."""
    url = build_open_meteo_url(latitude, longitude)
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(HTTP_TIMEOUT_S):
            response = await session.get(url)
            response.raise_for_status()
            data = await response.json()
        return parse_open_meteo_response(data, now_ms)
    except (TimeoutError, aiohttp.ClientError, KeyError, TypeError, ValueError) as err:
        _LOGGER.warning("Open-Meteo forecast fetch failed: %s", err)
        return cached_forecast_fallback(cached, now_ms)
