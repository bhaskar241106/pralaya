"""Geospatial intelligence utilities using Shapely, GeoPandas, and GeoJSON."""

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from typing import Any

import geopandas as gpd
from shapely.geometry import Point, mapping

from app.schemas.common import GeoPoint
from app.schemas.incident import Incident


@dataclass(frozen=True)
class SimulatedInfrastructureAsset:
    """Reference infrastructure asset (explicitly marked as simulated seed data)."""

    asset_id: str
    name: str
    asset_type: str
    department: str
    district: str
    latitude: float
    longitude: float
    is_simulated: bool = True


# Simulated Andhra Pradesh reference infrastructure nodes for MVP foundation testing
SIMULATED_AP_INFRASTRUCTURE: tuple[SimulatedInfrastructureAsset, ...] = (
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-canal-01",
        name="Prakasam Barrage / Bandar Canal Regulator (Simulated Ref)",
        asset_type="canal_regulator",
        department="water_resources",
        district="NTR / Krishna",
        latitude=16.5050,
        longitude=80.6050,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-bridge-02",
        name="Benz Circle Arterial Flyover & Underpass (Simulated Ref)",
        asset_type="road_corridor",
        department="transport_and_roads",
        district="NTR / Krishna",
        latitude=16.4971,
        longitude=80.6537,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-hospital-03",
        name="Government General Hospital Vijayawada (Simulated Ref)",
        asset_type="hospital",
        department="home_and_public_safety",
        district="NTR / Krishna",
        latitude=16.5167,
        longitude=80.6725,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-drain-04",
        name="Budameru Urban Storm Drain Basin (Simulated Ref)",
        asset_type="storm_drain",
        department="municipal_administration",
        district="NTR / Krishna",
        latitude=16.5415,
        longitude=80.6370,
    ),
)


def point_to_wkt(coords: GeoPoint) -> str:
    """Convert GeoPoint to WKT POINT(lon lat) string."""
    geom = Point(coords.longitude, coords.latitude)
    return geom.wkt


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    d_lat = radians(lat2 - lat1)
    d_lon = radians(lon2 - lon1)
    a = sin(d_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lon / 2) ** 2
    return 2 * r * asin(sqrt(a))


def find_nearby_infrastructure(
    coords: GeoPoint,
    radius_km: float = 10.0,
) -> list[dict[str, Any]]:
    """Return simulated nearby infrastructure assets ordered by distance."""
    nearby: list[dict[str, Any]] = []
    for asset in SIMULATED_AP_INFRASTRUCTURE:
        dist = haversine_km(coords.latitude, coords.longitude, asset.latitude, asset.longitude)
        if dist <= radius_km:
            nearby.append(
                {
                    "asset_id": asset.asset_id,
                    "name": asset.name,
                    "asset_type": asset.asset_type,
                    "department": asset.department,
                    "district": asset.district,
                    "latitude": asset.latitude,
                    "longitude": asset.longitude,
                    "distance_km": round(dist, 2),
                    "is_simulated": asset.is_simulated,
                }
            )
    nearby.sort(key=lambda item: item["distance_km"])
    return nearby


def incidents_to_geojson(incidents: list[Incident]) -> dict[str, Any]:
    """Convert Incident models into a GeoJSON FeatureCollection via GeoPandas + Shapely."""
    if not incidents:
        return {"type": "FeatureCollection", "features": []}

    rows = [
        {
            "incident_id": str(inc.incident_id),
            "hazard_type": inc.hazard_type.value,
            "severity": inc.severity.value,
            "status": inc.status.value,
            "reported_location": inc.reported_location,
            "district": inc.coordinates.district or "",
            "affected_people": inc.affected_people,
            "geometry": Point(inc.coordinates.longitude, inc.coordinates.latitude),
        }
        for inc in incidents
    ]
    gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
    features = []
    for _, row in gdf.iterrows():
        props = {
            "incident_id": row["incident_id"],
            "hazard_type": row["hazard_type"],
            "severity": row["severity"],
            "status": row["status"],
            "reported_location": row["reported_location"],
            "district": row["district"],
            "affected_people": int(row["affected_people"]),
        }
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(row["geometry"]),
                "properties": props,
            }
        )
    return {"type": "FeatureCollection", "features": features}
