"""Live public telemetry, OpenStreetMap Overpass, OSRM routing, and hazard feeds."""

import asyncio
import re
import time
from typing import Any

import httpx

from app.config.settings import Settings, get_settings
from app.core.http import http_client
from app.core.logging import get_logger
from app.geospatial.spatial import haversine_km
from app.schemas.common import GeoPoint
from app.schemas.intelligence import ExposedAsset

logger = get_logger(__name__)

AP_MONITOR_STATIONS: tuple[dict[str, Any], ...] = (
    {"name": "Vijayawada (NTR)", "lat": 16.5062, "lon": 80.6480},
    {"name": "Visakhapatnam", "lat": 17.6868, "lon": 83.2185},
    {"name": "Kakinada", "lat": 16.9891, "lon": 82.2475},
    {"name": "Guntur", "lat": 16.3067, "lon": 80.4365},
    {"name": "Tirupati", "lat": 13.6288, "lon": 79.4192},
)

_FEED_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL_SEC = 60.0


def _cache_get(key: str) -> Any | None:
    entry = _FEED_CACHE.get(key)
    if entry and (time.monotonic() - entry[0]) < _CACHE_TTL_SEC:
        return entry[1]
    return None


def _cache_set(key: str, val: Any) -> Any:
    _FEED_CACHE[key] = (time.monotonic(), val)
    return val


