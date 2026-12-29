import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Bot,
  CloudRain,
  Crosshair,
  GitBranch,
  Layers,
  LogOut,
  Mic,
  MicOff,
  Radio,
  Send,
  ShieldAlert,
  Sparkles,
  Wind,
} from "lucide-react";
import { AgentSwarmVisualizer } from "../components/AgentSwarmVisualizer";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { IntelligencePanel } from "../components/IntelligencePanel";
import { OperationalMap } from "../components/OperationalMap";
import { useOperationalSocket } from "../hooks/useOperationalSocket";
import { apiClient } from "../services/api";
import type {
  AgentTraceStep,
  ApprovalDecision,
  DeploymentScope,
  HealthResponse,
  Incident,
  IncidentDetailResponse,
  InfrastructureAsset,
  LanguageCode,
  LiveFeedsResponse,
  SeverityLevel,
  UserProfile,
} from "../types/contracts";

interface DashboardPageProps {
  user: UserProfile;
  onLogout: () => void;
}

type DrawerTab = "swarm" | "cascade" | "approvals";
type MobilePane = "map" | "drawer";

interface SpeechRecLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((ev: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

const PRESETS = [
  {
    label: "Vijayawada Canal Flood",
    text: "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది.",
    location: "Bandar Canal Road near Benz Circle, Vijayawada",
    lat: 16.5062,
    lon: 80.648,
    lang: "te-IN" as LanguageCode,
    severity: "high" as SeverityLevel,
  },
  {
    label: "Vizag Cyclone Surge",
    text: "Heavy cyclone wind and coastal surge near Beach Road threatening KGH ambulance corridor.",
    location: "Beach Road / KGH Corridor, Visakhapatnam",
    lat: 17.7105,
    lon: 83.3168,
    lang: "en-IN" as LanguageCode,
    severity: "critical" as SeverityLevel,
  },
  {
    label: "Kakinada Drain Overflow",
    text: "Kakinada Salt Creek drain overflow అయింది, hospital road లో నీరు నిలిచింది.",
    location: "Salt Creek Outfall near GGH, Kakinada",
    lat: 16.9522,
    lon: 82.2485,
    lang: "te-en-mixed" as LanguageCode,
    severity: "high" as SeverityLevel,
  },
];

export function DashboardPage({ user, onLogout }: DashboardPageProps) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [liveFeeds, setLiveFeeds] = useState<LiveFeedsResponse | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [infrastructure, setInfrastructure] = useState<InfrastructureAsset[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);

  // Voice & Command Dock state
  const [commandText, setCommandText] = useState(PRESETS[0].text);
  const [locationName, setLocationName] = useState(PRESETS[0].location);
  const [targetCoords, setTargetCoords] = useState({ lat: PRESETS[0].lat, lon: PRESETS[0].lon });
  const [language, setLanguage] = useState<LanguageCode>("te-IN");
  const [severity, setSeverity] = useState<SeverityLevel>("high");
  const [scope, setScope] = useState<DeploymentScope>("mandal_office");
  const [runningSwarm, setRunningSwarm] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [recordingClip, setRecordingClip] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Real-time streaming trace & UI tabs
  const [liveTrace, setLiveTrace] = useState<AgentTraceStep[]>([]);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("swarm");
  const [mobilePane, setMobilePane] = useState<MobilePane>("map");

  const speechRecRef = useRef<SpeechRecLike | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const loadSnapshot = useCallback(async () => {
    const [h, list, infra, feeds] = await Promise.all([
      apiClient.getHealth(),
      apiClient.listIncidents(),
      apiClient.listInfrastructure(),
      apiClient.getLiveFeeds(),
    ]);
    setHealth(h);
    setIncidents(list.items);
    setInfrastructure(infra.items);
    setLiveFeeds(feeds);
    if (!selectedId && list.items.length > 0) {
      setSelectedId(list.items[0].incident_id);
    }
  }, [selectedId]);

  const loadDetail = useCallback(async (incidentId: string) => {
    const d = await apiClient.getIncidentDetail(incidentId);
    setDetail(d);
    if (d.intelligence?.agent_trace) {
      setLiveTrace(d.intelligence.agent_trace);
    }
  }, []);

  useEffect(() => {
    void loadSnapshot();
  }, [loadSnapshot]);

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    }
  }, [selectedId, loadDetail]);

  const handleTraceEvent = useCallback((step: AgentTraceStep) => {
    setLiveTrace((prev) => [...prev, step]);
  }, []);

  const wsConnected = useOperationalSocket(
    true,
    () => {
      void loadSnapshot();
      if (selectedId) void loadDetail(selectedId);
    },
    handleTraceEvent
  );

  async function handleMapPick(lat: number, lon: number) {
    setTargetCoords({ lat, lon });
    setSelectedId(null);
    try {
      const geo = await apiClient.reverseGeocode(lat, lon);
      setLocationName(geo.display_name);
    } catch {
      setLocationName(`${lat}, ${lon}`);
    }
  }

  function detectGps() {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition((pos) => {
      void handleMapPick(
        Number(pos.coords.latitude.toFixed(4)),
        Number(pos.coords.longitude.toFixed(4))
      );
    });
  }

  function toggleVoiceOrb() {
    setErrorMsg(null);
    if (dictating && speechRecRef.current) {
      speechRecRef.current.stop();
      setDictating(false);
      return;
    }

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecLike;
      webkitSpeechRecognition?: new () => SpeechRecLike;
    };
    const Rec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Rec) {
      // Fallback: run instant automated voice-to-swarm on the current Telugu/English command
      void handleLaunchSwarm();
      return;
    }
    const rec = new Rec();
    rec.lang = language === "en-IN" ? "en-IN" : "te-IN";
    rec.interimResults = false;
    rec.onresult = (ev) => {
      const spoken = ev.results?.[0]?.[0]?.transcript;
      if (spoken) {
        setCommandText(spoken);
        void handleLaunchSwarm(spoken);
      }
    };
    rec.onerror = (ev) => {
      setErrorMsg(`Mic dictation: ${ev.error}`);
      setDictating(false);
    };
    rec.onend = () => setDictating(false);
    speechRecRef.current = rec;
    rec.start();
    setDictating(true);
  }

  async function toggleAudioClipRecord() {
    setErrorMsg(null);
    if (recordingClip && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setRecordingClip(false);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setErrorMsg("Microphone capture unavailable in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        const bytes = new Uint8Array(await blob.arrayBuffer());
        let binary = "";
        for (let i = 0; i < bytes.byteLength; i += 1) {
          binary += String.fromCharCode(bytes[i]);
        }
        setRunningSwarm(true);
        setLiveTrace([]);
        setDrawerTab("swarm");
        try {
          const wf = await apiClient.runAutoVoiceWorkflow({
            audio_base64: btoa(binary),
            reported_location: locationName,
            latitude: targetCoords.lat,
            longitude: targetCoords.lon,
            language_hint: language,
          });
          setCommandText(wf.incident.description);
          setSelectedId(wf.incident.incident_id);
          setDetail(wf);
          if (wf.intelligence?.agent_trace) setLiveTrace(wf.intelligence.agent_trace);
          await loadSnapshot();
        } catch (err) {
          setErrorMsg(err instanceof Error ? err.message : "Audio transcription failed");
        } finally {
          setRunningSwarm(false);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecordingClip(true);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Microphone permission denied");
    }
  }

  async function handleLaunchSwarm(overrideText?: string) {
    const textToRun = (overrideText ?? commandText).trim();
    if (!textToRun) return;
    setErrorMsg(null);
    setLiveTrace([]);
    setRunningSwarm(true);
    setDrawerTab("swarm");

    try {
      const wf = await apiClient.submitIncidentWorkflow({
        hazard_type: "multi_hazard",
        description: textToRun,
        reported_location: locationName,
        latitude: targetCoords.lat,
        longitude: targetCoords.lon,
        language,
        severity,
        affected_people: severity === "critical" ? 500 : 180,
        deployment_scope: scope,
      });
      setSelectedId(wf.incident.incident_id);
      setDetail(wf);
      if (wf.intelligence?.agent_trace) {
        setLiveTrace(wf.intelligence.agent_trace);
      }
      await loadSnapshot();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Swarm execution failed");
    } finally {
      setRunningSwarm(false);
    }
  }

  async function handleApprovalDecision(
    approvalId: string,
    decision: ApprovalDecision,
    reason: string
  ) {
    await apiClient.decideApproval(approvalId, decision, reason);
    if (selectedId) await loadDetail(selectedId);
    await loadSnapshot();
  }

  const canApprove =
    user.role === "district_collector" ||
    user.role === "revenue_coordinator" ||
    user.role === "system_admin";

  const pendingApprovalsCount =
    detail?.approvals.filter((a) => a.decision === "pending").length || 0;

  const rawWeather = detail?.intelligence?.weather_context;
  const liveWeather =
    rawWeather && rawWeather.temperature_c !== undefined
      ? rawWeather
      : liveFeeds?.weather_stations?.[0];

  return (
    <div className="command-shell">
      {/* Top Tactical Bar with Live AP Weather Ticker */}
      <header className="command-topbar">
        <div className="brand-group">
          <span className="brand-badge">PRALAYA-X</span>
          <h1 className="brand-title">Swarm Command</h1>
        </div>

        <div className="weather-ticker" aria-label="Live AP Weather Telemetry">
          {(liveFeeds?.weather_stations || []).map((st) => (
            <span key={st.name} className="weather-chip">
              <CloudRain size={12} />
              <strong>{st.name.split(" ")[0]}</strong> {st.temperature_c}°C ·{" "}
              {st.precipitation_mm}mm · {st.wind_speed_kmh}km/h
            </span>
          ))}
        </div>

        <div className="topbar-meta">
          <span className={`status-pill ${wsConnected ? "live" : ""}`}>
            <Radio size={12} /> {wsConnected ? "WS Live" : "WS Ready"}
          </span>
          <span className="status-pill">
            AI: {health?.providers?.ai || "..."} | STT: {health?.providers?.voice_stt || "..."}
          </span>
          <span className={`status-pill ${health?.database?.connected ? "live" : ""}`}>
            <Activity size={12} /> DB: {health?.database?.connected ? "OK" : "..."}
          </span>
          <span className="status-pill">
            {liveFeeds?.live_hazards?.length || 0} Alerts
          </span>
          <button type="button" className="btn btn-secondary" onClick={onLogout}>
            <LogOut size={13} /> Sign Out
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <main className="command-workspace">
        {/* Left: Full-Bleed Map + Floating HUD + Floating Voice Command Dock */}
        <section className={`map-stage ${mobilePane !== "map" ? "mobile-hide" : ""}`}>
          <OperationalMap
            incidents={incidents}
            selectedIncidentId={selectedId}
            infrastructure={infrastructure}
            intelligence={detail?.intelligence || null}
            liveHazards={liveFeeds?.live_hazards || []}
            targetCoords={targetCoords}
            onSelectIncident={(id) => {
              setSelectedId(id);
              setMobilePane("drawer");
            }}
            onMapPickLocation={(lat, lon) => void handleMapPick(lat, lon)}
          />

          {/* Top Floating HUD */}
          <div className="map-hud-top">
            <span className="hud-pill">
              <Sparkles size={13} /> Click anywhere on map to target real OSM facilities
            </span>
            {liveWeather && (
              <span className="hud-pill">
                <Wind size={13} /> {String(liveWeather.temperature_c)}°C ·{" "}
                {String(liveWeather.precipitation_mm)}mm rain ·{" "}
                {String(liveWeather.wind_speed_kmh)}km/h ({String(liveWeather.source)})
              </span>
            )}
          </div>

          {/* Bottom Floating Voice Command Dock */}
          <div className="voice-dock">
            {errorMsg && <div className="alert-banner alert-error">{errorMsg}</div>}

            <div className="voice-dock-row">
              <button
                type="button"
                className={`voice-orb ${dictating ? "listening" : ""}`}
                onClick={toggleVoiceOrb}
                title="Speak Telugu/English or Launch Voice Swarm"
                disabled={runningSwarm}
              >
                {dictating ? <MicOff size={20} /> : <Mic size={20} />}
              </button>

              <input
                className="voice-input-main"
                aria-label="Voice or Hazard Command"
                placeholder="Speak or type hazard in Telugu, English, or Tenglish..."
                value={commandText}
                onChange={(e) => setCommandText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void handleLaunchSwarm();
                }}
              />

              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleLaunchSwarm()}
                disabled={runningSwarm}
              >
                <Send size={15} /> {runningSwarm ? "Swarming..." : "Launch Swarm"}
              </button>
            </div>

            <div className="dock-chips">
              <div className="chip-group">
                {PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    className="chip-btn"
                    onClick={() => {
                      setCommandText(p.text);
                      setLocationName(p.location);
                      setTargetCoords({ lat: p.lat, lon: p.lon });
                      setLanguage(p.lang);
                      setSeverity(p.severity);
                    }}
                  >
                    {p.label}
                  </button>
                ))}
                <button type="button" className="chip-btn" onClick={detectGps}>
                  <Crosshair size={11} /> GPS
                </button>
                <button
                  type="button"
                  className="chip-btn"
                  onClick={() => void toggleAudioClipRecord()}
                  disabled={runningSwarm}
                >
                  {recordingClip ? "Stop & Send Audio" : "Sarvam/Whisper Clip"}
                </button>
              </div>

              <div className="chip-group">
                <span className="muted">{locationName.slice(0, 36)}</span>
                <select
                  aria-label="Language"
                  className="chip-btn"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as LanguageCode)}
                >
                  <option value="te-IN">తెలుగు</option>
                  <option value="en-IN">English</option>
                  <option value="te-en-mixed">Tenglish</option>
                </select>
                <select
                  aria-label="Scope"
                  className="chip-btn"
                  value={scope}
                  onChange={(e) => setScope(e.target.value as DeploymentScope)}
                >
                  <option value="mandal_office">Mandal</option>
                  <option value="municipal_ward">Municipal</option>
                  <option value="college_campus">Campus</option>
                  <option value="district_command">District</option>
                </select>
              </div>
            </div>
          </div>
        </section>

        {/* Right: Live Agent Swarm, Cascade & Planning, Human Approval Drawer */}
        <aside className={`intelligence-drawer ${mobilePane !== "drawer" ? "mobile-hide" : ""}`}>
          <div className="drawer-tabs">
            <button
              type="button"
              className={`drawer-tab ${drawerTab === "swarm" ? "active" : ""}`}
              onClick={() => setDrawerTab("swarm")}
            >
              <Bot size={14} /> Swarm Live
            </button>
            <button
              type="button"
              className={`drawer-tab ${drawerTab === "cascade" ? "active" : ""}`}
              onClick={() => setDrawerTab("cascade")}
            >
              <GitBranch size={14} /> Cascades & Plan
            </button>
            <button
              type="button"
              className={`drawer-tab ${drawerTab === "approvals" ? "active" : ""}`}
              onClick={() => setDrawerTab("approvals")}
            >
              <ShieldAlert size={14} /> Approvals ({pendingApprovalsCount})
            </button>
          </div>

          <div className="drawer-scroll">
            {drawerTab === "swarm" && (
              <AgentSwarmVisualizer
                running={runningSwarm}
                liveTrace={liveTrace}
                findings={detail?.findings || []}
              />
            )}

            {drawerTab === "cascade" && (
              <IntelligencePanel
                intelligence={detail?.intelligence}
                language={detail?.incident.language || language}
              />
            )}

            {drawerTab === "approvals" && (
              <>
                <ApprovalPanel
                  approvals={detail?.approvals || []}
                  canApprove={canApprove}
                  onDecide={handleApprovalDecision}
                />

                <section className="panel">
                  <header className="panel-header">
                    <h2 className="panel-title">Evidence & Audit Provenance</h2>
                    <span className="badge badge-navy">
                      {detail?.evidence.length || 0} items
                    </span>
                  </header>
                  <div className="panel-body">
                    {detail?.evidence.map((ev) => (
                      <div key={ev.evidence_id} className="data-card">
                        <div className="row-between">
                          <strong>{ev.source_reference}</strong>
                          <span className="badge badge-amber">{ev.verification_status}</span>
                        </div>
                        <p style={{ margin: "0.35rem 0", fontSize: "0.82rem" }}>
                          {ev.observation}
                        </p>
                        <div className="muted">
                          Tier: {ev.information_tier} | Reliability:{" "}
                          {Math.round(ev.reliability * 100)}%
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
                                  "Corroborated during officer check"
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
                                  "Disputed by officer"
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
                  </div>
                </section>
              </>
            )}
          </div>
        </aside>
      </main>

      {/* Mobile View Toggle */}
      <nav className="mobile-nav" aria-label="Mobile Switcher">
        <button
          type="button"
          className={`mobile-nav-btn ${mobilePane === "map" ? "active" : ""}`}
          onClick={() => setMobilePane("map")}
        >
          <Layers size={16} /> Map & Voice
        </button>
        <button
          type="button"
          className={`mobile-nav-btn ${mobilePane === "drawer" ? "active" : ""}`}
          onClick={() => setMobilePane("drawer")}
        >
          <Bot size={16} /> Swarm & Approvals
        </button>
      </nav>
    </div>
  );
}
