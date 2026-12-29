import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  CloudRain,
  Compass,
  Crosshair,
  MapPin,
  Mic,
  MicOff,
  Radio,
  RefreshCw,
  Send,
  Settings,
  Shield,
  Siren,
  Volume2,
  WifiOff,
} from "lucide-react";
import { OperationalMap } from "../components/OperationalMap";
import { useOperationalSocket } from "../hooks/useOperationalSocket";
import { PHASE_LABELS, isVoiceBlocked } from "../components/VoiceDock";
import { ApiError, apiClient } from "../services/api";
import type {
  FieldVoiceReportResponse,
  Incident,
  InfrastructureAsset,
  LanguageCode,
  UserProfile,
} from "../types/contracts";
import { prefetchPhrase } from "../voice/speech";
import { INTERNET_ACCURACY_M, UNKNOWN_PLACE, useVoiceAssistant, type VoicePhase } from "../voice/useVoiceAssistant";

type MobileTab = "sos" | "radar" | "updates" | "setup";

interface QueuedFieldAlert {
  id: string;
  transcript?: string;
  audioBase64?: string;
  location: string;
  /** Null when the phone did not know its position yet. */
  lat: number | null;
  lon: number | null;
  accuracy?: number | null;
  language: LanguageCode;
  queuedAt: string;
}

const RECONNECT_MS = 15000;
const SAVED_OFFLINE = "No connection. Your report is saved and will be sent automatically.";
const STORAGE_FULL = "Warning. This phone's storage is full and the report was not saved.";

// The orb already has animations for these four states.
const ORB_CLASS: Partial<Record<VoicePhase, string>> = {
  listening: "listening",
  hearing: "listening",
  thinking: "sending",
  speaking: "speaking",
};

const OFFLINE_QUEUE_KEY = "pralaya_mobile_offline_queue_v1";

const QUICK_SOS = [
  {
    label: "Flash Flood",
    text: "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. రోడ్డు పూర్తిగా నిండిపోయింది.",
  },
  {
    label: "Bridge Blocked",
    text: "Road bridge submerged and impassable; ambulance diversion needed immediately.",
  },
  {
    label: "Medical SOS",
    text: "Patient trapped by flood water, requesting urgent emergency evacuation to nearest hospital.",
  },
  {
    label: "132kV Feeder",
    text: "Transformer sparked and power pole leaning near residential street.",
  },
];

function readOfflineQueue(): QueuedFieldAlert[] {
  try {
    const raw = localStorage.getItem(OFFLINE_QUEUE_KEY);
    return raw ? (JSON.parse(raw) as QueuedFieldAlert[]) : [];
  } catch {
    return [];
  }
}

function validateServerOrigin(raw: string): { valid: true; normalized: string } | { valid: false; error: string } {
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!trimmed) {
    return { valid: true, normalized: "" };
  }
  try {
    const parsed = new URL(trimmed);
    if ((parsed.protocol !== "http:" && parsed.protocol !== "https:") || !parsed.hostname) {
      return {
        valid: false,
        error: "Invalid server URL. Use http://host:port or leave blank for default.",
      };
    }
    return { valid: true, normalized: trimmed };
  } catch {
    return {
      valid: false,
      error: "Invalid server URL. Use http://host:port or leave blank for default.",
    };
  }
}