async def fetch_point_weather_live(
    lat: float,
    lon: float,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Fetch real-time weather & global river flood discharge from Open-Meteo APIs."""
    cfg = settings or get_settings()
    if not cfg.enable_live_weather or cfg.app_env == "test":
        return {
            "temperature_c": 27.5,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 14.0,
            "wind_gusts_kmh": 22.0,
            "pressure_hpa": 1009.0,
            "next_3h_rain_mm": 0.0,
            "river_discharge_m3s": 0.0,
            "source": "offline-test-baseline",
            "is_live": False,
        }

    wx_url = "https://api.open-meteo.com/v1/forecast"
    wx_params = {
        "latitude": lat,
        "longitude": lon,
        "current": (
            "temperature_2m,precipitation,rain,wind_speed_10m,wind_gusts_10m,surface_pressure"
        ),
        "hourly": "precipitation",
        "forecast_days": 1,
    }
    flood_url = "https://flood-api.open-meteo.com/v1/flood"
    flood_params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "river_discharge",
        "forecast_days": 2,
    }

    async def _get_wx(client: httpx.AsyncClient) -> dict[str, Any]:
        r = await client.get(wx_url, params=wx_params)
        r.raise_for_status()
        return r.json()

    async def _get_flood(client: httpx.AsyncClient) -> dict[str, Any] | None:
        try:
            r = await client.get(flood_url, params=flood_params)
            r.raise_for_status()
            return r.json()
        except Exception:
            return None

    try:
        async with http_client(timeout=6.0) as client:
            payload, flood_payload = await asyncio.gather(_get_wx(client), _get_flood(client))
            curr = payload.get("current") or {}
            hourly_rain = (payload.get("hourly") or {}).get("precipitation") or []
            next_3h = round(sum(float(x or 0.0) for x in hourly_rain[:3]), 2)
            discharges = ((flood_payload or {}).get("daily") or {}).get("river_discharge") or []
            discharge_val = round(float(discharges[0] or 0.0), 2) if discharges else 0.0
            return {
                "temperature_c": float(curr.get("temperature_2m", 0.0)),
                "precipitation_mm": float(curr.get("precipitation", 0.0)),
                "wind_speed_kmh": float(curr.get("wind_speed_10m", 0.0)),
                "wind_gusts_kmh": float(curr.get("wind_gusts_10m", 0.0)),
                "pressure_hpa": float(curr.get("surface_pressure", 1010.0)),
                "next_3h_rain_mm": next_3h,
                "river_discharge_m3s": discharge_val,
                "source": "open-meteo-live+glofas",
                "is_live": True,
            }
    except Exception:
        return {
            "temperature_c": 28.0,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 0.0,
            "wind_gusts_kmh": 0.0,
            "pressure_hpa": 1010.0,
            "next_3h_rain_mm": 0.0,
            "river_discharge_m3s": 0.0,
            "source": "open-meteo-unreachable",
            "is_live": False,
        }


async def fetch_ap_weather_stations(settings: Settings | None = None) -> list[dict[str, Any]]:
    """Fetch live weather across 5 Andhra Pradesh monitoring cities in parallel."""
    cached = _cache_get("ap_weather")
    if cached is not None:
        return cached

    results = await asyncio.gather(
        *[
            fetch_point_weather_live(s["lat"], s["lon"], settings=settings)
            for s in AP_MONITOR_STATIONS
        ]
    )
    stations = [
        {**station, **weather}
        for station, weather in zip(AP_MONITOR_STATIONS, results, strict=True)
    ]
    if any(s.get("is_live") for s in stations):
        _cache_set("ap_weather", stations)
    return stations


async def fetch_live_hazards(settings: Settings | None = None) -> list[dict[str, Any]]:
    """Fetch live seismic & multi-hazard feeds concurrently (USGS + GDACS + NASA EONET)."""
    cfg = settings or get_settings()
    if not cfg.enable_live_hazard_feeds or cfg.app_env == "test":
        return []

    cached = _cache_get("live_hazards")
    if cached is not None:
        return cached

    events: list[dict[str, Any]] = []
    async with http_client(timeout=8.0) as client:
        async def _pull_usgs() -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            try:
                r = await client.get(
                    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
                )
                r.raise_for_status()
                for feat in r.json().get("features", [])[:10]:
                    props = feat.get("properties", {})
                    coords = feat.get("geometry", {}).get("coordinates", [0, 0])
                    out.append(
                        {
                            "id": str(feat.get("id", "")),
                            "title": str(props.get("title", "Seismic Event")),
                            "place": str(props.get("place", "")),
                            "hazard_type": "seismic",
                            "magnitude": props.get("mag"),
                            "latitude": float(coords[1]),
                            "longitude": float(coords[0]),
                            "time_ms": props.get("time"),
                            "url": props.get("url", ""),
                            "source": "usgs-live",
                        }
                    )
            except Exception as exc:
                logger.debug("usgs_feed_unavailable", error=str(exc))
            return out

        async def _pull_gdacs() -> list[dict[str, Any]]:
            # GDACS GeoJSON search endpoint requires query params; use official v1 search
            out: list[dict[str, Any]] = []
            try:
                r = await client.get(
                    "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH",
                    params={"eventlist": "EQ,TC,FL", "alertlevel": "Orange;Red"},
                    headers={"Accept": "application/json"},
                )
                if r.status_code != 200:
                    return out
                for feat in r.json().get("features", [])[:8]:
                    props = feat.get("properties", {})
                    coords = feat.get("geometry", {}).get("coordinates", [0, 0])
                    if isinstance(coords, list) and len(coords) >= 2 and isinstance(
                        coords[0], int | float
                    ):
                        out.append(
                            {
                                "id": f"gdacs-{props.get('eventid', '')}",
                                "title": str(
                                    props.get("name") or props.get("eventname") or "GDACS Alert"
                                ),
                                "place": str(props.get("country", "")),
                                "hazard_type": str(props.get("eventtype", "alert")).lower(),
                                "alert_level": str(props.get("alertlevel", "")),
                                "latitude": float(coords[1]),
                                "longitude": float(coords[0]),
                                "source": "gdacs-live",
                            }
                        )
            except Exception as exc:
                logger.debug("gdacs_feed_unavailable", error=str(exc))
            return out

        async def _pull_eonet() -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            try:
                r = await client.get(
                    "https://eonet.gsfc.nasa.gov/api/v3/events",
                    params={"status": "open", "limit": 8},
                )
                r.raise_for_status()
                for ev in r.json().get("events", [])[:8]:
                    geoms = ev.get("geometry", [])
                    if not geoms:
                        continue
                    pt = geoms[-1].get("coordinates", [])
                    if isinstance(pt, list) and len(pt) >= 2 and isinstance(pt[0], int | float):
                        cats = ev.get("categories", [])
                        cat = str(cats[0].get("title", "hazard")) if cats else "hazard"
                        out.append(
                            {
                                "id": f"eonet-{ev.get('id', '')}",
                                "title": str(ev.get("title", "NASA EONET Event")),
                                "place": cat,
                                "hazard_type": cat.lower(),
                                "latitude": float(pt[1]),
                                "longitude": float(pt[0]),
                                "source": "nasa-eonet-live",
                            }
                        )
            except Exception as exc:
                logger.debug("eonet_feed_unavailable", error=str(exc))
            return out

        usgs_rows, gdacs_rows, eonet_rows = await asyncio.gather(
            _pull_usgs(), _pull_gdacs(), _pull_eonet()
        )
        events = [*usgs_rows, *gdacs_rows, *eonet_rows]

    # Never cache an empty failure list so subsequent loads can recover immediately
    if events:
        _cache_set("live_hazards", events)
    return events


async def _query_overpass_elements(
    lat: float,
    lon: float,
    radius_meters: int,
) -> list[dict[str, Any]]:
    query = f"""
    [out:json][timeout:10];
    (
      node["amenity"~"hospital|clinic|doctors|fire_station|police|school"](around:{radius_meters},{lat},{lon});
      way["amenity"~"hospital|clinic|fire_station|school"](around:{radius_meters},{lat},{lon});
      node["power"="substation"](around:{radius_meters},{lat},{lon});
      way["power"="substation"](around:{radius_meters},{lat},{lon});
      way["bridge"="yes"]["highway"~"primary|secondary|trunk|motorway"](around:{radius_meters},{lat},{lon});
      way["waterway"~"canal|river|drain"](around:{radius_meters},{lat},{lon});
    );
    out center 30;
    """
    mirrors = (
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    )
    async with http_client(timeout=10.0) as client:
        for endpoint in mirrors:
            try:
                resp = await client.post(
                    endpoint,
                    data={"data": query},
                    headers={"User-Agent": "PRALAYA-X-DisasterIntel/0.2"},
                )
                resp.raise_for_status()
                return list(resp.json().get("elements", []))
            except Exception as exc:
                logger.debug("overpass_mirror_failed", endpoint=endpoint, error=str(exc))
    return []


async def fetch_live_osm_infrastructure(
    coords: GeoPoint,
    *,
    radius_meters: int = 5500,
    settings: Settings | None = None,
) -> list[ExposedAsset]:
    """Query OpenStreetMap Overpass mirrors with auto-expanding radius for sparse areas."""
    cfg = settings or get_settings()
    if not cfg.enable_live_osm or cfg.app_env == "test":
        return []

    cache_key = f"osm:{round(coords.latitude, 3)}:{round(coords.longitude, 3)}:{radius_meters}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    elements = await _query_overpass_elements(coords.latitude, coords.longitude, radius_meters)
    # Auto-expand to 18 km when rural/sparse coordinates have fewer than 2 mapped assets
    if len(elements) < 2 and radius_meters < 18000:
        elements = await _query_overpass_elements(coords.latitude, coords.longitude, 18000)
    if not elements:
        return []

    assets: list[ExposedAsset] = []
    seen_names: set[str] = set()
    for el in elements:
        if not isinstance(el, dict):
            continue
        tags = el.get("tags") or {}
        center = el.get("center") or {}
        lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
        lon = el.get("lon") if el.get("lon") is not None else center.get("lon")
        if lat is None or lon is None:
            continue

        amenity = tags.get("amenity", "")
        power = tags.get("power", "")
        waterway = tags.get("waterway", "")
        bridge = tags.get("bridge", "")
        name = tags.get("name") or tags.get("ref")

        if amenity in {"hospital", "clinic"}:
            asset_type, dept = "hospital", "health_intelligence"
            default_name = "Mapped Medical Facility (OSM)"
        elif amenity in {"fire_station", "police"}:
            asset_type, dept = "emergency_station", "home_and_public_safety"
            default_name = f"{amenity.replace('_', ' ').title()} (OSM)"
        elif amenity == "school":
            asset_type, dept = "relief_shelter", "municipal_administration"
            default_name = "School Shelter Facility (OSM)"
        elif power == "substation":
            asset_type, dept = "power_substation", "energy_intelligence"
            default_name = "Power Grid Substation (OSM)"
        elif bridge == "yes":
            asset_type, dept = "bridge", "transport_and_roads"
            default_name = "Arterial Road Bridge (OSM)"
        elif waterway:
            asset_type, dept = "canal_regulator", "water_resources"
            default_name = f"{waterway.title()} Waterway (OSM)"
        else:
            continue

        label = name or default_name
        if label in seen_names:
            continue
        seen_names.add(label)

        dist = round(haversine_km(coords.latitude, coords.longitude, float(lat), float(lon)), 2)
        assets.append(
            ExposedAsset(
                asset_id=f"osm-{el.get('type', 'n')}-{el.get('id')}",
                name=f"{label} [OSM Live]",
                asset_type=asset_type,
                department=dept,
                district=coords.district or "Live OSM Query",
                latitude=float(lat),
                longitude=float(lon),
                distance_km=dist,
                within_hazard_buffer=dist <= (radius_meters / 1000.0),
                is_simulated=False,
            )
        )

    assets.sort(key=lambda a: a.distance_km)
    return _cache_set(cache_key, assets[:18])


async def fetch_live_osrm_route(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Fetch real driving road geometry & travel time from OSRM public router."""
    cfg = settings or get_settings()
    if not cfg.enable_live_routing or cfg.app_env == "test":
        return None

    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
    )
    try:
        async with http_client(timeout=6.0) as client:
            resp = await client.get(
                url,
                params={"overview": "full", "geometries": "geojson"},
            )
            resp.raise_for_status()
            routes = resp.json().get("routes", [])
            if not routes:
                return None
            best = routes[0]
            # OSRM GeoJSON returns [lon, lat]; Leaflet expects [lat, lon]
            coords_latlon = [
                [float(pt[1]), float(pt[0])]
                for pt in best.get("geometry", {}).get("coordinates", [])
            ]
            return {
                "coordinates": coords_latlon,
                "distance_km": round(float(best.get("distance", 0.0)) / 1000.0, 2),
                "duration_min": round(float(best.get("duration", 0.0)) / 60.0, 1),
            }
    except Exception:
        return None


