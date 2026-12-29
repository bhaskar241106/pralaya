import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Cpu,
  Loader2,
  ShieldCheck,
  Terminal,
  Volume2,
} from "lucide-react";
import { apiClient } from "../services/api";
import type {
  AgentFinding,
  AgentTraceStep,
  IncidentIntelligenceSummary,
  LanguageCode,
} from "../types/contracts";

interface AgentSwarmVisualizerProps {
  running: boolean;
  liveTrace: AgentTraceStep[];
  findings: AgentFinding[];
  intelligence: IncidentIntelligenceSummary | null | undefined;
  language: LanguageCode;
  onJumpToCascades: () => void;
}

const FRIENDLY_LABELS: Record<string, { title: string; subtitle: string }> = {
  central_orchestrator_agent: { title: "Central Orchestrator", subtitle: "Routes tasks by hazard" },
  security_intelligence_agent: { title: "Security & Integrity", subtitle: "SHA-256 & replay check" },
  cyclone_intelligence_agent: { title: "Cyclone & Wind", subtitle: "Wind & storm context" },
  coastal_intelligence_agent: { title: "Coastal & Surge", subtitle: "Tide & coastal exposure" },
  water_resources_agent: { title: "Water & Canals", subtitle: "River & canal overflow" },
  municipal_administration_agent: { title: "Municipal & Drains", subtitle: "Ward drainage & shelters" },
  transport_and_roads_agent: { title: "Roads & Bridges", subtitle: "Passability & diversions" },
  home_and_public_safety_agent: { title: "Public Safety", subtitle: "Police, fire & rescue" },
  health_intelligence_agent: { title: "Health & Hospitals", subtitle: "Ambulance & medical access" },
  energy_intelligence_agent: { title: "Power & Grid", subtitle: "Substation continuity" },
  impact_analysis_agent: { title: "Cascade Impact", subtitle: "Downstream failure links" },
  planning_and_validation_agent: { title: "Route & Plan Check", subtitle: "OSRM + Dijkstra solver" },
  revenue_coordination_agent: { title: "District Coordination", subtitle: "Consolidated brief" },
};

