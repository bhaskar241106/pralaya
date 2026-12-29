import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  FileCheck2,
  GitBranch,
  Layers,
  LogOut,
  MapPin,
  Mic,
  Radio,
  ShieldAlert,
  WifiOff,
} from "lucide-react";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { IntelligencePanel } from "../components/IntelligencePanel";
import { OperationalMap } from "../components/OperationalMap";
import { VoiceIntakePanel } from "../components/VoiceIntakePanel";
import { useOperationalSocket } from "../hooks/useOperationalSocket";
import { apiClient } from "../services/api";
import type {
  ApprovalDecision,
  DeploymentScope,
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

type MobileTab = "voice" | "map" | "cascade" | "approvals";

interface OfflineReportPayload {
  hazard_type: string;
  description: string;
  reported_location: string;
  latitude: number;
  longitude: number;
  language: LanguageCode;
  severity: SeverityLevel;
  affected_people: number;
  deployment_scope: DeploymentScope;
}

const OFFLINE_QUEUE_KEY = "pralaya_offline_reports_v1";

export function DashboardPage({ user, onLogout }: DashboardPageProps) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [infrastructure, setInfrastructure] = useState<InfrastructureAsset[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);
  const [loadingWorkflow, setLoadingWorkflow] = useState(false);
  const [online, setOnline] = useState<boolean>(navigator.onLine);
  const [mobileTab, setMobileTab] = useState<MobileTab>("voice");
  const [offlineQueueCount, setOfflineQueueCount] = useState<number>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(OFFLINE_QUEUE_KEY) || "[]");
      return Array.isArray(saved) ? saved.length : 0;
    } catch {
      return 0;
    }
  });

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

  const syncOfflineReports = useCallback(async () => {
    if (!navigator.onLine) return;
    let queued: OfflineReportPayload[] = [];
    try {
      queued = JSON.parse(localStorage.getItem(OFFLINE_QUEUE_KEY) || "[]");
    } catch {
      queued = [];
    }
    if (!Array.isArray(queued) || queued.length === 0) return;

    const remaining: OfflineReportPayload[] = [];
    for (const item of queued) {
      try {
        const wf = await apiClient.submitIncidentWorkflow(item);
        setSelectedId(wf.incident.incident_id);
        setDetail(wf);
      } catch {
        remaining.push(item);
      }
    }
    localStorage.setItem(OFFLINE_QUEUE_KEY, JSON.stringify(remaining));
    setOfflineQueueCount(remaining.length);
    await loadSnapshot();
  }, [loadSnapshot]);

  useEffect(() => {
    const handleOnline = () => {
      setOnline(true);
      void syncOfflineReports();
    };
    const handleOffline = () => setOnline(false);

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [syncOfflineReports]);

  useEffect(() => {
    if (online) {
      void loadSnapshot();
    }
  }, [online, loadSnapshot]);

  useEffect(() => {
    if (selectedId && online) {
      void loadDetail(selectedId);
    }
  }, [selectedId, online, loadDetail]);

  const wsConnected = useOperationalSocket(online, () => {
    void loadSnapshot();
    if (selectedId) {
      void loadDetail(selectedId);
    }
  });

  async function handleAutoVoiceWorkflow(params: {
    audio_base64?: string;
    sample_transcript?: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }) {
    setLoadingWorkflow(true);
    try {
      const wf = await apiClient.runAutoVoiceWorkflow(params);
      setSelectedId(wf.incident.incident_id);
      setDetail(wf);
      setMobileTab("cascade");
      await loadSnapshot();
    } finally {
      setLoadingWorkflow(false);
    }
  }

  async function handleSubmitWorkflow(params: OfflineReportPayload) {
    if (!navigator.onLine) {
      const existing = JSON.parse(localStorage.getItem(OFFLINE_QUEUE_KEY) || "[]");
      const next = [...(Array.isArray(existing) ? existing : []), params];
      localStorage.setItem(OFFLINE_QUEUE_KEY, JSON.stringify(next));
      setOfflineQueueCount(next.length);
      return;
    }

    setLoadingWorkflow(true);
    try {
      const wf = await apiClient.submitIncidentWorkflow(params);
      setSelectedId(wf.incident.incident_id);
      setDetail(wf);
      setMobileTab("cascade");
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
              12-Capability Voice-First Swarm | Human-Supervised Decision Support
            </p>
          </div>
        </div>

        <div className="topbar-meta">
          {!online && (
            <span className="status-pill simulated">
              <WifiOff size={13} /> Offline ({offlineQueueCount} queued)
            </span>
          )}
          <span className="status-pill simulated">MOCK PROVIDERS (PHASE 1/2)</span>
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
        <div className={`grid-col ${mobileTab === "voice" ? "mobile-active" : ""}`}>
          <VoiceIntakePanel
            online={online}
            onProcessVoice={(p) => apiClient.processVoice(p)}
            onAutoVoiceWorkflow={handleAutoVoiceWorkflow}
            onSubmitWorkflow={handleSubmitWorkflow}
            loading={loadingWorkflow}
          />

          <section className="panel">
            <header className="panel-header">
              <h2 className="panel-title">
                <MapPin size={16} /> Active Incidents ({incidents.length})
              </h2>
            </header>
            <div className="panel-body">
              {incidents.length === 0 ? (
                <p className="muted">
                  No incidents recorded yet. Use One-Tap Voice → Swarm above.
                </p>
              ) : (
                <div className="card-list">
                  {incidents.map((inc) => (
                    <button
                      key={inc.incident_id}
                      type="button"
                      onClick={() => {
                        setSelectedId(inc.incident_id);
                        setMobileTab("map");
                      }}
                      className={`data-card ${
                        inc.incident_id === selectedId ? "selected" : ""
                      } ${
                        inc.severity === "high" || inc.severity === "critical" ? "hazard-high" : ""
                      }`}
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
                        {inc.hazard_type} | {inc.deployment_scope} | {inc.status}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>

        {/* Column 2: Geospatial Map & Departmental Swarm Findings */}
        <div
          className={`grid-col ${
            mobileTab === "map" || mobileTab === "cascade" ? "mobile-active" : ""
          }`}
        >
          <section className={`panel ${mobileTab === "cascade" ? "mobile-hide" : ""}`}>
            <header className="panel-header">
              <h2 className="panel-title">
                <Layers size={16} /> Geospatial Operational Map (Buffer + Dijkstra)
              </h2>
              <span className="muted">Red: Hazard | Green: Safe Route</span>
            </header>
            <div className="panel-body">
              <OperationalMap
                incidents={incidents}
                selectedIncidentId={selectedId}
                infrastructure={infrastructure}
                intelligence={detail?.intelligence || null}
                onSelectIncident={setSelectedId}
              />
            </div>
          </section>

          <div className={mobileTab === "map" ? "mobile-hide" : ""}>
            <IntelligencePanel
              intelligence={detail?.intelligence}
              language={detail?.incident.language || "te-IN"}
            />
          </div>

          <section className={`panel ${mobileTab === "map" ? "mobile-hide" : ""}`}>
            <header className="panel-header">
              <h2 className="panel-title">
                <FileCheck2 size={16} /> Specialist Swarm Analysis
              </h2>
              {detail && (
                <span className="badge badge-navy">{detail.findings.length} findings</span>
              )}
            </header>
            <div className="panel-body">
              {!detail ? (
                <p className="muted">Select an incident to inspect specialist agent outputs.</p>
              ) : (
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
                        Confidence: {Math.round(finding.confidence * 100)}% | {finding.uncertainty}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>

        {/* Column 3: Human Approval Gate & Evidence Provenance */}
        <div className={`grid-col ${mobileTab === "approvals" ? "mobile-active" : ""}`}>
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
                  {ev.verification_status === "unverified" && (
                    <div style={{ display: "flex", gap: "0.4rem", marginTop: "0.45rem" }}>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ padding: "0.25rem 0.55rem", fontSize: "0.75rem" }}
                        onClick={async () => {
                          await apiClient.verifyEvidence(
                            ev.evidence_id,
                            "corroborating",
                            "Corroborated by officer during operational check"
                          );
                          if (selectedId) await loadDetail(selectedId);
                        }}
                      >
                        Mark Corroborating
                      </button>
                      <button
                        type="button"
                        className="btn btn-reject"
                        style={{ padding: "0.25rem 0.55rem", fontSize: "0.75rem" }}
                        onClick={async () => {
                          await apiClient.verifyEvidence(
                            ev.evidence_id,
                            "disputed",
                            "Disputed by field officer"
                          );
                          if (selectedId) await loadDetail(selectedId);
                        }}
                      >
                        Dispute
                      </button>
                    </div>
                  )}
                </div>
              ))}
              {(!detail || detail.evidence.length === 0) && (
                <p className="muted">No evidence records linked to the selected incident.</p>
              )}
            </div>
          </section>
        </div>
      </main>

      {/* Mobile / Tablet Bottom Navigation Bar for Any-Device Usability */}
      <nav className="mobile-nav" aria-label="Mobile Navigation">
        <button
          type="button"
          className={`mobile-nav-btn ${mobileTab === "voice" ? "active" : ""}`}
          onClick={() => setMobileTab("voice")}
        >
          <Mic size={18} />
          <span>Voice</span>
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${mobileTab === "map" ? "active" : ""}`}
          onClick={() => setMobileTab("map")}
        >
          <Layers size={18} />
          <span>Map</span>
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${mobileTab === "cascade" ? "active" : ""}`}
          onClick={() => setMobileTab("cascade")}
        >
          <GitBranch size={18} />
          <span>Cascade</span>
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${mobileTab === "approvals" ? "active" : ""}`}
          onClick={() => setMobileTab("approvals")}
        >
          <ShieldAlert size={18} />
          <span>Approve</span>
        </button>
      </nav>
    </div>
  );
}