async def reverse_geocode_osm(
    lat: float,
    lon: float,
    settings: Settings | None = None,
) -> dict[str, str]:
    """Resolve real place name & district from coordinates via OSM Nominatim."""
    cfg = settings or get_settings()
    if not cfg.enable_live_osm or cfg.app_env == "test":
        return {"display_name": f"{lat:.4f}, {lon:.4f}", "district": "Andhra Pradesh"}

    try:
        async with http_client(timeout=5.0) as client:
            resp = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"lat": lat, "lon": lon, "format": "jsonv2"},
                headers={"User-Agent": "PRALAYA-X-DisasterIntel/0.2"},
            )
            resp.raise_for_status()
            data = resp.json()
            addr = data.get("address") or {}
            district = (
                addr.get("state_district")
                or addr.get("county")
                or addr.get("city")
                or "Andhra Pradesh"
            )
            return {
                "display_name": str(data.get("display_name", f"{lat:.4f}, {lon:.4f}"))[:160],
                "district": str(district),
            }
    except Exception:
        return {"display_name": f"{lat:.4f}, {lon:.4f}", "district": "Andhra Pradesh"}


async def check_ollama_available(settings: Settings | None = None) -> dict[str, Any]:
    """Check if a local Ollama daemon is running and list available models."""
    cfg = settings or get_settings()
    if cfg.app_env == "test":
        return {"available": False, "models": []}
    try:
        async with http_client(timeout=1.5) as client:
            resp = await client.get(f"{cfg.ollama_base_url.rstrip('/')}/api/tags")
            resp.raise_for_status()
            models = [m.get("name") for m in resp.json().get("models", []) if m.get("name")]
            return {"available": True, "models": models}
    except Exception:
        return {"available": False, "models": []}


