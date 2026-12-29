import { useCallback, useEffect, useRef, useState } from "react";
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
import { apiClient } from "../services/api";
import type {
  FieldVoiceReportResponse,
  Incident,
  InfrastructureAsset,
  LanguageCode,
  UserProfile,
} from "../types/contracts";

type MobileTab = "sos" | "radar" | "updates" | "setup";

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

interface QueuedFieldAlert {
  id: string;
  transcript?: string;
  audioBase64?: string;
  location: string;
  lat: number;
  lon: number;
  language: LanguageCode;
  queuedAt: string;
}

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

export function MobileFieldApp() {
  const [tab, setTab] = useState<MobileTab>("sos");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [serverOrigin, setServerOrigin] = useState(apiClient.getEffectiveOrigin());
  const [serverStatus, setServerStatus] = useState<"connecting" | "online" | "offline">(
    "connecting"
  );

  const [language, setLanguage] = useState<LanguageCode>("te-IN");
  const [gps, setGps] = useState<{ lat: number; lon: number; label: string }>({
    lat: 16.5062,
    lon: 80.648,
    label: "Acquiring Live GPS...",
  });
  const [weather, setWeather] = useState<{
    temperature_c: number;
    precipitation_mm: number;
    wind_speed_kmh: number;
  } | null>(null);

  const [voiceState, setVoiceState] = useState<"idle" | "listening" | "sending" | "speaking">(
    "idle"
  );
  const [transcript, setTranscript] = useState("");
  const [lastAck, setLastAck] = useState<FieldVoiceReportResponse | null>(null);
  const [nearbyAssets, setNearbyAssets] = useState<InfrastructureAsset[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [offlineQueue, setOfflineQueue] = useState<QueuedFieldAlert[]>(readOfflineQueue);
  const [notice, setNotice] = useState<string>("Field Sentinel Ready · Tap SOS Orb to Speak");

  const recRef = useRef<SpeechRecLike | null>(null);
  const mediaRecRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const saveQueue = useCallback((next: QueuedFieldAlert[]) => {
    setOfflineQueue(next);
    try {
      localStorage.setItem(OFFLINE_QUEUE_KEY, JSON.stringify(next));
    } catch {
      // ignore storage quota
    }
  }, []);

  const refreshIncidents = useCallback(async () => {
    try {
      const list = await apiClient.listIncidents();
      setIncidents(list.items);
    } catch {
      // offline
    }
  }, []);

  const refreshGpsAndWeather = useCallback(async () => {
    const syncPoint = async (lat?: number, lon?: number) => {
      try {
        const pub = await apiClient.getPublicTelemetry(lat, lon);
        setGps({
          lat: pub.sector.latitude,
          lon: pub.sector.longitude,
          label: pub.sector.label,
        });
        setWeather(pub.point_weather);
        const osm = await apiClient.listLiveOsmAssets(
          pub.sector.latitude,
          pub.sector.longitude,
          4500
        );
        setNearbyAssets(osm.items);
      } catch {
        // Offline resilient
      }
    };

    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) =>
          void syncPoint(
            Number(pos.coords.latitude.toFixed(4)),
            Number(pos.coords.longitude.toFixed(4))
          ),
        () => void syncPoint(),
        { timeout: 3000, enableHighAccuracy: true }
      );
    } else {
      await syncPoint();
    }
  }, []);

  const connectMobileSession = useCallback(
    async (customOrigin?: string) => {
      if (customOrigin !== undefined) {
        apiClient.setServerOrigin(customOrigin);
      }
      setServerStatus("connecting");
      try {
        await apiClient.getHealth();
        // Mobile APK uses dedicated FIELD_OPERATOR role (cannot approve/modify HQ decisions)
        const auth = await apiClient.login("field.operator", "PralayaField!2026");
        apiClient.setToken(auth.access_token);
        setUser(auth.user);
        setServerStatus("online");
        setNotice("Field Sentinel Linked to HQ · Voice & GPS Ready");
        await Promise.all([refreshGpsAndWeather(), refreshIncidents()]);
      } catch {
        setServerStatus("offline");
        setNotice("Offline Mode Active — Reports queue locally & sync automatically");
      }
    },
    [refreshGpsAndWeather, refreshIncidents]
  );

  useEffect(() => {
    void connectMobileSession();
    return () => {
      recRef.current?.stop();
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    };
  }, [connectMobileSession]);

  const wsConnected = useOperationalSocket(
    serverStatus === "online",
    () => {
      void refreshIncidents();
    }
  );

  const speakAck = useCallback(async (text: string, lang: LanguageCode) => {
    setVoiceState("speaking");
    try {
      const tts = await apiClient.synthesizeBriefing(text, lang);
      if (!tts.is_mock && tts.audio_base64) {
        const audio = new Audio(`data:audio/wav;base64,${tts.audio_base64}`);
        await new Promise<void>((res) => {
          audio.onended = () => res();
          audio.onerror = () => res();
          void audio.play().catch(() => res());
        });
        setVoiceState("idle");
        return;
      }
    } catch {
      // Fallback to native Web Speech
    }

    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      await new Promise<void>((res) => {
        const u = new SpeechSynthesisUtterance(text);
        u.lang = lang === "en-IN" ? "en-IN" : "te-IN";
        u.onend = () => res();
        u.onerror = () => res();
        window.speechSynthesis.speak(u);
      });
    }
    setVoiceState("idle");
  }, []);

  const transmitFieldAlert = useCallback(
    async (opts: { transcript?: string; audioBase64?: string }) => {
      setVoiceState("sending");
      setNotice("Transmitting GPS & Voice SOS to Command HQ...");
      try {
        const res = await apiClient.submitFieldVoiceReport({
          sample_transcript: opts.transcript,
          audio_base64: opts.audioBase64,
          reported_location: gps.label,
          latitude: gps.lat,
          longitude: gps.lon,
          language_hint: language,
        });
        setLastAck(res);
        setTranscript(res.incident.description);
        setServerStatus("online");
        setNotice("Field Alert Received by HQ · Live Nearby Aid Loaded");
        await refreshIncidents();
        await speakAck(res.acknowledgement_text, language);
      } catch {
        const queuedItem: QueuedFieldAlert = {
          id: `${Date.now()}`,
          transcript: opts.transcript,
          audioBase64: opts.audioBase64,
          location: gps.label,
          lat: gps.lat,
          lon: gps.lon,
          language,
          queuedAt: new Date().toISOString(),
        };
        saveQueue([queuedItem, ...offlineQueue]);
        setServerStatus("offline");
        setNotice("No connection — SOS saved in Offline Queue for automatic sync");
        setVoiceState("idle");
      }
    },
    [gps, language, offlineQueue, refreshIncidents, saveQueue, speakAck]
  );

  const flushOfflineQueue = useCallback(async () => {
    if (offlineQueue.length === 0) return;
    const remaining: QueuedFieldAlert[] = [];
    let synced = 0;
    for (const item of offlineQueue) {
      try {
        await apiClient.submitFieldVoiceReport({
          sample_transcript: item.transcript,
          audio_base64: item.audioBase64,
          reported_location: item.location,
          latitude: item.lat,
          longitude: item.lon,
          language_hint: item.language,
        });
        synced += 1;
      } catch {
        remaining.push(item);
      }
    }
    saveQueue(remaining);
    if (synced > 0) {
      setNotice(`Synced ${synced} queued field alert(s) to HQ.`);
      await refreshIncidents();
    }
  }, [offlineQueue, refreshIncidents, saveQueue]);

  const toggleMobileMic = useCallback(async () => {
    if (voiceState === "listening") {
      recRef.current?.stop();
      if (mediaRecRef.current && mediaRecRef.current.state === "recording") {
        mediaRecRef.current.stop();
      }
      setVoiceState("idle");
      return;
    }

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecLike;
      webkitSpeechRecognition?: new () => SpeechRecLike;
    };
    const Rec = win.SpeechRecognition || win.webkitSpeechRecognition;

    if (Rec) {
      const rec = new Rec();
      rec.lang = language === "en-IN" ? "en-IN" : "te-IN";
      rec.interimResults = false;
      rec.onresult = (ev) => {
        const text = ev.results?.[0]?.[0]?.transcript;
        if (text) {
          setTranscript(text);
          void transmitFieldAlert({ transcript: text });
        } else {
          setVoiceState("idle");
        }
      };
      rec.onerror = () => setVoiceState("idle");
      rec.onend = () => setVoiceState((prev) => (prev === "listening" ? "idle" : prev));
      recRef.current = rec;
      setVoiceState("listening");
      setNotice(`Listening (${rec.lang})... speak field situation`);
      rec.start();
      return;
    }

    if (navigator.mediaDevices?.getUserMedia) {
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
          let bin = "";
          for (let i = 0; i < bytes.byteLength; i += 1) bin += String.fromCharCode(bytes[i]);
          void transmitFieldAlert({ audioBase64: btoa(bin) });
        };
        mediaRecRef.current = recorder;
        recorder.start();
        setVoiceState("listening");
        setNotice("Recording SOS clip... tap orb again to transmit");
        return;
      } catch {
        setNotice("Mic permission denied — tap a Quick SOS pill or type below.");
      }
    }

    if (transcript.trim()) {
      void transmitFieldAlert({ transcript: transcript.trim() });
    }
  }, [language, transcript, transmitFieldAlert, voiceState]);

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
            {gps.lat.toFixed(2)}, {gps.lon.toFixed(2)}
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
              <button
                type="button"
                className={`acoustic-orb mf-orb ${voiceState}`}
                onClick={() => void toggleMobileMic()}
              >
                {voiceState === "listening" ? (
                  <MicOff size={40} />
                ) : voiceState === "speaking" ? (
                  <Volume2 size={40} />
                ) : (
                  <Mic size={40} />
                )}
              </button>
              <strong className="mf-orb-title">
                {voiceState === "listening"
                  ? "Listening to Field Audio..."
                  : voiceState === "sending"
                  ? "Transmitting to HQ..."
                  : voiceState === "speaking"
                  ? "HQ Acknowledgement..."
                  : "Tap Orb to Report Hazard"}
              </strong>
              <span className="muted" style={{ textAlign: "center" }}>
                {notice}
              </span>
            </div>

            {/* Quick 1-Tap Field Triage Pills */}
            <div className="mf-sos-grid">
              {QUICK_SOS.map((q) => (
                <button
                  key={q.label}
                  type="button"
                  className="mf-sos-btn"
                  onClick={() => void transmitFieldAlert({ transcript: q.text })}
                  disabled={voiceState === "sending"}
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
                disabled={!transcript.trim() || voiceState === "sending"}
                onClick={() => void transmitFieldAlert({ transcript: transcript.trim() })}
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

        {tab === "radar" && (
          <div className="mf-radar-wrap">
            <div className="mf-radar-map">
              <OperationalMap
                incidents={incidents}
                selectedIncidentId={lastAck?.incident.incident_id || null}
                infrastructure={nearbyAssets}
                intelligence={null}
                liveHazards={[]}
                targetCoords={{ lat: gps.lat, lon: gps.lon }}
                focusPoint={{ lat: gps.lat, lon: gps.lon, label: gps.label }}
                onSelectIncident={() => setTab("updates")}
                onMapPickLocation={(lat, lon) =>
                  setGps((prev) => ({ ...prev, lat, lon }))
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
                onChange={(e) => setServerOrigin(e.target.value)}
              />
            </label>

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
