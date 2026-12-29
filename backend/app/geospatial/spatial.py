"""Geospatial intelligence utilities using Shapely, GeoPandas, and GeoJSON (Op 01)."""

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from typing import Any

import geopandas as gpd
from shapely.geometry import Point, mapping

from app.schemas.common import GeoPoint
from app.schemas.enums import SeverityLevel
from app.schemas.incident import Incident
from app.schemas.intelligence import ExposedAsset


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


# Simulated Andhra Pradesh (NTR / Krishna corridor) reference infrastructure nodes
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
        name="Benz Circle Arterial Underpass (Simulated Ref)",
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
        department="health_intelligence",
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
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-power-05",
        name="Gunadala 132kV Grid Substation (Simulated Ref)",
        asset_type="power_substation",
        department="energy_intelligence",
        district="NTR / Krishna",
        latitude=16.5262,
        longitude=80.6648,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-shelter-06",
        name="Indira Gandhi Municipal Stadium Shelter (Simulated Ref)",
        asset_type="relief_shelter",
        department="municipal_administration",
        district="NTR / Krishna",
        latitude=16.5018,
        longitude=80.6392,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-asset-bridge-07",
        name="Kanaka Durga Varadhi Bridge (Simulated Ref)",
        asset_type="bridge",
        department="transport_and_roads",
        district="NTR / Krishna",
        latitude=16.4955,
        longitude=80.6145,
    ),
    # Visakhapatnam Coastal Corridor
    SimulatedInfrastructureAsset(
        asset_id="sim-vizag-port-08",
        name="Visakhapatnam Beach Road Surge Wall (Simulated Ref)",
        asset_type="canal_regulator",
        department="coastal_intelligence",
        district="Visakhapatnam",
        latitude=17.7105,
        longitude=83.3168,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-vizag-kgh-09",
        name="King George Hospital Visakhapatnam (Simulated Ref)",
        asset_type="hospital",
        department="health_intelligence",
        district="Visakhapatnam",
        latitude=17.7052,
        longitude=83.3016,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-vizag-nh16-10",
        name="Gajuwaka NH-16 Arterial Flyover (Simulated Ref)",
        asset_type="road_corridor",
        department="transport_and_roads",
        district="Visakhapatnam",
        latitude=17.6905,
        longitude=83.2102,
    ),
    # Kakinada / East Godavari Corridor
    SimulatedInfrastructureAsset(
        asset_id="sim-kkd-port-11",
        name="Kakinada Salt Creek Outfall Regulator (Simulated Ref)",
        asset_type="storm_drain",
        department="municipal_administration",
        district="Kakinada",
        latitude=16.9522,
        longitude=82.2485,
    ),
    SimulatedInfrastructureAsset(
        asset_id="sim-kkd-ggh-12",
        name="GGH Kakinada Medical Hub (Simulated Ref)",
        asset_type="hospital",
        department="health_intelligence",
        district="Kakinada",
        latitude=16.9604,
        longitude=82.2381,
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


def hazard_radius_for_severity(severity: SeverityLevel) -> float:
    """Determine illustrative spatial impact buffer radius in km by severity."""
    return {
        SeverityLevel.LOW: 2.0,
        SeverityLevel.MODERATE: 3.5,
        SeverityLevel.HIGH: 5.5,
        SeverityLevel.CRITICAL: 8.5,
    }.get(severity, 3.5)


def compute_spatial_intersection(
    coords: GeoPoint,
    *,
    severity: SeverityLevel = SeverityLevel.MODERATE,
    search_radius_km: float = 12.0,
) -> tuple[float, dict[str, Any], list[ExposedAsset]]:
    """Op 01: Overlay Shapely hazard buffer footprint onto infrastructure geometries."""
    buffer_km = hazard_radius_for_severity(severity)
    buffer_deg = buffer_km / 111.0
    hazard_poly = Point(coords.longitude, coords.latitude).buffer(buffer_deg, resolution=24)

    footprint_geojson: dict[str, Any] = {
        "type": "Feature",
        "geometry": mapping(hazard_poly),
        "properties": {
            "buffer_km": buffer_km,
            "severity": severity.value,
            "illustrative": True,
        },
    }

    rows = [
        {
            "asset": asset,
            "geometry": Point(asset.longitude, asset.latitude),
            "distance_km": haversine_km(
                coords.latitude, coords.longitude, asset.latitude, asset.longitude
            ),
        }
        for asset in SIMULATED_AP_INFRASTRUCTURE
    ]
    gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")

    exposed: list[ExposedAsset] = []
    for _, row in gdf.iterrows():
        dist = float(row["distance_km"])
        if dist <= search_radius_km:
            asset: SimulatedInfrastructureAsset = row["asset"]
            intersects = bool(hazard_poly.intersects(row["geometry"])) or dist <= buffer_km
            exposed.append(
                ExposedAsset(
                    asset_id=asset.asset_id,
                    name=asset.name,
                    asset_type=asset.asset_type,
                    department=asset.department,
                    district=asset.district,
                    latitude=asset.latitude,
                    longitude=asset.longitude,
                    distance_km=round(dist, 2),
                    within_hazard_buffer=intersects,
                    is_simulated=asset.is_simulated,
                )
            )
    exposed.sort(key=lambda item: (not item.within_hazard_buffer, item.distance_km))
    return buffer_km, footprint_geojson, exposed


def find_nearby_infrastructure(
    coords: GeoPoint,
    radius_km: float = 10.0,
) -> list[dict[str, Any]]:
    """Return simulated nearby infrastructure assets ordered by distance."""
    _, _, exposed = compute_spatial_intersection(coords, search_radius_km=radius_km)
    return [item.model_dump() for item in exposed]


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