_TELUGU_CITY_MAP: dict[str, str] = {
    "విశాఖపట్నం": "Visakhapatnam",
    "వైజాగ్": "Visakhapatnam",
    "విజయవాడ": "Vijayawada",
    "తిరుపతి": "Tirupati",
    "గుంటూరు": "Guntur",
    "కాకినాడ": "Kakinada",
    "రాజమండ్రి": "Rajahmundry",
    "రాజమహేంద్రవరం": "Rajahmundry",
    "నెల్లూరు": "Nellore",
    "కర్నూలు": "Kurnool",
    "కడప": "Kadapa",
    "అనంతపురం": "Anantapur",
    "ఒంగోలు": "Ongole",
    "ఏలూరు": "Eluru",
    "అమరావతి": "Amaravati",
    "శ్రీకాకుళం": "Srikakulam",
    "విజయనగరం": "Vizianagaram",
    "మచిలీపట్నం": "Machilipatnam",
    "తెనాలి": "Tenali",
    "చిత్తూరు": "Chittoor",
    "భీమవరం": "Bhimavaram",
    "హైదరాబాద్": "Hyderabad",
}

_KNOWN_EN_CITIES: tuple[str, ...] = (
    "Visakhapatnam",
    "Vizag",
    "Vijayawada",
    "Guntur",
    "Tirupati",
    "Kakinada",
    "Rajahmundry",
    "Nellore",
    "Kurnool",
    "Kadapa",
    "Anantapur",
    "Ongole",
    "Eluru",
    "Amaravati",
    "Srikakulam",
    "Vizianagaram",
    "Machilipatnam",
    "Tenali",
    "Chittoor",
    "Bhimavaram",
    "Nandyal",
    "Proddatur",
    "Adoni",
    "Madanapalle",
    "Gajuwaka",
    "Beach Road",
    "Benz Circle",
    "Hyderabad",
    "Chennai",
    "Bengaluru",
)