export function AgentSwarmVisualizer({
  running,
  liveTrace,
  findings,
  intelligence,
  language,
  onJumpToCascades,
}: AgentSwarmVisualizerProps) {
  const [expandedAgentId, setExpandedAgentId] = useState<string | null>(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const [speaking, setSpeaking] = useState(false);

  async function handleSpeakBriefing() {
    if (!intelligence?.spoken_briefing_text) return;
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
        const timer = setTimeout(() => setSpeaking(false), 10000);
        const utter = new SpeechSynthesisUtterance(intelligence.spoken_briefing_text);
        utter.lang = language === "te-IN" ? "te-IN" : "en-IN";
        utter.onend = () => {
          clearTimeout(timer);
          setSpeaking(false);
        };
        utter.onerror = () => {
          clearTimeout(timer);
          setSpeaking(false);
        };
        window.speechSynthesis.speak(utter);
      } else {
        setSpeaking(false);
      }
    } catch {
      setSpeaking(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
      {/* Plain-English Operational Summary Card */}
      <div className="briefing-hero">
        <div className="briefing-eyebrow">
          <span>
            {running ? (
              <>
                <Loader2 size={13} className="spin" style={{ verticalAlign: "text-bottom" }} />{" "}
                Analyzing Live Situation...
              </>
            ) : (
              "Operational Assessment"
            )}
          </span>
          {intelligence && (
            <button
              type="button"
              className="pill-btn"
              onClick={() => void handleSpeakBriefing()}
              disabled={speaking}
            >
              <Volume2 size={13} /> {speaking ? "Speaking..." : "Speak Brief"}
            </button>
          )}
        </div>

        <p className="briefing-headline">
          {intelligence?.spoken_briefing_text ||
            "Click anywhere on the map or speak/type a hazard below. PRALAYA-X checks live weather, maps real hospitals and bridges nearby, traces cascading risks, and prepares a safe route for human approval."}
        </p>

        {intelligence && (
          <div className="row-between" style={{ marginTop: "0.2rem" }}>
            <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
              <span className="badge badge-navy">
                {intelligence.evaluation_metrics.exposed_assets_in_buffer} Facilities Mapped
              </span>
              <span className="badge badge-amber">
                {intelligence.cascade_paths.length} Cascade Chains
              </span>
              <span className="badge badge-green">
                {intelligence.alternative_routes.filter((r) => r.is_passable).length} Safe Routes
              </span>
            </div>
            <button type="button" className="pill-btn" onClick={onJumpToCascades}>
              Explore Map & Routes →
            </button>
          </div>
        )}
      </div>

      {/* Collapsible Mistral-Style Tool Execution Timeline */}
      <div className="reasoning-accordion">
        <button
          type="button"
          className="accordion-trigger"
          onClick={() => setTraceOpen((prev) => !prev)}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
            <Terminal size={14} />
            {running
              ? `Running agent tools (${liveTrace.length} completed)...`
              : `Inspect Agent Reasoning & Live Tools (${liveTrace.length} steps)`}
          </span>
          {traceOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
        </button>

        {traceOpen && (
          <div className="accordion-body">
            {liveTrace.length === 0 ? (
              <div className="muted">No tool executions recorded yet.</div>
            ) : (
              liveTrace.map((step) => (
                <div key={`${step.step_index}-${step.tool_name}`} className="trace-item-clean">
                  <div>
                    <div style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                      {step.step_index}. {step.stage}{" "}
                      <span className="mono" style={{ color: "var(--accent-vermilion)" }}>
                        ({step.tool_name})
                      </span>
                    </div>
                    <div className="muted">{step.summary}</div>
                  </div>
                  <div style={{ textAlign: "right", flexShrink: 0 }}>
                    <span className="badge badge-navy">{step.data_source}</span>
                    <div className="mono muted" style={{ marginTop: "0.15rem" }}>
                      {step.latency_ms} ms
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>

      {/* Interactive Expandable Specialist Insights */}
      <div>
        <div className="row-between" style={{ marginBottom: "0.45rem" }}>
          <span className="sidebar-section-title" style={{ padding: 0 }}>
            <Cpu size={12} style={{ verticalAlign: "text-bottom" }} /> Specialist Agent Insights (
            {findings.length})
          </span>
          <span className="muted">Click any agent to expand</span>
        </div>

        {findings.length === 0 ? (
          <div className="data-card muted">
            Specialist agents activate automatically based on the hazard you report.
          </div>
        ) : (
          <div className="card-list">
            {findings.map((finding) => {
              const info = FRIENDLY_LABELS[finding.agent_id] || {
                title: finding.agent_id,
                subtitle: finding.finding_type,
              };
              const isExpanded = expandedAgentId === finding.finding_id;

              return (
                <div
                  key={finding.finding_id}
                  className={`capability-row ${isExpanded ? "expanded" : ""}`}
                >
                  <button
                    type="button"
                    className="capability-head"
                    onClick={() =>
                      setExpandedAgentId(isExpanded ? null : finding.finding_id)
                    }
                  >
                    <div>
                      <div className="capability-title">
                        <CheckCircle2 size={14} color="#0d9488" />
                        <span>{info.title}</span>
                      </div>
                      <div className="muted" style={{ marginLeft: "1.35rem" }}>
                        {info.subtitle}
                      </div>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                      <span
                        className={`badge ${
                          finding.is_simulated ? "badge-amber" : "badge-green"
                        }`}
                      >
                        {finding.is_simulated ? "Ref Data" : "Live Data"}
                      </span>
                      {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                    </div>
                  </button>

                  {isExpanded && (
                    <div className="capability-detail">
                      <p style={{ margin: "0 0 0.45rem", color: "var(--text-primary)" }}>
                        {finding.finding_summary}
                      </p>
                      <div className="muted">
                        Confidence: {Math.round(finding.confidence * 100)}% · Uncertainty:{" "}
                        {finding.uncertainty}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Trust Boundary Notice */}
      <div
        className="alert-banner"
        style={{
          background: "var(--accent-emerald-soft)",
          borderColor: "#99f6e4",
          color: "#115e59",
          display: "flex",
          alignItems: "center",
          gap: "0.45rem",
        }}
      >
        <ShieldCheck size={15} />
        <span>
          Human-supervised decision support: agents never issue public warnings or dispatch teams
          without official sign-off.
        </span>
      </div>
    </div>
  );
}
