import { GitBranch, MapPin, Navigation, ShieldCheck } from "lucide-react";
import type { IncidentIntelligenceSummary } from "../types/contracts";

interface IntelligencePanelProps {
  intelligence: IncidentIntelligenceSummary | null | undefined;
  onFocusLocation: (lat: number, lon: number, label: string, assetId?: string) => void;
}

export function IntelligencePanel({
  intelligence,
  onFocusLocation,
}: IntelligencePanelProps) {
  if (!intelligence) {
    return (
      <div className="data-card muted">
        Select an incident or launch the swarm to inspect exposed facilities, cascading failure
        chains, and safe bypass routes.
      </div>
    );
  }

  const integrityBadge =
    intelligence.integrity.status === "accepted"
      ? "badge-green"
      : intelligence.integrity.status === "flagged"
      ? "badge-amber"
      : "badge-crimson";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
      {/* Data Integrity Summary */}
      <div className="data-card">
        <div className="row-between">
          <strong style={{ fontSize: "0.82rem" }}>
            <ShieldCheck size={14} style={{ verticalAlign: "text-bottom" }} /> Payload Integrity
          </strong>
          <span className={`badge ${integrityBadge}`}>{intelligence.integrity.status}</span>
        </div>
        <div className="mono muted" style={{ marginTop: "0.3rem" }}>
          SHA-256: {intelligence.integrity.sha256_digest.slice(0, 22)}...
        </div>
      </div>

      {/* Interactive Safe Routes (OSRM + Dijkstra) */}
      <div>
        <div className="sidebar-section-title" style={{ padding: 0, marginBottom: "0.45rem" }}>
          <Navigation size={12} style={{ verticalAlign: "text-bottom" }} /> Emergency Access &
          Safe Routes (Click to Focus)
        </div>
        <div className="card-list">
          {intelligence.alternative_routes.map((route) => (
            <button
              key={route.route_id}
              type="button"
              className="interactive-card"
              onClick={() => {
                if (route.coordinates.length > 0) {
                  const mid = route.coordinates[Math.floor(route.coordinates.length / 2)];
                  onFocusLocation(mid[0], mid[1], route.destination_label);
                }
              }}
            >
              <div className="row-between">
                <strong style={{ fontSize: "0.82rem" }}>
                  {route.origin_label} → {route.destination_label}
                </strong>
                <span className={`badge ${route.is_passable ? "badge-green" : "badge-crimson"}`}>
                  {route.is_passable
                    ? `${route.total_distance_km} km · ${route.estimated_minutes} min`
                    : "Blocked"}
                </span>
              </div>
              <div className="muted" style={{ marginTop: "0.25rem" }}>
                {route.reason}
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Interactive Cascading Dependency Paths */}
      <div>
        <div className="sidebar-section-title" style={{ padding: 0, marginBottom: "0.45rem" }}>
          <GitBranch size={12} style={{ verticalAlign: "text-bottom" }} /> Cascading Impact Chains (
          {intelligence.cascade_paths.length})
        </div>
        <div className="card-list">
          {intelligence.cascade_paths.map((cas) => {
            const targetAsset = intelligence.exposed_assets.find(
              (a) => a.asset_id === cas.impacted_asset_id
            );
            return (
              <button
                key={cas.cascade_id}
                type="button"
                className="interactive-card"
                style={{ borderLeft: "3px solid var(--accent-vermilion)" }}
                onClick={() => {
                  if (targetAsset) {
                    onFocusLocation(
                      targetAsset.latitude,
                      targetAsset.longitude,
                      targetAsset.name,
                      targetAsset.asset_id
                    );
                  }
                }}
              >
                <div className="row-between">
                  <span className="badge badge-crimson">{cas.hop_count}-step cascade</span>
                  <span className="muted">{cas.edge_relations.join(" → ")}</span>
                </div>
                <div style={{ margin: "0.35rem 0", fontSize: "0.82rem", fontWeight: 600 }}>
                  {cas.path_labels.join(" → ")}
                </div>
                <div className="muted">{cas.severity_note}</div>
              </button>
            );
          })}
          {intelligence.cascade_paths.length === 0 && (
            <div className="data-card muted">No multi-hop cascades flagged inside buffer.</div>
          )}
        </div>
      </div>

      {/* Interactive Nearby Facilities */}
      <div>
        <div className="sidebar-section-title" style={{ padding: 0, marginBottom: "0.45rem" }}>
          <MapPin size={12} style={{ verticalAlign: "text-bottom" }} /> Facilities Near Hazard (
          {intelligence.exposed_assets.length}) — Click to Highlight
        </div>
        <div className="card-list">
          {intelligence.exposed_assets.slice(0, 8).map((asset) => (
            <button
              key={asset.asset_id}
              type="button"
              className="interactive-card"
              onClick={() =>
                onFocusLocation(asset.latitude, asset.longitude, asset.name, asset.asset_id)
              }
            >
              <div className="row-between">
                <strong style={{ fontSize: "0.8rem" }}>{asset.name}</strong>
                <span className="badge badge-navy">{asset.distance_km} km</span>
              </div>
              <div className="muted" style={{ marginTop: "0.18rem" }}>
                {asset.asset_type.replace("_", " ")} ·{" "}
                {asset.is_simulated ? "Offline Reference" : "Live OpenStreetMap"}
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Constraint-Validated Options */}
      <div>
        <div className="sidebar-section-title" style={{ padding: 0, marginBottom: "0.45rem" }}>
          Validated Preparedness Options
        </div>
        <div className="card-list">
          {intelligence.scenario_options.map((opt) => (
            <div key={opt.option_id} className="data-card">
              <div className="row-between">
                <strong style={{ fontSize: "0.82rem" }}>
                  #{opt.rank} {opt.title}
                </strong>
                <span className={`badge ${opt.feasible ? "badge-green" : "badge-amber"}`}>
                  {opt.feasible ? "Feasible" : "Blocked"}
                </span>
              </div>
              <p style={{ margin: "0.35rem 0", fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                {opt.summary}
              </p>
              <div className="muted">
                {opt.estimated_response_minutes == null
                  ? "Travel time unknown"
                  : `Travel time: ${opt.estimated_response_minutes} min`}{" "}
                · Checks:{" "}
                {opt.constraint_checks
                  .map((c) => `${c.constraint_name}: ${c.passed ? "OK" : "FAIL"}`)
                  .join(" | ")}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