export function MobileFieldApp() {
  const [tab, setTab] = useState<MobileTab>("sos");
  const [radarVisited, setRadarVisited] = useState(false);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [serverOrigin, setServerOrigin] = useState(apiClient.getEffectiveOrigin());
  const [serverStatus, setServerStatus] = useState<"connecting" | "online" | "offline">(
    "connecting"
  );

  const [language, setLanguage] = useState<LanguageCode>("te-IN");
  // Until `known`, lat/lon only centre the map. They are never sent with a report.
  const [gps, setGps] = useState<{
    lat: number;
    lon: number;
    label: string;
    known: boolean;
    accuracy: number | null;
  }>({
    lat: 16.5062,
    lon: 80.648,
    label: "Finding your location...",
    known: false,
    accuracy: null,
  });
  const [weather, setWeather] = useState<{
    temperature_c: number;
    precipitation_mm: number;
    wind_speed_kmh: number;
  } | null>(null);

  const [sending, setSending] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [lastAck, setLastAck] = useState<FieldVoiceReportResponse | null>(null);
  const [nearbyAssets, setNearbyAssets] = useState<InfrastructureAsset[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [offlineQueue, setOfflineQueue] = useState<QueuedFieldAlert[]>(readOfflineQueue);
  const [notice, setNotice] = useState<string>("Just speak. No tapping needed.");
  const [serverUrlError, setServerUrlError] = useState<string | null>(null);

  const targetCoords = useMemo(() => ({ lat: gps.lat, lon: gps.lon }), [gps.lat, gps.lon]);
  const focusPoint = useMemo(
    () => ({ lat: gps.lat, lon: gps.lon, label: gps.label }),
    [gps.lat, gps.lon, gps.label]
  );

  useEffect(() => {
    if (tab === "radar") {
      setRadarVisited(true);
    }
  }, [tab]);
  const mountedRef = useRef(true);
  const connectReqIdRef = useRef(0);
  const offlineQueueRef = useRef<QueuedFieldAlert[]>(offlineQueue);
  offlineQueueRef.current = offlineQueue;
  const flushingQueueRef = useRef(false);
  const gpsRef = useRef(gps);
  gpsRef.current = gps;
  const reportPosition = useCallback(() => {
    const { known, lat, lon, label, accuracy } = gpsRef.current;
    return known
      ? { reported_location: label, latitude: lat, longitude: lon, accuracy }
      : { reported_location: UNKNOWN_PLACE, latitude: null, longitude: null };
  }, []);
  const myReportsRef = useRef(new Set<string>());
  const [lastReportId, setLastReportId] = useState<string | null>(null);

  const persistQueue = useCallback((next: QueuedFieldAlert[]): boolean => {
    try {
      localStorage.setItem(OFFLINE_QUEUE_KEY, JSON.stringify(next));
      return true;
    } catch {
      return false;
    }
  }, []);

  /** Returns false when the phone could not store it, so the officer can be told. */
  const saveOffline = useCallback(
    (report: Pick<QueuedFieldAlert, "transcript" | "audioBase64" | "language">): boolean => {
      const next = [
        {
          ...report,
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          location: gpsRef.current.known ? gpsRef.current.label : UNKNOWN_PLACE,
          lat: gpsRef.current.known ? gpsRef.current.lat : null,
          lon: gpsRef.current.known ? gpsRef.current.lon : null,
          accuracy: gpsRef.current.accuracy,
          queuedAt: new Date().toISOString(),
        },
        ...offlineQueueRef.current,
      ];
      const saved = persistQueue(next);
      if (saved) {
        offlineQueueRef.current = next;
        if (mountedRef.current) setOfflineQueue(next);
      }
      return saved;
    },
    [persistQueue]
  );

  const refreshIncidents = useCallback(async () => {
    try {
      const list = await apiClient.listIncidents();
      if (!mountedRef.current) return;
      setIncidents(list.items);
    } catch {
      // offline
    }
  }, []);

  const refreshGpsAndWeather = useCallback(async () => {
    let gpsFound = false;
    const syncPoint = async (lat?: number, lon?: number, accuracy?: number) => {
      const fromGps = lat !== undefined && lon !== undefined;
      if (fromGps) {
        // Keep the real position even when the server cannot be reached to name it.
        gpsFound = true;
        const here = {
          lat,
          lon,
          label: `${lat}, ${lon}`,
          known: true,
          accuracy: accuracy ?? null,
        };
        gpsRef.current = here;
        setGps(here);
      }
      try {
        const pub = await apiClient.getPublicTelemetry(lat, lon);
        if (!mountedRef.current || (!fromGps && gpsFound)) return;
        if (fromGps) {
          setGps((prev) => ({ ...prev, label: pub.sector.label }));
        } else if (pub.sector.source === "live-geoip" && !gpsRef.current.known) {
          setGps({
            lat: pub.sector.latitude,
            lon: pub.sector.longitude,
            label: `Near ${pub.sector.label}?`,
            known: true,
            accuracy: INTERNET_ACCURACY_M,
          });
        }
        setWeather(pub.point_weather);
        const osm = await apiClient.listLiveOsmAssets(
          pub.sector.latitude,
          pub.sector.longitude,
          4500
        );
        if (!mountedRef.current) return;
        setNearbyAssets(osm.items);
      } catch {
        // Offline resilient
      }
    };

    if (navigator.geolocation) {
      let settled = false;
      const fallbackTimer = setTimeout(() => {
        if (!settled && mountedRef.current) {
          settled = true;
          void syncPoint();
        }
      }, 1000);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          clearTimeout(fallbackTimer);
          if (!mountedRef.current) return;
          // A phone often needs several seconds; its real position replaces the rough guess.
          settled = true;
          void syncPoint(
            Number(pos.coords.latitude.toFixed(4)),
            Number(pos.coords.longitude.toFixed(4)),
            pos.coords.accuracy
          );
        },
        () => {
          clearTimeout(fallbackTimer);
          if (!mountedRef.current) return;
          if (!settled) {
            settled = true;
            void syncPoint();
          }
        },
        { timeout: 20000, enableHighAccuracy: true }
      );
    } else {
      await syncPoint();
    }
  }, []);

  const flushOfflineQueue = useCallback(async () => {
    if (flushingQueueRef.current || offlineQueueRef.current.length === 0) return;
    flushingQueueRef.current = true;
    const snapshot = [...offlineQueueRef.current];
    const failedIds = new Set<string>();
    let synced = 0;
    try {
      for (const item of snapshot) {
        try {
          // Saved before the phone knew where it was: use where the officer is now.
          const place =
            item.lat === null || item.lon === null
              ? reportPosition()
              : {
                  reported_location: item.location,
                  latitude: item.lat,
                  longitude: item.lon,
                  accuracy: item.accuracy,
                };
          if (item.audioBase64) {
            // The server drops commands and background noise that were recorded offline.
            const reply = await apiClient.voiceAssistant({
              ...place,
              audio_base64: item.audioBase64,
              language_hint: item.language,
              context: {},
              from_offline_queue: true,
            });
            if (reply.report_recorded) synced += 1;
          } else {
            await apiClient.submitFieldVoiceReport({
              ...place,
              sample_transcript: item.transcript,
              language_hint: item.language,
            });
            synced += 1;
          }
        } catch {
          failedIds.add(item.id);
        }
      }
      if (!mountedRef.current) {
        const processedIds = new Set(snapshot.map((i) => i.id));
        const remaining = offlineQueueRef.current.filter(
          (i) => !processedIds.has(i.id) || failedIds.has(i.id)
        );
        persistQueue(remaining);
        return;
      }
      const processedIds = new Set(snapshot.map((i) => i.id));
      setOfflineQueue((prev) => {
        const next = prev.filter((i) => !processedIds.has(i.id) || failedIds.has(i.id));
        offlineQueueRef.current = next;
        persistQueue(next);
        return next;
      });
      if (failedIds.size > 0) {
        setServerStatus("offline");
        setNotice(
          synced > 0
            ? `Synced ${synced} alert(s); ${failedIds.size} failed and will retry automatically.`
            : `Offline sync failed for ${failedIds.size} report(s). Retrying automatically.`
        );
      } else if (synced > 0) {
        setNotice(`Synced ${synced} queued field alert(s) to HQ.`);
      }
      if (synced > 0) {
        await refreshIncidents();
      }
    } finally {
      flushingQueueRef.current = false;
    }
  }, [persistQueue, refreshIncidents, reportPosition]);

  const ensureSession = useCallback(async (renew: boolean) => {
    if (!renew && apiClient.getToken("mobile")) return;
    const auth = await apiClient.login("field.operator", "PralayaField!2026");
    apiClient.setToken(auth.access_token, "mobile");
    if (mountedRef.current) setUser(auth.user);
  }, []);

  const connectMobileSession = useCallback(
    async (customOrigin?: string) => {
      if (customOrigin !== undefined) {
        const validation = validateServerOrigin(customOrigin);
        if (!validation.valid) {
          if (mountedRef.current) {
            setServerUrlError(validation.error);
            setNotice(validation.error);
          }
          return;
        }
        if (mountedRef.current) {
          setServerUrlError(null);
        }
        apiClient.setServerOrigin(validation.normalized);
        if (mountedRef.current) {
          setServerOrigin(apiClient.getEffectiveOrigin());
        }
      }

      const reqId = ++connectReqIdRef.current;
      const isStale = () => !mountedRef.current || connectReqIdRef.current !== reqId;

      if (!isStale()) {
        setServerStatus("connecting");
      }
      try {
        await apiClient.findServer();
        if (isStale()) return;
        setServerOrigin(apiClient.getEffectiveOrigin());
        await apiClient.getHealth();
        if (isStale()) return;
        // Mobile APK uses dedicated FIELD_OPERATOR role (cannot approve/modify HQ decisions)
        await ensureSession(true);
        if (isStale()) return;
        setServerStatus("online");
        setNotice("Field Sentinel Linked to HQ · Voice & GPS Ready");
        void prefetchPhrase(SAVED_OFFLINE, "en-IN");
        void prefetchPhrase(STORAGE_FULL, "en-IN");
        const flushPromise =
          offlineQueueRef.current.length > 0 ? flushOfflineQueue() : Promise.resolve();
        await Promise.all([refreshGpsAndWeather(), refreshIncidents(), flushPromise]);
      } catch {
        if (isStale()) return;
        setServerStatus("offline");
        setNotice("Offline Mode Active — Reports queue locally & sync automatically");
      }
    },
    [ensureSession, flushOfflineQueue, refreshGpsAndWeather, refreshIncidents]
  );

  useEffect(() => {
    mountedRef.current = true;
    void connectMobileSession();
    return () => {
      mountedRef.current = false;
      connectReqIdRef.current += 1;
    };
  }, [connectMobileSession]);

  // Reconnect and send saved reports without anyone asking.
  useEffect(() => {
    if (serverStatus !== "offline") return;
    const reconnect = () => void connectMobileSession();
    const timer = setInterval(reconnect, RECONNECT_MS);
    window.addEventListener("online", reconnect);
    return () => {
      clearInterval(timer);
      window.removeEventListener("online", reconnect);
    };
  }, [connectMobileSession, serverStatus]);

  const assistant = useVoiceAssistant({
    enabled: true,
    greeting: "PRALAYA X field is listening. Describe the hazard, or say help.",
    getPosition: () => ({
      latitude: gpsRef.current.known ? gpsRef.current.lat : null,
      longitude: gpsRef.current.known ? gpsRef.current.lon : null,
      label: gpsRef.current.known ? gpsRef.current.label : UNKNOWN_PLACE,
      accuracy: gpsRef.current.accuracy,
    }),
    ensureSession,
    onReply: (reply) => {
      setServerStatus("online");
      if (reply.report_recorded && reply.incident_id) {
        myReportsRef.current.add(reply.incident_id);
        setLastReportId(reply.incident_id);
        setTab("sos");
        void refreshIncidents();
      } else if (reply.intent === "nearby_help") {
        setTab("radar");
      } else if (reply.intent === "list_incidents" || reply.intent === "latest_incident") {
        setTab("updates");
        void refreshIncidents();
      }
    },
    onOffline: (audioBase64) => {
      setServerStatus("offline");
      return saveOffline({ audioBase64, language }) ? SAVED_OFFLINE : STORAGE_FULL;
    },
  });

  const wsConnected = useOperationalSocket(
    serverStatus === "online",
    (event, payload) => {
      void refreshIncidents();
      if (event === "approval_decided" && myReportsRef.current.has(String(payload.incident_id))) {
        const approved = payload.decision === "approved";
        assistant.announce(
          `Headquarters ${approved ? "approved" : "declined"} an action for your report.`,
          "en-IN"
        );
      }
    }
  );

  /** Touch fallback for when speaking is not possible. */
  const transmitFieldAlert = useCallback(
    async (text: string) => {
      setSending(true);
      setNotice("Sending to headquarters...");
      const sendReport = () =>
        apiClient.submitFieldVoiceReport({
          sample_transcript: text,
          ...reportPosition(),
          language_hint: language,
        });
      try {
        await ensureSession(false);
        let res: FieldVoiceReportResponse;
        try {
          res = await sendReport();
        } catch (err) {
          if (!(err instanceof ApiError) || err.status !== 401) throw err;
          await ensureSession(true);
          res = await sendReport();
        }
        if (!mountedRef.current) return;
        myReportsRef.current.add(res.incident.incident_id);
        setLastReportId(res.incident.incident_id);
        setLastAck(res);
        setTranscript("");
        if (res.nearby_assets.length > 0) {
          setNearbyAssets((prev) => (prev.length > 0 ? prev : res.nearby_assets));
        }
        setServerStatus("online");
        setNotice("Report received by headquarters.");
        assistant.announce(res.acknowledgement_text, "en-IN");
        await refreshIncidents();
      } catch (err) {
        if (!mountedRef.current) return;
        if (err instanceof ApiError && err.status < 500 && err.status !== 401) {
          setNotice(`Not sent: ${err.message}`);
          return;
        }
        const message = saveOffline({ transcript: text, language }) ? SAVED_OFFLINE : STORAGE_FULL;
        if (!mountedRef.current) return;
        setServerStatus("offline");
        setNotice(message);
        assistant.announce(message, "en-IN");
      } finally {
        if (mountedRef.current) setSending(false);
      }
    },
    [assistant, ensureSession, language, refreshIncidents, reportPosition, saveOffline]
  );

  const orb = ORB_CLASS[assistant.phase] ?? "idle";

  return (
    <div className="mobile-field-shell">
      {/* Compact Field Sentinel Status Header */}
      <header className="mf-header">
        <div className="mf-brand">
          <span className="topbar-brand-mark">P</span>
          <div>
            <strong>PRALAYA-X FIELD</strong>
            <small>
              {user ? `${user.full_name} · Field Responder` : "Field Responder App"}
            </small>
          </div>
        </div>

        <div className="mf-status-row">
          <span className={`mf-chip ${serverStatus}`}>
            <span className={`dot ${serverStatus === "online" ? "ok" : "warn"}`} />
            {serverStatus === "online" ? (wsConnected ? "HQ Live" : "Connected") : "Offline"}
          </span>
          <button
            type="button"
            className="mf-chip"
            onClick={() => void refreshGpsAndWeather()}
            title="Refresh live GPS"
          >
            <Crosshair size={12} />
            {gps.known ? `${gps.lat.toFixed(2)}, ${gps.lon.toFixed(2)}` : "Location?"}
          </button>
        </div>
      </header>

      {/* Main Mobile Tab Viewport */}
      <main className="mf-body">
        {tab === "sos" && (
          <div className="mf-pane">
            {/* Live Local Telemetry Card */}
            <div className="mf-gps-card">
              <div className="row-between">
                <span className="mf-label">
                  <MapPin size={13} /> LIVE FIELD GPS
                </span>
                {weather && (
                  <span className="badge badge-navy">
                    <CloudRain size={11} /> {weather.temperature_c}°C · {weather.wind_speed_kmh}km/h
                  </span>
                )}
              </div>
              <div className="mf-gps-title">{gps.label}</div>
            </div>

            {offlineQueue.length > 0 && (
              <div className="mf-offline-banner">
                <span>
                  <WifiOff size={14} /> {offlineQueue.length} queued report(s) pending sync
                </span>
                <button
                  type="button"
                  className="pill-btn"
                  onClick={() => void flushOfflineQueue()}
                >
                  <RefreshCw size={12} /> Sync Now
                </button>
              </div>
            )}

            {/* Language Switcher */}
            <div className="voice-mode-pills">
              {(["te-IN", "en-IN", "te-en-mixed"] as LanguageCode[]).map((lang) => (
                <button
                  key={lang}
                  type="button"
                  className={`voice-lang-pill ${language === lang ? "active" : ""}`}
                  onClick={() => setLanguage(lang)}
                >
                  {lang === "te-IN" ? "తెలుగు" : lang === "en-IN" ? "English" : "Tenglish"}
                </button>
              ))}
            </div>

            {/* Giant Mobile SOS Voice Orb */}
            <div className="mf-orb-wrap">
              <div className={`acoustic-orb mf-orb ${orb}`} aria-hidden="true">
                {isVoiceBlocked(assistant.phase) || assistant.phase === "paused" ? (
                  <MicOff size={40} />
                ) : assistant.phase === "speaking" ? (
                  <Volume2 size={40} />
                ) : (
                  <Mic size={40} />
                )}
              </div>
              <strong className="mf-orb-title" role="status">
                {PHASE_LABELS[assistant.phase]}
              </strong>
              <span className="muted" style={{ textAlign: "center" }}>
                {assistant.problem || notice}
              </span>
            </div>

            {(assistant.heard || assistant.said) && (
              <div className="data-card" aria-live="polite">
                {assistant.heard && <div className="muted">You said: {assistant.heard}</div>}
                {assistant.said && <p style={{ margin: "0.35rem 0 0" }}>{assistant.said}</p>}
              </div>
            )}

            {/* Quick 1-Tap Field Triage Pills */}
            <div className="mf-sos-grid">
              {QUICK_SOS.map((q) => (
                <button
                  key={q.label}
                  type="button"
                  className="mf-sos-btn"
                  onClick={() => void transmitFieldAlert(q.text)}
                  disabled={sending}
                >
                  <Siren size={14} /> {q.label}
                </button>
              ))}
            </div>

            {/* Optional Brief Note Input (Fallback if Mic Quiet) */}
            <div className="mf-text-row">
              <input
                className="input"
                placeholder="Optional street/landmark note or hazard text..."
                value={transcript}
                onChange={(e) => setTranscript(e.target.value)}
              />
              <button
                type="button"
                className="btn btn-primary"
                disabled={!transcript.trim() || sending}
                onClick={() => void transmitFieldAlert(transcript.trim())}
              >
                <Send size={15} />
              </button>
            </div>

            {/* Immediate Field Acknowledgement & Nearest Aid */}
            {lastAck && (
              <div className="data-card" style={{ borderColor: "var(--accent-emerald)" }}>
                <div className="row-between">
                  <strong style={{ color: "var(--accent-emerald)", fontSize: "0.82rem" }}>
                    <CheckCircle2 size={14} /> Transmitted to HQ
                  </strong>
                  <span className="badge badge-amber">{lastAck.incident.status}</span>
                </div>
                <p style={{ margin: "0.4rem 0", fontSize: "0.82rem" }}>
                  {lastAck.acknowledgement_text}
                </p>
                {lastAck.nearby_assets.slice(0, 3).map((a) => (
                  <div key={a.asset_id} className="muted">
                    • {a.name} ({a.distance_km} km)
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {radarVisited && (
          <div
            className="mf-radar-wrap"
            style={{ display: tab === "radar" ? "flex" : "none" }}
          >
            <div className="mf-radar-map">
              <OperationalMap
                incidents={incidents}
                selectedIncidentId={lastReportId}
                infrastructure={nearbyAssets}
                intelligence={null}
                liveHazards={[]}
                targetCoords={targetCoords}
                focusPoint={focusPoint}
                onSelectIncident={() => setTab("updates")}
                onMapPickLocation={(lat, lon) =>
                  setGps({ lat, lon, label: `${lat}, ${lon}`, known: true, accuracy: null })
                }
              />
            </div>

            <div className="mf-radar-list">
              <div className="sidebar-section-title">
                Nearby Hospitals & Aid ({nearbyAssets.length})
              </div>
              {nearbyAssets.slice(0, 6).map((asset) => (
                <div key={asset.asset_id} className="data-card">
                  <div className="row-between">
                    <strong style={{ fontSize: "0.82rem" }}>{asset.name}</strong>
                    <span className="badge badge-navy">{asset.asset_type.replace("_", " ")}</span>
                  </div>
                  <div className="muted">{asset.district}</div>
                </div>
              ))}
              {nearbyAssets.length === 0 && (
                <div className="data-card muted">
                  Tap refresh GPS or connect to load nearby live OpenStreetMap facilities.
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "updates" && (
          <div className="mf-pane">
            <div className="row-between">
              <h2 className="mf-section-h2">HQ Command Decisions ({incidents.length})</h2>
              <button type="button" className="pill-btn" onClick={() => void refreshIncidents()}>
                <RefreshCw size={12} /> Refresh
              </button>
            </div>
            <p className="muted" style={{ margin: 0 }}>
              Live operational updates from District Command HQ. Official dispatch approvals are
              authorized exclusively on the Web HQ Dashboard.
            </p>
            <div className="card-list">
              {incidents.map((inc) => (
                <div key={inc.incident_id} className="data-card">
                  <div className="row-between">
                    <strong style={{ fontSize: "0.82rem" }}>{inc.reported_location}</strong>
                    <span
                      className={`badge ${
                        inc.status === "coordinated"
                          ? "badge-green"
                          : inc.status === "awaiting_approval"
                          ? "badge-amber"
                          : "badge-navy"
                      }`}
                    >
                      {inc.status === "coordinated" ? "HQ Approved" : inc.status.replace("_", " ")}
                    </span>
                  </div>
                  <p style={{ margin: "0.35rem 0", fontSize: "0.8rem" }}>{inc.description}</p>
                  <div className="muted">
                    {inc.hazard_type.replace("_", " ")} · Severity: {inc.severity}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "setup" && (
          <div className="mf-pane">
            <h2 className="mf-section-h2">Mobile Field Sentinel Settings</h2>

            <div className="data-card">
              <div className="row-between">
                <strong>
                  <Shield size={14} style={{ verticalAlign: "text-bottom" }} /> Active Role Separation
                </strong>
                <span className="badge badge-navy">Mobile Field APK</span>
              </div>
              <p className="muted" style={{ marginTop: "0.4rem", marginBottom: 0 }}>
                Account: <strong>{user?.username || "field.operator"}</strong> (
                <code>{user?.role || "field_operator"}</code>).
                <br />
                Mobile permissions: <strong>Voice SOS intake, Live GPS &amp; Read HQ Status</strong>.
                Full Swarm orchestration &amp; legal Human Approval Gate run on the{" "}
                <strong>Web Command Dashboard</strong>.
              </p>
            </div>

            <label className="form-label">
              HQ Backend Server URL (PC / Lab / Cloud IP)
              <input
                className="input"
                placeholder="http://172.20.10.5:8010"
                value={serverOrigin}
                onChange={(e) => {
                  setServerOrigin(e.target.value);
                  if (serverUrlError) setServerUrlError(null);
                }}
              />
            </label>

            {serverUrlError && (
              <div className="alert-banner alert-error" role="alert">
                {serverUrlError}
              </div>
            )}

            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void connectMobileSession(serverOrigin)}
            >
              <Radio size={15} /> Save Server URL &amp; Reconnect HQ
            </button>
          </div>
        )}
      </main>

      {/* Native Android Bottom App Navigation */}
      <nav className="mf-bottom-nav" aria-label="Mobile Field Navigation">
        <button
          type="button"
          className={`mf-nav-btn ${tab === "sos" ? "active" : ""}`}
          onClick={() => setTab("sos")}
        >
          <Mic size={18} />
          <span>SOS Voice</span>
        </button>
        <button
          type="button"
          className={`mf-nav-btn ${tab === "radar" ? "active" : ""}`}
          onClick={() => setTab("radar")}
        >
          <Compass size={18} />
          <span>Nearby Aid</span>
        </button>
        <button
          type="button"
          className={`mf-nav-btn ${tab === "updates" ? "active" : ""}`}
          onClick={() => setTab("updates")}
        >
          <Activity size={18} />
          <span>HQ Updates</span>
        </button>
        <button
          type="button"
          className={`mf-nav-btn ${tab === "setup" ? "active" : ""}`}
          onClick={() => setTab("setup")}
        >
          <Settings size={18} />
          <span>Server &amp; Role</span>
        </button>
      </nav>
    </div>
  );
}
