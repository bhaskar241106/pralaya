import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type {
  Incident,
  IncidentIntelligenceSummary,
  InfrastructureAsset,
  LiveHazardEvent,
} from "../types/contracts";

interface OperationalMapProps {
  incidents: Incident[];
  selectedIncidentId: string | null;
  infrastructure: InfrastructureAsset[];
  intelligence: IncidentIntelligenceSummary | null;
  liveHazards: LiveHazardEvent[];
  targetCoords: { lat: number; lon: number };
  onSelectIncident: (incidentId: string) => void;
  onMapPickLocation: (lat: number, lon: number) => void;
}

export function OperationalMap({
  incidents,
  selectedIncidentId,
  infrastructure,
  intelligence,
  liveHazards,
  targetCoords,
  onSelectIncident,
  onMapPickLocation,
}: OperationalMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const pickHandlerRef = useRef(onMapPickLocation);
  pickHandlerRef.current = onMapPickLocation;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [16.5062, 80.648],
      zoom: 12,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);

    map.on("click", (evt: L.LeafletMouseEvent) => {
      pickHandlerRef.current(
        Number(evt.latlng.lat.toFixed(4)),
        Number(evt.latlng.lng.toFixed(4))
      );
    });

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerRef.current = group;

    const resizeObserver = new ResizeObserver(() => {
      map.invalidateSize();
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerRef.current;
    if (!map || !group) return;

    group.clearLayers();

    // 1. Shapely hazard impact footprint polygon
    if (intelligence?.hazard_footprint_geojson?.geometry) {
      L.geoJSON(
        intelligence.hazard_footprint_geojson as unknown as GeoJSON.GeoJsonObject,
        {
          style: {
            color: "#dc2626",
            weight: 1.5,
            fillColor: "#ef4444",
            fillOpacity: 0.12,
            dashArray: "5 5",
          },
        }
      ).addTo(group);
    }

    // 2. Disrupted road segments
    intelligence?.disrupted_segments.forEach((seg) => {
      L.polyline(seg as L.LatLngExpression[], {
        color: "#dc2626",
        weight: 4,
        dashArray: "6 6",
        opacity: 0.85,
      })
        .bindPopup("<strong>Disrupted / Inundated Segment</strong>")
        .addTo(group);
    });

    // 3. Passable Live OSRM / Dijkstra routes
    intelligence?.alternative_routes.forEach((route) => {
      if (route.is_passable && route.coordinates.length >= 2) {
        L.polyline(route.coordinates as L.LatLngExpression[], {
          color: "#059669",
          weight: 4.5,
          opacity: 0.92,
        })
          .bindPopup(
            `<strong>${route.origin_label} → ${route.destination_label}</strong><br/>` +
              `${route.is_simulated ? "Dijkstra" : "OSRM Live"} Route: ${route.total_distance_km} km (${route.estimated_minutes} min)`
          )
          .addTo(group);
      }
    });

    // 4. Plot live OSM assets returned by Overpass (or fallback reference assets)
    const assetsToDraw =
      intelligence?.exposed_assets && intelligence.exposed_assets.length > 0
        ? intelligence.exposed_assets
        : infrastructure.map((a) => ({ ...a, distance_km: 0, within_hazard_buffer: false }));

    assetsToDraw.forEach((asset) => {
      const color =
        asset.asset_type === "hospital"
          ? "#0284c7"
          : asset.asset_type === "power_substation"
          ? "#d97706"
          : asset.within_hazard_buffer
          ? "#ea580c"
          : "#2563eb";
      const marker = L.circleMarker([asset.latitude, asset.longitude], {
        radius: asset.within_hazard_buffer ? 7 : 5.5,
        color: "#0f172a",
        fillColor: color,
        fillOpacity: 0.9,
        weight: 1.5,
      });
      marker.bindPopup(
        `<strong>${asset.name}</strong><br/>Type: ${asset.asset_type}<br/>` +
          `Source: ${asset.is_simulated ? "Offline Ref" : "Live OpenStreetMap"}`
      );
      marker.addTo(group);
    });

    // 5. Plot live global/regional seismic & GDACS alerts
    liveHazards.forEach((hz) => {
      const marker = L.circleMarker([hz.latitude, hz.longitude], {
        radius: 6,
        color: "#7c2d12",
        fillColor: "#f97316",
        fillOpacity: 0.75,
        weight: 1.5,
      });
      marker.bindPopup(
        `<strong>${hz.title}</strong><br/>Source: ${hz.source}<br/>${hz.place}`
      );
      marker.addTo(group);
    });

    // 6. Plot active target crosshair pin
    L.circleMarker([targetCoords.lat, targetCoords.lon], {
      radius: 9,
      color: "#1d4ed8",
      fillColor: "#3b82f6",
      fillOpacity: 0.35,
      weight: 2,
    })
      .bindPopup(`<strong>Target Coordinates</strong><br/>${targetCoords.lat}, ${targetCoords.lon}`)
      .addTo(group);

    // 7. Plot reported incidents
    incidents.forEach((inc) => {
      const isSelected = inc.incident_id === selectedIncidentId;
      const isHigh = inc.severity === "high" || inc.severity === "critical";
      const marker = L.circleMarker([inc.coordinates.latitude, inc.coordinates.longitude], {
        radius: isSelected ? 11 : 8,
        color: isSelected ? "#0f172a" : "#991b1b",
        fillColor: isHigh ? "#dc2626" : "#2563eb",
        fillOpacity: 0.95,
        weight: isSelected ? 3 : 2,
      });
      marker.bindPopup(
        `<strong>${inc.reported_location}</strong><br/>${inc.hazard_type} (${inc.severity})`
      );
      marker.on("click", () => onSelectIncident(inc.incident_id));
      marker.addTo(group);
    });

    const active = incidents.find((i) => i.incident_id === selectedIncidentId);
    if (active) {
      map.setView([active.coordinates.latitude, active.coordinates.longitude], 13);
    } else {
      map.panTo([targetCoords.lat, targetCoords.lon]);
    }
  }, [
    incidents,
    infrastructure,
    intelligence,
    liveHazards,
    selectedIncidentId,
    targetCoords,
    onSelectIncident,
  ]);

  return (
    <div ref={containerRef} className="hero-map" aria-label="Geospatial Command Map" />
  );
}