# Fixed positions of the places above, for when the online map cannot be reached.
_OFFLINE_PLACES: dict[str, tuple[float, float, str]] = {
    "visakhapatnam": (17.6868, 83.2185, "Visakhapatnam"),
    "vizag": (17.6868, 83.2185, "Visakhapatnam"),
    "vijayawada": (16.5062, 80.6480, "NTR"),
    "guntur": (16.3067, 80.4365, "Guntur"),
    "tirupati": (13.6288, 79.4192, "Tirupati"),
    "kakinada": (16.9891, 82.2475, "Kakinada"),
    "gajuwaka": (17.6905, 83.2102, "Visakhapatnam"),
    "beach road": (17.7105, 83.3168, "Visakhapatnam"),
    "benz circle": (16.4971, 80.6537, "NTR"),
}
# Prefer Andhra Pradesh and Telangana when several Indian places share a name.
_HOME_REGION_VIEWBOX = "76.7,19.95,84.8,12.6"


HOME_STATE = "Andhra Pradesh"


def _offline_place(place: str) -> dict[str, Any] | None:
    known = _OFFLINE_PLACES.get(place.strip().lower())
    if known is None:
        return None
    lat, lon, district = known
    return {
        "latitude": lat,
        "longitude": lon,
        "display_name": f"{place.strip().title()}, {district}",
        "district": district,
        "state": HOME_STATE,
        "source": "offline-place-list",
    }


