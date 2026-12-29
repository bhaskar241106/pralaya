"""Live real-time meteorological, seismic/GDACS hazard, and OSM geospatial endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.config.settings import Settings, get_settings
from app.schemas.api import UserProfile
from app.schemas.common import GeoPoint
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.live_feeds import (
    check_ollama_available,
    fetch_ap_weather_stations,
    fetch_live_hazards,
    fetch_live_osm_infrastructure,
    reverse_geocode_osm,
)

router = APIRouter(tags=["live-feeds"])


@router.get("/feeds/live")
async def get_live_feeds(
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return live AP Open-Meteo weather stations, USGS/GDACS hazards, and Ollama status."""
    stations = await fetch_ap_weather_stations(settings=settings)
    hazards = await fetch_live_hazards(settings=settings)
    ollama = await check_ollama_available(settings=settings)
    return {
        "weather_stations": stations,
        "live_hazards": hazards,
        "ollama": ollama,
        "live_weather_enabled": settings.enable_live_weather,
        "live_osm_enabled": settings.enable_live_osm,
    }


@router.get("/geospatial/reverse")
async def reverse_geocode(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Resolve real place and district name via OpenStreetMap Nominatim."""
    return await reverse_geocode_osm(lat, lon, settings=settings)


@router.get("/geospatial/live-assets")
async def get_live_osm_assets(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    radius_m: int = Query(default=5500, ge=500, le=20000),
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Query live OpenStreetMap Overpass infrastructure around any coordinates."""
    assets = await fetch_live_osm_infrastructure(
        GeoPoint(latitude=lat, longitude=lon),
        radius_meters=radius_m,
        settings=settings,
    )
    return {
        "count": len(assets),
        "source": "osm-overpass-live" if assets else "none-in-radius",
        "items": [a.model_dump() for a in assets],
    }
