import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type {
  Incident,
  IncidentIntelligenceSummary,
  InfrastructureAsset,
} from "../types/contracts";

interface OperationalMapProps {
  incidents: Incident[];
  selectedIncidentId: string | null;
  infrastructure: InfrastructureAsset[];
  intelligence: IncidentIntelligenceSummary | null;
  onSelectIncident: (incidentId: string) => void;
}

export function OperationalMap({
  incidents,
  selectedIncidentId,
  infrastructure,
  intelligence,
  onSelectIncident,
}: OperationalMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [16.5062, 80.648],
      zoom: 12,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);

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

    // 1. Render Shapely hazard impact footprint polygon
    if (intelligence?.hazard_footprint_geojson?.geometry) {
      L.geoJSON(
        intelligence.hazard_footprint_geojson as unknown as GeoJSON.GeoJsonObject,
        {
          style: {
            color: "#b91c1c",
            weight: 1.5,
            fillColor: "#ef4444",
            fillOpacity: 0.12,
            dashArray: "4 4",
          },
        }
      ).addTo(group);
    }

    // 2. Render disrupted road segments in crimson dashed lines
    intelligence?.disrupted_segments.forEach((seg) => {
      L.polyline(seg as L.LatLngExpression[], {
        color: "#b91c1c",
        weight: 4,
        dashArray: "6 6",
        opacity: 0.85,
      })
        .bindPopup("<strong>Disrupted / Inundated Segment</strong><br/>Excluded by Dijkstra router")
        .addTo(group);
    });

    // 3. Render passable Dijkstra alternative emergency routes in emerald green
    intelligence?.alternative_routes.forEach((route) => {
      if (route.is_passable && route.coordinates.length >= 2) {
        L.polyline(route.coordinates as L.LatLngExpression[], {
          color: "#047857",
          weight: 4,
          opacity: 0.9,
        })
          .bindPopup(
            `<strong>${route.origin_label} → ${route.destination_label}</strong><br/>` +
              `Dijkstra Safe Route: ${route.total_distance_km} km (~${route.estimated_minutes} min)`
          )
          .addTo(group);
      }
    });

    // 4. Render infrastructure nodes (highlight exposed ones in amber/crimson)
    const exposedIds = new Set(
      (intelligence?.exposed_assets || [])
        .filter((a) => a.within_hazard_buffer)
        .map((a) => a.asset_id)
    );

    infrastructure.forEach((asset) => {
      const isExposed = exposedIds.has(asset.asset_id);
      const marker = L.circleMarker([asset.latitude, asset.longitude], {
        radius: isExposed ? 7.5 : 5.5,
        color: isExposed ? "#b45309" : "#0f1e36",
        fillColor: isExposed ? "#f59e0b" : "#2563eb",
        fillOpacity: 0.85,
        weight: isExposed ? 2 : 1.5,
      });
      marker.bindPopup(
        `<strong>${asset.name}</strong><br/>Dept: ${asset.department}<br/>` +
          `Status: ${isExposed ? "Inside Hazard Buffer" : "Outside Buffer"} (Simulated ref)`
      );
      marker.addTo(group);
    });

    // 5. Render reported incidents
    incidents.forEach((inc) => {
      const isSelected = inc.incident_id === selectedIncidentId;
      const isHigh = inc.severity === "high" || inc.severity === "critical";
      const marker = L.circleMarker([inc.coordinates.latitude, inc.coordinates.longitude], {
        radius: isSelected ? 11 : 8,
        color: isSelected ? "#0f1e36" : isHigh ? "#b91c1c" : "#1d4ed8",
        fillColor: isHigh ? "#dc2626" : "#2563eb",
        fillOpacity: 0.9,
        weight: isSelected ? 3 : 2,
      });
      marker.bindPopup(
        `<strong>${inc.reported_location}</strong><br/>Hazard: ${inc.hazard_type}<br/>Severity: ${inc.severity}<br/>Status: ${inc.status}`
      );
      marker.on("click", () => onSelectIncident(inc.incident_id));
      marker.addTo(group);
    });

    const active = incidents.find((i) => i.incident_id === selectedIncidentId);
    if (active) {
      map.setView([active.coordinates.latitude, active.coordinates.longitude], 13);
    }
  }, [incidents, infrastructure, intelligence, selectedIncidentId, onSelectIncident]);

  return (
    <div ref={containerRef} className="map-container" aria-label="Geospatial Operational Map" />
  );
}
