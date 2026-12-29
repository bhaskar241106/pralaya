import { useState } from "react";
import { GitBranch, Navigation, ShieldCheck, Volume2 } from "lucide-react";
import { apiClient } from "../services/api";
import type { IncidentIntelligenceSummary, LanguageCode } from "../types/contracts";

interface IntelligencePanelProps {
  intelligence: IncidentIntelligenceSummary | null | undefined;
  language: LanguageCode;
}

export function IntelligencePanel({ intelligence, language }: IntelligencePanelProps) {
  const [speaking, setSpeaking] = useState(false);

  if (!intelligence) {
    return (
      <section className="panel">
        <header className="panel-header">
          <h2 className="panel-title">
            <GitBranch size={16} /> Cascade Graph, Routing & Scenario Plan
          </h2>
        </header>
        <div className="panel-body">
          <p className="muted">
            Run or select an analyzed incident to inspect SHA-256 data integrity, BFS cascade
            paths, Dijkstra bypass routes, and validated preparedness options.
          </p>
        </div>
      </section>
    );
  }

  async function handleSpeakBriefing() {
    if (!intelligence) return;
    setSpeaking(true);
    try {
      const tts = await apiClient.synthesizeBriefing(intelligence.spoken_briefing_text, language);
      if (!tts.is_mock && tts.audio_base64) {
        const audio = new Audio(`data:audio/wav;base64,${tts.audio_base64}`);
        audio.onended = () => setSpeaking(false);
        audio.onerror = () => setSpeaking(false);
        await audio.play();
        return;
      }
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(intelligence.spoken_briefing_text);
        utter.lang = language === "te-IN" ? "te-IN" : "en-IN";
        utter.onend = () => setSpeaking(false);
        utter.onerror = () => setSpeaking(false);
        window.speechSynthesis.speak(utter);
      } else {
        setSpeaking(false);
      }
    } catch {
      setSpeaking(false);
    }
  }

  const integrityBadge =
    intelligence.integrity.status === "accepted"
      ? "badge-green"
      : intelligence.integrity.status === "flagged"
      ? "badge-amber"
      : "badge-crimson";

  return (
    <section className="panel">
      <header className="panel-header">
        <h2 className="panel-title">
          <GitBranch size={16} /> Cascade, Dijkstra & Constraint Plan
        </h2>
        <span className={`badge ${integrityBadge}`}>
          SHA-256: {intelligence.integrity.status}
        </span>
      </header>

      <div className="panel-body">
        {/* Spoken Explanation Card */}
        <div className="data-card">
          <div className="row-between">
            <strong>Spoken Operational Briefing</strong>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleSpeakBriefing}
              disabled={speaking}
            >
              <Volume2 size={14} /> {speaking ? "Speaking..." : "Play Briefing"}
            </button>
          </div>
          <p style={{ margin: "0.45rem 0 0", fontSize: "0.84rem" }}>
            {intelligence.spoken_briefing_text}
          </p>
          <div className="muted" style={{ marginTop: "0.3rem" }}>
            Latency: {intelligence.evaluation_metrics.end_to_end_latency_ms} ms | Capabilities:{" "}
            {intelligence.evaluation_metrics.capabilities_activated} | Buffer:{" "}
            {intelligence.hazard_buffer_km} km
          </div>
        </div>

        {/* Op 06 Data Integrity */}
        <div className="data-card">
          <div className="row-between">
            <strong>
              <ShieldCheck size={14} style={{ verticalAlign: "text-bottom" }} /> Data Integrity Gate
            </strong>
            <span className="muted">{intelligence.integrity.sha256_digest.slice(0, 14)}...</span>
          </div>
          <div className="muted" style={{ marginTop: "0.25rem" }}>
            {intelligence.integrity.reasons.join(" ")}
          </div>
        </div>

        {/* Op 02 BFS Cascading Dependency Paths */}
        <div>
          <strong style={{ fontSize: "0.83rem" }}>
            Cascading Dependencies (BFS: {intelligence.cascade_paths.length} paths)
          </strong>
          <div className="card-list" style={{ marginTop: "0.4rem" }}>
            {intelligence.cascade_paths.map((cas) => (
              <div key={cas.cascade_id} className="data-card hazard-high">
                <div className="row-between">
                  <span className="badge badge-crimson">{cas.hop_count}-hop cascade</span>
                  <span className="muted">{cas.edge_relations.join(" → ")}</span>
                </div>
                <p style={{ margin: "0.35rem 0", fontSize: "0.82rem", fontWeight: 600 }}>
                  {cas.path_labels.join(" → ")}
                </p>
                <div className="muted">{cas.severity_note}</div>
              </div>
            ))}
            {intelligence.cascade_paths.length === 0 && (
              <p className="muted">No downstream infrastructure cascades triggered inside buffer.</p>
            )}
          </div>
        </div>

        {/* Op 03 Dijkstra Alternative Routes */}
        <div>
          <strong style={{ fontSize: "0.83rem" }}>
            <Navigation size={14} style={{ verticalAlign: "text-bottom" }} /> Dijkstra Alternative
            Routes
          </strong>
          <div className="card-list" style={{ marginTop: "0.4rem" }}>
            {intelligence.alternative_routes.map((route) => (
              <div key={route.route_id} className="data-card">
                <div className="row-between">
                  <strong>
                    {route.origin_label} → {route.destination_label}
                  </strong>
                  <span className={`badge ${route.is_passable ? "badge-green" : "badge-crimson"}`}>
                    {route.is_passable
                      ? `${route.total_distance_km} km / ${route.estimated_minutes}m`
                      : "Blocked"}
                  </span>
                </div>
                <div className="muted" style={{ marginTop: "0.25rem" }}>
                  {route.reason}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Op 04 & Op 05 Deterministic Scenario Comparison */}
        <div>
          <strong style={{ fontSize: "0.83rem" }}>
            Constraint-Validated Preparedness Options
          </strong>
          <div className="card-list" style={{ marginTop: "0.4rem" }}>
            {intelligence.scenario_options.map((opt) => (
              <div key={opt.option_id} className="data-card">
                <div className="row-between">
                  <strong>
                    #{opt.rank} {opt.title}
                  </strong>
                  <span className={`badge ${opt.feasible ? "badge-green" : "badge-amber"}`}>
                    {opt.feasible ? "Feasible" : "Constraint Failed"}
                  </span>
                </div>
                <p style={{ margin: "0.35rem 0", fontSize: "0.82rem" }}>{opt.summary}</p>
                <div className="muted">
                  ETA: {opt.estimated_response_minutes} min | Dept: {opt.target_department}
                </div>
                <div className="muted" style={{ marginTop: "0.25rem" }}>
                  Checks:{" "}
                  {opt.constraint_checks
                    .map((c) => `${c.constraint_name}=${c.passed ? "PASS" : "FAIL"}`)
                    .join(", ")}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
