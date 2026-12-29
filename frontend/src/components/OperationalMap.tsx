import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Incident, InfrastructureAsset } from "../types/contracts";

interface OperationalMapProps {
  incidents: Incident[];
  selectedIncidentId: string | null;
  infrastructure: InfrastructureAsset[];
  onSelectIncident: (incidentId: string) => void;
}

export function OperationalMap({
  incidents,
  selectedIncidentId,
  infrastructure,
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

    return () => {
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

    infrastructure.forEach((asset) => {
      const marker = L.circleMarker([asset.latitude, asset.longitude], {
        radius: 6,
        color: "#0f1e36",
        fillColor: "#2563eb",
        fillOpacity: 0.75,
        weight: 1.5,
      });
      marker.bindPopup(
        `<strong>${asset.name}</strong><br/>Dept: ${asset.department}<br/><em>Simulated reference</em>`
      );
      marker.addTo(group);
    });

    incidents.forEach((inc) => {
      const isSelected = inc.incident_id === selectedIncidentId;
      const isHigh = inc.severity === "high" || inc.severity === "critical";
      const marker = L.circleMarker([inc.coordinates.latitude, inc.coordinates.longitude], {
        radius: isSelected ? 11 : 8,
        color: isSelected ? "#0f1e36" : isHigh ? "#b91c1c" : "#1d4ed8",
        fillColor: isHigh ? "#dc2626" : "#2563eb",
        fillOpacity: 0.85,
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
  }, [incidents, infrastructure, selectedIncidentId, onSelectIncident]);

  return <div ref={containerRef} className="map-container" aria-label="Geospatial Operational Map" />;
}
