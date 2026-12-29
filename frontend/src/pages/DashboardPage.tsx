import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bot,
  CloudRain,
  Crosshair,
  GitBranch,
  Layers,
  Mic,
  Plus,
  Send,
  ShieldAlert,
  Sparkles,
  Wind,
} from "lucide-react";
import { AgentSwarmVisualizer } from "../components/AgentSwarmVisualizer";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { IntelligencePanel } from "../components/IntelligencePanel";
import { OperationalMap } from "../components/OperationalMap";
import { TopBarNav, type AppView } from "../components/TopBarNav";
import { PHASE_LABELS, VoiceDock } from "../components/VoiceDock";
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
import type { VoiceAssistantState } from "../voice/useVoiceAssistant";

interface DashboardPageProps {
  user: UserProfile;
  assistant: VoiceAssistantState;
  /** Tab opened by voice; a new object each time so the same tab can be asked for twice. */
  requestedTab?: { tab: DrawerTab } | null;
  initialIncidentId?: string | null;
  onActiveIncidentChange?: (id: string | null, label?: string | null) => void;
  onNavigate: (view: AppView) => void;
  onLogout: () => void;
}

export type DrawerTab = "swarm" | "cascade" | "approvals";
type MobilePane = "map" | "drawer";

/** Shown until a real position is known; nothing can be submitted before then. */
const LOCATION_PENDING = "Detecting Live Sector...";

const PRESETS = [
  {
    label: "Vijayawada Flood",
    text: "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది.",
    location: "Bandar Canal Road near Benz Circle, Vijayawada",
    lat: 16.5062,
    lon: 80.648,
    lang: "te-IN" as LanguageCode,
    severity: "high" as SeverityLevel,
  },
  {
    label: "Vizag Cyclone",
    text: "Heavy cyclone wind and coastal surge near Beach Road threatening KGH ambulance corridor.",
    location: "Beach Road / KGH Corridor, Visakhapatnam",
    lat: 17.7105,
    lon: 83.3168,
    lang: "en-IN" as LanguageCode,
    severity: "critical" as SeverityLevel,
  },
  {
    label: "Kakinada Drain",
    text: "Kakinada Salt Creek drain overflow అయింది, hospital road లో నీరు నిలిచింది.",
    location: "Salt Creek Outfall near GGH, Kakinada",
    lat: 16.9522,
    lon: 82.2485,
    lang: "te-en-mixed" as LanguageCode,
    severity: "high" as SeverityLevel,
  },
];

