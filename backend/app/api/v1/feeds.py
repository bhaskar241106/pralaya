"""Live real-time meteorological, seismic/GDACS hazard, and OSM geospatial endpoints."""

import asyncio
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
    fetch_point_weather_live,
    forward_geocode_place,
    locate_public_ip,
    reverse_geocode_osm,
)

router = APIRouter(tags=["live-feeds"])


@router.get("/feeds/public")
async def get_public_telemetry(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Unauthenticated live sector weather, GeoIP/reverse location, and global hazard counts."""
    location_source = "browser-gps"
    resolved_lat, resolved_lon = lat, lon
    city_label = ""

    if resolved_lat is None or resolved_lon is None:
        ip_loc = await locate_public_ip(settings=settings)
        if ip_loc:
            resolved_lat = ip_loc["latitude"]
            resolved_lon = ip_loc["longitude"]
            city_label = ip_loc["city"]
            location_source = ip_loc["source"]
        else:
            resolved_lat, resolved_lon = 16.5062, 80.6480
            city_label = "Andhra Pradesh Sector"
            location_source = "regional-anchor"

    async def _empty_geo() -> dict[str, str]:
        return {"district": city_label or "Live Sector", "display_name": city_label}

    geo_task = _empty_geo() if city_label else reverse_geocode_osm(
        resolved_lat, resolved_lon, settings=settings
    )
    point_weather, geo, hazards, ollama = await asyncio.gather(
        fetch_point_weather_live(resolved_lat, resolved_lon, settings=settings),
        geo_task,
        fetch_live_hazards(settings=settings),
        check_ollama_available(settings=settings),
    )
    if not city_label:
        city_label = geo.get("district") or geo.get("display_name", "Live Sector")
    return {
        "sector": {
            "latitude": round(resolved_lat, 4),
            "longitude": round(resolved_lon, 4),
            "label": city_label,
            "source": location_source,
        },
        "point_weather": point_weather,
        "live_hazards_count": len(hazards),
        "live_hazards": hazards[:8],
        "ollama": ollama,
    }


@router.get("/geospatial/locate")
async def forward_geocode(
    q: str = Query(..., min_length=2, max_length=160),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Forward geocode any spoken or typed location query using OSM Nominatim."""
    hit = await forward_geocode_place(q, settings=settings)
    if not hit:
        return {"found": False, "query": q}
    return {"found": True, **hit}


@router.get("/feeds/live")
async def get_live_feeds(
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return live AP Open-Meteo weather stations, USGS/GDACS hazards, and Ollama status."""
    stations, hazards, ollama = await asyncio.gather(
        fetch_ap_weather_stations(settings=settings),
        fetch_live_hazards(settings=settings),
        check_ollama_available(settings=settings),
    )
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
