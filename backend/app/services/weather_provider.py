"""Public weather observation adapter using Open-Meteo with safe offline fallback."""

from dataclasses import dataclass

from app.config.settings import Settings, get_settings
from app.core.http import http_client
from app.schemas.common import GeoPoint


@dataclass(frozen=True)
class WeatherObservation:
    rainfall_mm_hr: float
    wind_speed_kmh: float
    temperature_c: float
    source: str
    is_simulated: bool


async def fetch_weather_context(
    coords: GeoPoint,
    settings: Settings | None = None,
) -> WeatherObservation:
    """Fetch current meteorological context from Open-Meteo when enabled, else fallback."""
    cfg = settings or get_settings()
    if not cfg.enable_live_weather:
        return WeatherObservation(
            rainfall_mm_hr=18.4,
            wind_speed_kmh=42.0,
            temperature_c=27.5,
            source="simulated-weather-baseline",
            is_simulated=True,
        )

    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": coords.latitude,
        "longitude": coords.longitude,
        "current": "temperature_2m,precipitation,wind_speed_10m",
    }
    try:
        async with http_client(timeout=5.0) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            current = resp.json().get("current", {})
            return WeatherObservation(
                rainfall_mm_hr=float(current.get("precipitation", 0.0)),
                wind_speed_kmh=float(current.get("wind_speed_10m", 0.0)),
                temperature_c=float(current.get("temperature_2m", 28.0)),
                source="open-meteo-public-api",
                is_simulated=False,
            )
    except Exception:
        return WeatherObservation(
            rainfall_mm_hr=0.0,
            wind_speed_kmh=0.0,
            temperature_c=28.0,
            source="open-meteo-offline-fallback",
            is_simulated=True,
        )