export function DashboardPage({
  user,
  assistant,
  requestedTab,
  initialIncidentId,
  onActiveIncidentChange,
  onNavigate,
  onLogout,
}: DashboardPageProps) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [providerPool, setProviderPool] = useState<{
    active_ai_mode: string;
    active_voice_mode: string;
  } | null>(null);
  const [liveFeeds, setLiveFeeds] = useState<LiveFeedsResponse | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [infrastructure, setInfrastructure] = useState<InfrastructureAsset[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(initialIncidentId ?? null);
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);

  const cachedSector = (() => {
    try {
      const raw = sessionStorage.getItem("pralaya_live_sector");
      if (!raw) return null;
      const parsed = JSON.parse(raw) as {
        lat?: number;
        lon?: number;
        label?: string;
        source?: string;
      };
      if (typeof parsed.lat === "number" && typeof parsed.lon === "number") {
        return parsed;
      }
    } catch {
      // ignore storage errors
    }
    return null;
  })();

  // Command Pill state (starts clean on user's live location, never locked to Vijayawada)
  const [commandText, setCommandText] = useState("");
  const [locationName, setLocationName] = useState(
    cachedSector?.label || LOCATION_PENDING
  );
  const [targetCoords, setTargetCoords] = useState({
    lat: cachedSector?.lat ?? PRESETS[0].lat,
    lon: cachedSector?.lon ?? PRESETS[0].lon,
  });
  const manualLocationRef = useRef(false);
  const [focusPoint, setFocusPoint] = useState<{
    lat: number;
    lon: number;
    label?: string;
    assetId?: string;
  } | null>(
    cachedSector?.lat !== undefined && cachedSector?.lon !== undefined
      ? {
          lat: cachedSector.lat,
          lon: cachedSector.lon,
          label: cachedSector.label,
        }
      : null
  );
  const [language, setLanguage] = useState<LanguageCode>("te-IN");
  const [severity, setSeverity] = useState<SeverityLevel>("high");
  const [scope, setScope] = useState<DeploymentScope>("mandal_office");
  const [runningSwarm, setRunningSwarm] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pointWeather, setPointWeather] = useState<{
    temperature_c: number;
    precipitation_mm: number;
    wind_speed_kmh: number;
    river_discharge_m3s?: number;
  } | null>(null);

  const [liveTrace, setLiveTrace] = useState<AgentTraceStep[]>([]);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("swarm");
  const [mobilePane, setMobilePane] = useState<MobilePane>("map");

  const selectedIdRef = useRef<string | null>(selectedId);
  selectedIdRef.current = selectedId;
  const hasAutoSelectedRef = useRef<boolean>(Boolean(initialIncidentId));

  useEffect(() => {
    if (!requestedTab) return;
    setDrawerTab(requestedTab.tab);
    setMobilePane("drawer");
  }, [requestedTab]);

  const loadSnapshot = useCallback(async (isCancelled?: () => boolean) => {
    // Load fast local API state first so incident history appears immediately
    const [hRes, poolRes, listRes] = await Promise.allSettled([
      apiClient.getHealth(),
      apiClient.getProviderPoolHealth(),
      apiClient.listIncidents(),
    ]);
    if (isCancelled?.()) return;
    if (hRes.status === "fulfilled") setHealth(hRes.value);
    if (poolRes.status === "fulfilled") setProviderPool(poolRes.value);
    if (listRes.status === "fulfilled") {
      setIncidents(listRes.value.items);
      if (
        initialIncidentId &&
        !selectedIdRef.current &&
        !hasAutoSelectedRef.current &&
        listRes.value.items.length > 0
      ) {
        hasAutoSelectedRef.current = true;
        setSelectedId(initialIncidentId);
      }
    }

    // Load regional weather feeds (OSM facilities load live around user's active coordinates)
    void apiClient
      .getLiveFeeds()
      .then((feeds) => {
        if (!isCancelled?.()) setLiveFeeds(feeds);
      })
      .catch(() => {});
  }, [initialIncidentId]);

  const loadDetail = useCallback(async (incidentId: string) => {
    try {
      const d = await apiClient.getIncidentDetail(incidentId);
      if (selectedIdRef.current !== incidentId) return;
      setDetail(d);
      if (d.intelligence?.agent_trace) {
        setLiveTrace(d.intelligence.agent_trace);
      }
    } catch (err) {
      if (selectedIdRef.current === incidentId) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to load incident details");
      }
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void loadSnapshot(() => cancelled);
    const timer = setInterval(() => {
      void apiClient
        .getLiveFeeds()
        .then((feeds) => {
          if (!cancelled) setLiveFeeds(feeds);
        })
        .catch(() => {});
    }, 45000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [loadSnapshot]);

  // Detect live device GPS / GeoIP sector immediately on mount when no preset incident is open
  useEffect(() => {
    if (initialIncidentId) return;
    let cancelled = false;
    let gpsResolved = false;

    const loadLiveAssetsFor = async (lat: number, lon: number) => {
      try {
        const osm = await apiClient.listLiveOsmAssets(lat, lon, 6000);
        if (cancelled) return;
        if (osm.items.length > 0) {
          setInfrastructure(osm.items);
          return;
        }
      } catch {
        // fallback below
      }
      apiClient
        .listInfrastructure()
        .then((infra) => {
          if (!cancelled) setInfrastructure(infra.items);
        })
        .catch(() => {});
    };
    const syncOrigin = (lat?: number, lon?: number) => {
      apiClient
        .getPublicTelemetry(lat, lon)
        .then((pub) => {
          if (cancelled || (gpsResolved && lat === undefined)) return;
          setPointWeather(pub.point_weather);
          const located = pub.sector.source !== "regional-anchor";
          if (located && !selectedIdRef.current && !manualLocationRef.current) {
            setTargetCoords({ lat: pub.sector.latitude, lon: pub.sector.longitude });
            setLocationName(pub.sector.label);
            setFocusPoint({
              lat: pub.sector.latitude,
              lon: pub.sector.longitude,
              label: pub.sector.label,
            });
            try {
              sessionStorage.setItem(
                "pralaya_live_sector",
                JSON.stringify({
                  lat: pub.sector.latitude,
                  lon: pub.sector.longitude,
                  label: pub.sector.label,
                  source: pub.sector.source,
                })
              );
            } catch {
              // ignore storage errors
            }
          }
          void loadLiveAssetsFor(pub.sector.latitude, pub.sector.longitude);
        })
        .catch(() => {});
    };

    if (navigator.geolocation) {
      const quickTimer = setTimeout(() => {
        if (!gpsResolved && !cancelled) syncOrigin();
      }, 600);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          gpsResolved = true;
          clearTimeout(quickTimer);
          const gpsLat = Number(pos.coords.latitude.toFixed(4));
          const gpsLon = Number(pos.coords.longitude.toFixed(4));
          if (!selectedIdRef.current && !manualLocationRef.current) {
            setTargetCoords({ lat: gpsLat, lon: gpsLon });
            setFocusPoint({ lat: gpsLat, lon: gpsLon, label: "Live GPS" });
          }
          syncOrigin(gpsLat, gpsLon);
        },
        () => {
          clearTimeout(quickTimer);
          if (!gpsResolved) syncOrigin();
        },
        { timeout: 2200 }
      );
      return () => {
        cancelled = true;
        clearTimeout(quickTimer);
      };
    }
    syncOrigin();
    return () => {
      cancelled = true;
    };
  }, [initialIncidentId]);

  useEffect(() => {
    if (initialIncidentId) {
      setSelectedId(initialIncidentId);
    }
  }, [initialIncidentId]);

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    }
  }, [selectedId, loadDetail]);

  useEffect(() => {
    onActiveIncidentChange?.(
      selectedId,
      selectedId === null
        ? null
        : detail?.incident.incident_id === selectedId
          ? detail.incident.reported_location
          : undefined
    );
  }, [detail, onActiveIncidentChange, selectedId]);

  const handleTraceEvent = useCallback((step: AgentTraceStep) => {
    setLiveTrace((prev) => [...prev, step]);
  }, []);

  const refreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (refreshTimerRef.current) {
        clearTimeout(refreshTimerRef.current);
        refreshTimerRef.current = null;
      }
    };
  }, []);

  const scheduleOperationalRefresh = useCallback(() => {
    if (refreshTimerRef.current) {
      clearTimeout(refreshTimerRef.current);
    }
    refreshTimerRef.current = setTimeout(() => {
      refreshTimerRef.current = null;
      void loadSnapshot();
      if (selectedIdRef.current) {
        void loadDetail(selectedIdRef.current);
      }
    }, 500);
  }, [loadDetail, loadSnapshot]);

  const handleSocketEvent = useCallback(
    (event: string) => {
      if (
        event === "incident_analyzed" ||
        event === "approval_decided" ||
        event === "field_report_received" ||
        event === "pipeline_failed"
      ) {
        scheduleOperationalRefresh();
      }
    },
    [scheduleOperationalRefresh]
  );

  const wsConnected = useOperationalSocket(true, handleSocketEvent, handleTraceEvent);

  const handleSelectIncident = useCallback((id: string) => {
    setSelectedId(id);
    setFocusPoint(null);
    setMobilePane("drawer");
  }, []);

  async function handleMapPick(lat: number, lon: number) {
    manualLocationRef.current = true;
    setTargetCoords({ lat, lon });
    setFocusPoint({ lat, lon });
    setSelectedId(null);
    try {
      const [geoRes, pubRes, osmRes] = await Promise.allSettled([
        apiClient.reverseGeocode(lat, lon),
        apiClient.getPublicTelemetry(lat, lon),
        apiClient.listLiveOsmAssets(lat, lon, 6000),
      ]);
      if (geoRes.status === "fulfilled") setLocationName(geoRes.value.display_name);
      else setLocationName(`${lat}, ${lon}`);
      if (pubRes.status === "fulfilled") setPointWeather(pubRes.value.point_weather);
      if (osmRes.status === "fulfilled" && osmRes.value.items.length > 0) {
        setInfrastructure(osmRes.value.items);
      }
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

  async function handleLaunchSwarm(overrideText?: string) {
    const textToRun = (overrideText ?? commandText).trim();
    if (!textToRun) return;
    if (locationName === LOCATION_PENDING) {
      setErrorMsg("Location unknown. Click the place on the map, or turn on location.");
      return;
    }
    setErrorMsg(null);
    setLiveTrace([]);
    setFocusPoint(null);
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

  async function handleAnalyzeFieldIncident() {
    if (!selectedId) return;
    setErrorMsg(null);
    setLiveTrace([]);
    setRunningSwarm(true);
    setDrawerTab("swarm");
    try {
      const wf = await apiClient.analyzeExistingIncident(selectedId);
      setDetail(wf);
      if (wf.intelligence?.agent_trace) {
        setLiveTrace(wf.intelligence.agent_trace);
      }
      await loadSnapshot();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to analyze field report");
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
      : pointWeather || liveFeeds?.weather_stations?.[0];

  return (
    <div className="console-page-frame">
      <TopBarNav
        activeView="console"
        user={user}
        activeIncidentLabel={detail?.incident.reported_location}
        variant="docked"
        onNavigate={onNavigate}
        onLogout={onLogout}
      />
      <div className="mistral-shell">
        {/* Left Sidebar Rail (Thread History + Voice Shortcut) */}
        <aside className="sidebar-rail">
          <button
            type="button"
            className="sidebar-new-btn"
          onClick={() => {
            setSelectedId(null);
            setDetail(null);
            setLiveTrace([]);
            setFocusPoint(null);
            setMobilePane("map");
          }}
        >
          <Plus size={15} /> New Hazard Assessment
        </button>

        <button
          type="button"
          className="sidebar-voice-btn"
          onClick={() => onNavigate("voice")}
        >
          <Mic size={14} /> Switch to Hands-Free Voice
        </button>

        <div className="guide-steps">
          <div className="sidebar-section-title" style={{ padding: 0 }}>
            How It Works
          </div>
          <div className="guide-step">
            <span className="guide-num">1</span>
            <span>Say what happened and where</span>
          </div>
          <div className="guide-step">
            <span className="guide-num">2</span>
            <span>Listen to the assessment</span>
          </div>
          <div className="guide-step">
            <span className="guide-num">3</span>
            <span>Say approve, then confirm</span>
          </div>
        </div>

        <div className="sidebar-section-title">Recent Incidents ({incidents.length})</div>
        <div className="thread-list">
          {incidents.map((inc) => (
            <button
              key={inc.incident_id}
              type="button"
              className={`thread-item ${inc.incident_id === selectedId ? "active" : ""}`}
              onClick={() => {
                setSelectedId(inc.incident_id);
                setFocusPoint(null);
              }}
            >
              <div className="thread-title">{inc.reported_location}</div>
              <div className="thread-meta">
                <span>{inc.severity}</span>
                <span>{inc.status}</span>
              </div>
            </button>
          ))}
          {incidents.length === 0 && (
            <div className="muted" style={{ padding: "0.25rem" }}>
              No incidents yet. Launch one from the command bar.
            </div>
          )}
        </div>

        <div className="sidebar-footer">
          <div className="muted" style={{ fontWeight: 600, color: "var(--text-primary)" }}>
            {user.full_name}
          </div>
          <div className="row-between">
            <span className="muted">{user.role.replace("_", " ")}</span>
            <span className="badge badge-green">Authorized</span>
          </div>
        </div>
      </aside>

      {/* Main Content Stage */}
      <div className="main-stage">
        {/* Clean Editorial Topbar with Live Clickable AP Weather Pills */}
        <header className="editorial-topbar">
          <div className="weather-strip" aria-label="Live Sector & Regional Weather">
            {pointWeather && (
              <button
                type="button"
                className="weather-pill"
                title="Live weather at your active map sector"
                onClick={detectGps}
              >
                <Crosshair size={12} color="#0071e3" />
                <strong>{locationName.split(",")[0]}</strong> {pointWeather.temperature_c}°C ·{" "}
                {pointWeather.precipitation_mm}mm
              </button>
            )}
            {(liveFeeds?.weather_stations || []).map((st) => (
              <button
                key={st.name}
                type="button"
                className="weather-pill"
                title="Click to jump map to this station"
                onClick={() => void handleMapPick(st.lat, st.lon)}
              >
                <CloudRain size={12} color="#fa500f" />
                <strong>{st.name.split(" ")[0]}</strong> {st.temperature_c}°C ·{" "}
                {st.precipitation_mm}mm
              </button>
            ))}
          </div>

          <div className="status-group">
            <span className="status-dot-pill">
              <span className={`dot ${wsConnected ? "ok" : ""}`} />
              {wsConnected ? "Live Stream" : "Connected"}
            </span>
            <span className="status-dot-pill">
              <span className={`dot ${health?.database?.connected ? "ok" : "warn"}`} />
              {providerPool?.active_ai_mode || `AI: ${health?.providers?.ai || "hybrid"}`} ·{" "}
              {providerPool?.active_voice_mode || `Voice: ${health?.providers?.voice_stt || "hybrid"}`}
            </span>
            <span className="status-dot-pill">
              {liveFeeds?.live_hazards?.length || 0} Global Alerts
            </span>
          </div>
        </header>

        {/* Interactive Map + Editorial Assistant Split */}
        <main className="workspace-split">
          <section className={`map-canvas-card ${mobilePane !== "map" ? "mobile-hide" : ""}`}>
            <OperationalMap
              incidents={incidents}
              selectedIncidentId={selectedId}
              infrastructure={infrastructure}
              intelligence={detail?.intelligence || null}
              liveHazards={liveFeeds?.live_hazards || []}
              targetCoords={targetCoords}
              focusPoint={focusPoint}
              onSelectIncident={handleSelectIncident}
              onMapPickLocation={(lat, lon) => void handleMapPick(lat, lon)}
            />

            <div className="map-floating-top">
              <span className="float-chip">
                <Sparkles size={13} color="#ffaf00" /> Click map to inspect real hospitals & roads
              </span>
              {liveWeather && (
                <span className="float-chip">
                  <Wind size={13} color="#ff8205" /> {String(liveWeather.temperature_c)}°C ·{" "}
                  {String(liveWeather.precipitation_mm)}mm ·{" "}
                  {String(liveWeather.wind_speed_kmh)}km/h
                  {Number((liveWeather as { river_discharge_m3s?: number }).river_discharge_m3s || 0) >
                  0
                    ? ` · River ${String(
                        (liveWeather as { river_discharge_m3s?: number }).river_discharge_m3s
                      )} m³/s`
                    : ""}
                </span>
              )}
            </div>

            {/* Mistral "Le Chat" Floating Command Pill */}
            <div className="lechat-dock">
              <VoiceDock assistant={assistant} />
              {errorMsg && <div className="alert-banner alert-error">{errorMsg}</div>}

              <div className="lechat-input-row">
                <span
                  className={`voice-orb-btn ${assistant.phase === "hearing" ? "active" : ""}`}
                  title={PHASE_LABELS[assistant.phase]}
                >
                  <Mic size={18} />
                </span>

                <input
                  className="lechat-input"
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
                  className="lechat-send-btn"
                  onClick={() => void handleLaunchSwarm()}
                  disabled={runningSwarm}
                >
                  <Send size={14} /> {runningSwarm ? "Thinking..." : "Run Swarm"}
                </button>
              </div>

              <div className="lechat-controls">
                <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                  {PRESETS.map((p) => (
                    <button
                      key={p.label}
                      type="button"
                      className="pill-btn"
                      onClick={() => {
                        manualLocationRef.current = true;
                        setCommandText(p.text);
                        setLocationName(p.location);
                        setTargetCoords({ lat: p.lat, lon: p.lon });
                        setFocusPoint({ lat: p.lat, lon: p.lon, label: p.location });
                        setLanguage(p.lang);
                        setSeverity(p.severity);
                        void apiClient
                          .listLiveOsmAssets(p.lat, p.lon, 6000)
                          .then((osm) => {
                            if (osm.items.length > 0) setInfrastructure(osm.items);
                          })
                          .catch(() => {});
                      }}
                    >
                      {p.label}
                    </button>
                  ))}
                  <button type="button" className="pill-btn" onClick={detectGps}>
                    <Crosshair size={11} /> GPS
                  </button>
                </div>

                <div style={{ display: "flex", gap: "0.35rem", alignItems: "center" }}>
                  <select
                    aria-label="Language"
                    className="pill-btn"
                    value={language}
                    onChange={(e) => setLanguage(e.target.value as LanguageCode)}
                  >
                    <option value="te-IN">తెలుగు</option>
                    <option value="en-IN">English</option>
                    <option value="te-en-mixed">Tenglish</option>
                  </select>
                  <select
                    aria-label="Scope"
                    className="pill-btn"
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

          {/* Right Assistant & Decision Drawer */}
          <aside className={`assistant-pane ${mobilePane !== "drawer" ? "mobile-hide" : ""}`}>
            <div className="editorial-tabs">
              <button
                type="button"
                className={`editorial-tab ${drawerTab === "swarm" ? "active" : ""}`}
                onClick={() => setDrawerTab("swarm")}
              >
                <Bot size={14} /> Assistant & Swarm
              </button>
              <button
                type="button"
                className={`editorial-tab ${drawerTab === "cascade" ? "active" : ""}`}
                onClick={() => setDrawerTab("cascade")}
              >
                <GitBranch size={14} /> Cascades & Routes
              </button>
              <button
                type="button"
                className={`editorial-tab ${drawerTab === "approvals" ? "active" : ""}`}
                onClick={() => setDrawerTab("approvals")}
              >
                <ShieldAlert size={14} /> Approvals ({pendingApprovalsCount})
              </button>
            </div>

            <div className="pane-scroll">
              {drawerTab === "swarm" && (
                <>
                  {detail?.incident.status === "reported" && (
                    <div className="alert-banner alert-info row-between">
                      <span>
                        <strong>Field Responder Intake:</strong> awaiting HQ 12-agent swarm
                        triage.
                      </span>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={runningSwarm}
                        onClick={() => void handleAnalyzeFieldIncident()}
                      >
                        <Bot size={14} /> {runningSwarm ? "Running..." : "Analyze Field Report"}
                      </button>
                    </div>
                  )}
                  <AgentSwarmVisualizer
                    running={runningSwarm}
                    liveTrace={liveTrace}
                    findings={detail?.findings || []}
                    intelligence={detail?.intelligence}
                    language={detail?.incident.language || language}
                    onJumpToCascades={() => setDrawerTab("cascade")}
                  />
                </>
              )}

              {drawerTab === "cascade" && (
                <IntelligencePanel
                  intelligence={detail?.intelligence}
                  onFocusLocation={(lat, lon, label, assetId) => {
                    setFocusPoint({ lat, lon, label, assetId });
                    setMobilePane("map");
                  }}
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
                            <strong style={{ fontSize: "0.8rem" }}>{ev.source_reference}</strong>
                            <span className="badge badge-amber">{ev.verification_status}</span>
                          </div>
                          <p style={{ margin: "0.35rem 0", fontSize: "0.8rem" }}>
                            {ev.observation}
                          </p>
                          <div className="muted">
                            Tier: {ev.information_tier} · Reliability:{" "}
                            {Math.round(ev.reliability * 100)}%
                          </div>
                          {ev.verification_status === "unverified" && (
                            <div style={{ display: "flex", gap: "0.4rem", marginTop: "0.45rem" }}>
                              <button
                                type="button"
                                className="btn btn-secondary"
                                style={{ padding: "0.25rem 0.55rem", fontSize: "0.74rem" }}
                                onClick={async () => {
                                  try {
                                    await apiClient.verifyEvidence(
                                      ev.evidence_id,
                                      "corroborating",
                                      "Corroborated during officer check"
                                    );
                                    if (selectedId) await loadDetail(selectedId);
                                  } catch (err) {
                                    setErrorMsg(
                                      err instanceof Error
                                        ? err.message
                                        : "Failed to verify evidence"
                                    );
                                  }
                                }}
                              >
                                Mark Corroborating
                              </button>
                              <button
                                type="button"
                                className="btn btn-reject"
                                style={{ padding: "0.25rem 0.55rem", fontSize: "0.74rem" }}
                                onClick={async () => {
                                  try {
                                    await apiClient.verifyEvidence(
                                      ev.evidence_id,
                                      "disputed",
                                      "Disputed by officer"
                                    );
                                    if (selectedId) await loadDetail(selectedId);
                                  } catch (err) {
                                    setErrorMsg(
                                      err instanceof Error
                                        ? err.message
                                        : "Failed to update evidence"
                                    );
                                  }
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
      </div>
      </div>

      {/* Mobile View Switcher */}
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