def extract_place_from_transcript(transcript: str) -> str | None:
    """Extract an explicit city, town, or landmark mentioned in Telugu or English speech."""
    if not transcript:
        return None
    for te_name, en_name in _TELUGU_CITY_MAP.items():
        if te_name in transcript:
            return en_name

    lowered = transcript.lower()
    for city in _KNOWN_EN_CITIES:
        if re.search(rf"\b{re.escape(city.lower())}\b", lowered):
            return "Visakhapatnam" if city.lower() == "vizag" else city

    # Suffix match for Indian towns/villages even without prepositions (e.g., Mangalagiri)
    suffix_pat = (
        r"\b([A-Za-z]{3,}(?:nagar|puram|palli|patnam|gudem|pet|peta|wada|"
        r"cheruvu|kota|konda|valasa|giri|circle|colony))\b"
    )
    suffix_m = re.search(suffix_pat, transcript, re.IGNORECASE)
    if suffix_m:
        return suffix_m.group(1).strip()

    # Preposition match: "in <Place>", "near <Place>", "at <Place>"
    m = re.search(
        r"\b(?:in|near|at|around|towards)\s+([A-Z][a-zA-Z0-9\-]{2,}(?:\s+[A-Z][a-zA-Z0-9\-]{2,}){0,2})",
        transcript,
    )
    if m:
        candidate = m.group(1).strip()
        if candidate.lower() not in {"heavy", "voice", "field", "sector", "hospital", "road"}:
            return candidate
    return None


async def forward_geocode_place(
    place_query: str,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Forward-geocode a spoken place name into live coordinates via OSM Nominatim."""
    cfg = settings or get_settings()
    if not cfg.enable_live_osm or cfg.app_env == "test":
        return _offline_place(place_query)
    q = place_query.strip()
    if not q:
        return None

    cache_key = f"fwd:{q.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        async with http_client(timeout=5.0) as client:
            resp = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={
                    "q": q,
                    "countrycodes": "in",
                    "viewbox": _HOME_REGION_VIEWBOX,
                    "format": "jsonv2",
                    "limit": 1,
                    "addressdetails": 1,
                },
                headers={"User-Agent": "PRALAYA-X-DisasterIntel/0.2"},
            )
            resp.raise_for_status()
            rows = resp.json()
            if not rows:
                return None
            hit = rows[0]
            addr = hit.get("address") or {}
            district = (
                addr.get("state_district")
                or addr.get("county")
                or addr.get("city")
                or addr.get("town")
                or q
            )
            result = {
                "latitude": float(hit["lat"]),
                "longitude": float(hit["lon"]),
                "display_name": str(hit.get("display_name", q))[:160],
                "district": str(district),
                "state": str(addr.get("state") or ""),
                "source": "osm-nominatim-live",
            }
            return _cache_set(cache_key, result)
    except Exception:
        return _offline_place(q)


async def locate_public_ip(settings: Settings | None = None) -> dict[str, Any] | None:
    """Detect approximate live sector via GeoIP when client GPS is unavailable."""
    cfg = settings or get_settings()
    if cfg.app_env == "test":
        return None
    cached = _cache_get("geoip_self")
    if cached is not None:
        return cached
    try:
        async with http_client(timeout=3.0) as client:
            resp = await client.get("http://ip-api.com/json/?fields=status,city,regionName,lat,lon")
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") == "success" and data.get("lat") is not None:
                res = {
                    "latitude": float(data["lat"]),
                    "longitude": float(data["lon"]),
                    "city": str(data.get("city") or "Detected Sector"),
                    "region": str(data.get("regionName") or "India"),
                    "source": "live-geoip",
                }
                return _cache_set("geoip_self", res)
    except Exception as exc:
        logger.debug("geoip_self_unavailable", error=str(exc))
    return None
