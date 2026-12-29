import { useCallback, useEffect, useState } from "react";
import { Activity, FileCheck2, Layers, LogOut, MapPin, Radio } from "lucide-react";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { OperationalMap } from "../components/OperationalMap";
import { VoiceIntakePanel } from "../components/VoiceIntakePanel";
import { useOperationalSocket } from "../hooks/useOperationalSocket";
import { apiClient } from "../services/api";
import type {
  ApprovalDecision,
  HealthResponse,
  Incident,
  IncidentDetailResponse,
  InfrastructureAsset,
  LanguageCode,
  SeverityLevel,
  UserProfile,
} from "../types/contracts";

interface DashboardPageProps {
  user: UserProfile;
  onLogout: () => void;
}

export function DashboardPage({ user, onLogout }: DashboardPageProps) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [infrastructure, setInfrastructure] = useState<InfrastructureAsset[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);
  const [loadingWorkflow, setLoadingWorkflow] = useState(false);

  const loadSnapshot = useCallback(async () => {
    const [h, list, infra] = await Promise.all([
      apiClient.getHealth(),
      apiClient.listIncidents(),
      apiClient.listInfrastructure(),
    ]);
    setHealth(h);
    setIncidents(list.items);
    setInfrastructure(infra.items);
    if (!selectedId && list.items.length > 0) {
      setSelectedId(list.items[0].incident_id);
    }
  }, [selectedId]);

  const loadDetail = useCallback(async (incidentId: string) => {
    const d = await apiClient.getIncidentDetail(incidentId);
    setDetail(d);
  }, []);

  useEffect(() => {
    void loadSnapshot();
  }, [loadSnapshot]);

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    }
  }, [selectedId, loadDetail]);

  const wsConnected = useOperationalSocket(true, () => {
    void loadSnapshot();
    if (selectedId) {
      void loadDetail(selectedId);
    }
  });

  async function handleSubmitWorkflow(params: {
    hazard_type: string;
    description: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language: LanguageCode;
    severity: SeverityLevel;
    affected_people: number;
  }) {
    setLoadingWorkflow(true);
    try {
      const wf = await apiClient.submitIncidentWorkflow(params);
      setSelectedId(wf.incident.incident_id);
      setDetail(wf);
      await loadSnapshot();
    } finally {
      setLoadingWorkflow(false);
    }
  }

  async function handleApprovalDecision(
    approvalId: string,
    decision: ApprovalDecision,
    reason: string
  ) {
    await apiClient.decideApproval(approvalId, decision, reason);
    if (selectedId) {
      await loadDetail(selectedId);
    }
    await loadSnapshot();
  }

  const canApprove =
    user.role === "district_collector" ||
    user.role === "revenue_coordinator" ||
    user.role === "system_admin";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-group">
          <span className="brand-badge">PRALAYA-X</span>
          <div>
            <h1 className="brand-title">Multi-Hazard Disaster Intelligence Console</h1>
            <p className="brand-subtitle">
              Decision-Support Platform | Human-Supervised Agentic Swarm
            </p>
          </div>
        </div>

        <div className="topbar-meta">
          <span className="status-pill simulated">MOCK PROVIDERS (MILESTONE 1)</span>
          <span className="status-pill">
            <Radio size={13} /> WS: {wsConnected ? "Live" : "Polling"}
          </span>
          <span className="status-pill">
            <Activity size={13} /> DB: {health?.database?.connected ? "Connected" : "Checking"}
          </span>
          <span className="status-pill">
            {user.full_name} ({user.role})
          </span>
          <button type="button" className="btn btn-secondary" onClick={onLogout}>
            <LogOut size={14} /> Sign Out
          </button>
        </div>
      </header>

      <main className="main-grid">
        {/* Column 1: Voice Intake & Incident Queue */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <VoiceIntakePanel
            onProcessVoice={(p) => apiClient.processVoice(p)}
            onSubmitWorkflow={handleSubmitWorkflow}
            loading={loadingWorkflow}
          />

          <section className="panel">
            <header className="panel-header">
              <h2 className="panel-title">
                <MapPin size={16} /> Active Incident Records ({incidents.length})
              </h2>
            </header>
            <div className="panel-body">
              {incidents.length === 0 ? (
                <p className="muted">
                  No incidents recorded yet. Submit the Telugu or English sample report above.
                </p>
              ) : (
                <div className="card-list">
                  {incidents.map((inc) => (
                    <button
                      key={inc.incident_id}
                      type="button"
                      onClick={() => setSelectedId(inc.incident_id)}
                      className={`data-card ${
                        inc.incident_id === selectedId ? "selected" : ""
                      } ${inc.severity === "high" || inc.severity === "critical" ? "hazard-high" : ""}`}
                      style={{ textAlign: "left", cursor: "pointer" }}
                    >
                      <div className="row-between">
                        <strong>{inc.reported_location}</strong>
                        <span
                          className={`badge ${
                            inc.severity === "high" || inc.severity === "critical"
                              ? "badge-crimson"
                              : "badge-navy"
                          }`}
                        >
                          {inc.severity}
                        </span>
                      </div>
                      <div className="muted" style={{ marginTop: "0.25rem" }}>
                        {inc.hazard_type} | Status: {inc.status} | Lang: {inc.language}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>

        {/* Column 2: Geospatial Picture & Departmental Findings */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <section className="panel">
            <header className="panel-header">
              <h2 className="panel-title">
                <Layers size={16} /> Geospatial Operational Picture (Leaflet + GeoJSON)
              </h2>
              <span className="muted">Red: Incident | Blue: Simulated Infra</span>
            </header>
            <div className="panel-body">
              <OperationalMap
                incidents={incidents}
                selectedIncidentId={selectedId}
                infrastructure={infrastructure}
                onSelectIncident={setSelectedId}
              />
            </div>
          </section>

          <section className="panel">
            <header className="panel-header">
              <h2 className="panel-title">
                <FileCheck2 size={16} /> Departmental Swarm Analysis & Evidence Traceability
              </h2>
              {detail && (
                <span className="badge badge-navy">{detail.findings.length} findings</span>
              )}
            </header>
            <div className="panel-body">
              {!detail ? (
                <p className="muted">Select an incident to inspect specialist agent outputs.</p>
              ) : (
                <>
                  <div className="data-card">
                    <div className="row-between">
                      <strong>Citizen Report ({detail.incident.information_tier})</strong>
                      <span className="badge badge-amber">{detail.incident.status}</span>
                    </div>
                    <p style={{ margin: "0.4rem 0", fontSize: "0.86rem" }}>
                      {detail.incident.description}
                    </p>
                    <div className="muted">
                      Coordinates: {detail.incident.coordinates.latitude},{" "}
                      {detail.incident.coordinates.longitude} | Affected:{" "}
                      {detail.incident.affected_people}
                    </div>
                  </div>

                  <div className="card-list">
                    {detail.findings.map((finding) => (
                      <div key={finding.finding_id} className="data-card">
                        <div className="row-between">
                          <strong>{finding.agent_id}</strong>
                          <span className="badge badge-amber">
                            {finding.is_simulated ? "SIMULATED / UNVERIFIED" : finding.information_tier}
                          </span>
                        </div>
                        <p style={{ margin: "0.4rem 0", fontSize: "0.84rem" }}>
                          {finding.finding_summary}
                        </p>
                        <div className="muted">
                          Confidence: {Math.round(finding.confidence * 100)}% | Uncertainty:{" "}
                          {finding.uncertainty}
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          </section>
        </div>

        {/* Column 3: Human Approval Gate & Evidence / Audit */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <ApprovalPanel
            approvals={detail?.approvals || []}
            canApprove={canApprove}
            onDecide={handleApprovalDecision}
          />

          <section className="panel">
            <header className="panel-header">
              <h2 className="panel-title">Evidence & Audit Provenance</h2>
              <span className="badge badge-navy">{detail?.evidence.length || 0} evidence</span>
            </header>
            <div className="panel-body">
              {detail?.evidence.map((ev) => (
                <div key={ev.evidence_id} className="data-card">
                  <div className="row-between">
                    <strong>{ev.source_reference}</strong>
                    <span className="badge badge-amber">{ev.verification_status}</span>
                  </div>
                  <p style={{ margin: "0.35rem 0", fontSize: "0.82rem" }}>{ev.observation}</p>
                  <div className="muted">
                    Tier: {ev.information_tier} | Reliability: {Math.round(ev.reliability * 100)}%
                  </div>
                </div>
              ))}
              {(!detail || detail.evidence.length === 0) && (
                <p className="muted">No evidence records linked to the selected incident.</p>
              )}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
