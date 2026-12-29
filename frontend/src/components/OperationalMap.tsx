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
  focusPoint: { lat: number; lon: number; label?: string; assetId?: string } | null;
  onSelectIncident: (incidentId: string) => void;
  onMapPickLocation: (lat: number, lon: number) => void;
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function OperationalMap({
  incidents,
  selectedIncidentId,
  infrastructure,
  intelligence,
  liveHazards,
  targetCoords,
  focusPoint,
  onSelectIncident,
  onMapPickLocation,
}: OperationalMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const hasInitializedViewRef = useRef(false);
  const pickHandlerRef = useRef(onMapPickLocation);
  pickHandlerRef.current = onMapPickLocation;
  const selectHandlerRef = useRef(onSelectIncident);
  selectHandlerRef.current = onSelectIncident;
  const lastCameraKeyRef = useRef<string>("");
  const lastPopupAssetRef = useRef<string | null>(null);
  const initialCenterRef = useRef<[number, number]>([targetCoords.lat, targetCoords.lon]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: initialCenterRef.current,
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

    let resizeRaf = 0;
    const resizeObserver = new ResizeObserver(() => {
      cancelAnimationFrame(resizeRaf);
      resizeRaf = requestAnimationFrame(() => {
        map.invalidateSize({ animate: false });
      });
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(resizeRaf);
      resizeObserver.disconnect();
      map.stop();
      map.off();
      // Guard against Leaflet 1.9.4 dangling zoom transition timer / rAF after remove()
      const internalMap = map as unknown as {
        _animatingZoom?: boolean;
        _zoomAnimated?: boolean;
        _onZoomTransitionEnd?: () => void;
        _animateZoom?: () => void;
      };
      internalMap._animatingZoom = false;
      internalMap._zoomAnimated = false;
      internalMap._onZoomTransitionEnd = () => {};
      internalMap._animateZoom = () => {};
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
      hasInitializedViewRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerRef.current;
    if (!map || !group) return;

    group.clearLayers();

    // 1. Shapely hazard impact footprint polygon (Mistral Vermilion)
    if (intelligence?.hazard_footprint_geojson?.geometry) {
      L.geoJSON(
        intelligence.hazard_footprint_geojson as unknown as GeoJSON.GeoJsonObject,
        {
          style: {
            color: "#fa500f",
            weight: 2,
            fillColor: "#fa500f",
            fillOpacity: 0.1,
            dashArray: "5 5",
          },
        }
      ).addTo(group);
    }

    // 2. Disrupted road segments
    intelligence?.disrupted_segments.forEach((seg) => {
      L.polyline(seg as L.LatLngExpression[], {
        color: "#c81e1e",
        weight: 4,
        dashArray: "6 6",
        opacity: 0.88,
      })
        .bindPopup("<strong>Blocked / Inundated Segment</strong><br/>Avoided by route planner")
        .addTo(group);
    });

    // 3. Passable OSRM / Dijkstra safe routes (Emerald Teal)
    intelligence?.alternative_routes.forEach((route) => {
      if (route.is_passable && route.coordinates.length >= 2) {
        L.polyline(route.coordinates as L.LatLngExpression[], {
          color: "#0d9488",
          weight: 5,
          opacity: 0.92,
        })
          .bindPopup(
            `<strong>${escapeHtml(route.origin_label)} → ${escapeHtml(route.destination_label)}</strong><br/>` +
              `${route.total_distance_km} km · ~${route.estimated_minutes} min`
          )
          .addTo(group);
      }
    });

    // 4. Infrastructure facilities (Live OSM or offline reference)
    const assetsToDraw =
      intelligence?.exposed_assets && intelligence.exposed_assets.length > 0
        ? intelligence.exposed_assets
        : infrastructure.map((a) => ({ ...a, distance_km: 0, within_hazard_buffer: false }));

    assetsToDraw.forEach((asset) => {
      const isFocused = focusPoint?.assetId === asset.asset_id;
      const color = isFocused
        ? "#ffaf00"
        : asset.asset_type === "hospital"
        ? "#0d9488"
        : asset.asset_type === "power_substation"
        ? "#ff8205"
        : "#141413";
      const marker = L.circleMarker([asset.latitude, asset.longitude], {
        radius: isFocused ? 10 : asset.within_hazard_buffer ? 6.5 : 5,
        color: isFocused ? "#fa500f" : "#ffffff",
        fillColor: color,
        fillOpacity: 0.95,
        weight: isFocused ? 3 : 1.5,
      });
      marker.bindPopup(
        `<strong>${escapeHtml(asset.name)}</strong><br/>Type: ${escapeHtml(asset.asset_type.replace("_", " "))}<br/>` +
          `Source: ${asset.is_simulated ? "Offline Reference" : "Live OpenStreetMap"}`
      );
      marker.addTo(group);
      if (isFocused && lastPopupAssetRef.current !== asset.asset_id) {
        lastPopupAssetRef.current = asset.asset_id;
        marker.openPopup();
      }
    });
    if (!focusPoint?.assetId) {
      lastPopupAssetRef.current = null;
    }

    // 5. Global/Regional live hazards (USGS + GDACS)
    liveHazards.forEach((hz) => {
      L.circleMarker([hz.latitude, hz.longitude], {
        radius: 5.5,
        color: "#ffffff",
        fillColor: "#ff8205",
        fillOpacity: 0.85,
        weight: 1.5,
      })
        .bindPopup(
          `<strong>${escapeHtml(hz.title)}</strong><br/>${escapeHtml(hz.place)} (${escapeHtml(hz.source)})`
        )
        .addTo(group);
    });

    // 6. Active target pin
    L.circleMarker([targetCoords.lat, targetCoords.lon], {
      radius: 9,
      color: "#fa500f",
      fillColor: "#ff8205",
      fillOpacity: 0.35,
      weight: 2,
    })
      .bindPopup(`<strong>Selected Location</strong><br/>${targetCoords.lat}, ${targetCoords.lon}`)
      .addTo(group);

    // 7. Reported incidents
    incidents.forEach((inc) => {
      const isSelected = inc.incident_id === selectedIncidentId;
      const marker = L.circleMarker([inc.coordinates.latitude, inc.coordinates.longitude], {
        radius: isSelected ? 11 : 8,
        color: "#ffffff",
        fillColor: isSelected ? "#fa500f" : "#141413",
        fillOpacity: 0.95,
        weight: isSelected ? 3 : 2,
      });
      marker.bindPopup(
        `<strong>${escapeHtml(inc.reported_location)}</strong><br/>${escapeHtml(inc.hazard_type)} (${escapeHtml(inc.severity)})`
      );
      marker.on("click", () => selectHandlerRef.current(inc.incident_id));
      marker.addTo(group);
    });
  }, [
    incidents,
    infrastructure,
    intelligence,
    liveHazards,
    selectedIncidentId,
    targetCoords.lat,
    targetCoords.lon,
    focusPoint?.assetId,
  ]);

  // Separate effect for camera movement: only move/zoom when the user explicitly
  // changes the focus point, selected incident, or target coordinates — never on
  // background data refreshes or re-renders while the user is zooming/panning.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (focusPoint) {
      const key = `focus:${focusPoint.lat.toFixed(4)},${focusPoint.lon.toFixed(4)},${focusPoint.assetId ?? ""}`;
      if (key !== lastCameraKeyRef.current) {
        lastCameraKeyRef.current = key;
        map.setView([focusPoint.lat, focusPoint.lon], Math.max(map.getZoom(), 14), {
          animate: true,
        });
      }
      return;
    }

    if (selectedIncidentId) {
      const active = incidents.find((i) => i.incident_id === selectedIncidentId);
      if (active) {
        const key = `inc:${active.incident_id}`;
        if (key !== lastCameraKeyRef.current) {
          lastCameraKeyRef.current = key;
          map.setView([active.coordinates.latitude, active.coordinates.longitude], 13, {
            animate: true,
          });
        }
      }
      return;
    }

    const key = `target:${targetCoords.lat.toFixed(4)},${targetCoords.lon.toFixed(4)}`;
    if (key !== lastCameraKeyRef.current) {
      lastCameraKeyRef.current = key;
      map.panTo([targetCoords.lat, targetCoords.lon], { animate: true });
    }
  }, [
    focusPoint,
    selectedIncidentId,
    incidents,
    targetCoords.lat,
    targetCoords.lon,
  ]);

  return (
    <div ref={containerRef} className="hero-map" aria-label="Interactive Disaster Command Map" />
  );
}
