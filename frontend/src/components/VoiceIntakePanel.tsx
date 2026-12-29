import { useRef, useState, type FormEvent } from "react";
import { Crosshair, Mic, MicOff, Send, Sparkles, Volume2 } from "lucide-react";
import type {
  DeploymentScope,
  LanguageCode,
  SeverityLevel,
  VoicePipelineResult,
} from "../types/contracts";

interface VoiceIntakePanelProps {
  online: boolean;
  onProcessVoice: (params: {
    audio_base64?: string;
    sample_transcript?: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }) => Promise<VoicePipelineResult>;
  onAutoVoiceWorkflow: (params: {
    audio_base64?: string;
    sample_transcript?: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }) => Promise<void>;
  onSubmitWorkflow: (params: {
    hazard_type: string;
    description: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language: LanguageCode;
    severity: SeverityLevel;
    affected_people: number;
    deployment_scope: DeploymentScope;
  }) => Promise<void>;
  loading: boolean;
}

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

const SCENARIO_PRESETS = [
  {
    label: "Vijayawada Canal + Hospital",
    transcript:
      "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది.",
    location: "Bandar Canal Road near Benz Circle, Vijayawada",
    lat: 16.5062,
    lon: 80.648,
    lang: "te-IN" as LanguageCode,
    severity: "high" as SeverityLevel,
    affected: 240,
  },
  {
    label: "Vizag Cyclone + Surge",
    transcript:
      "Heavy cyclone wind and coastal surge near Beach Road threatening KGH hospital ambulance access.",
    location: "Beach Road / KGH Corridor, Visakhapatnam",
    lat: 17.7105,
    lon: 83.3168,
    lang: "en-IN" as LanguageCode,
    severity: "critical" as SeverityLevel,
    affected: 650,
  },
  {
    label: "Kakinada Urban Drain",
    transcript:
      "Kakinada Salt Creek drain overflow అయింది, hospital road లో నీరు నిలిచింది.",
    location: "Salt Creek Outfall near GGH, Kakinada",
    lat: 16.9522,
    lon: 82.2485,
    lang: "te-en-mixed" as LanguageCode,
    severity: "high" as SeverityLevel,
    affected: 190,
  },
];

export function VoiceIntakePanel({
  online,
  onProcessVoice,
  onAutoVoiceWorkflow,
  onSubmitWorkflow,
  loading,
}: VoiceIntakePanelProps) {
  const [transcript, setTranscript] = useState(SCENARIO_PRESETS[0].transcript);
  const [location, setLocation] = useState(SCENARIO_PRESETS[0].location);
  const [latitude, setLatitude] = useState(SCENARIO_PRESETS[0].lat);
  const [longitude, setLongitude] = useState(SCENARIO_PRESETS[0].lon);
  const [language, setLanguage] = useState<LanguageCode>(SCENARIO_PRESETS[0].lang);
  const [severity, setSeverity] = useState<SeverityLevel>(SCENARIO_PRESETS[0].severity);
  const [affectedPeople, setAffectedPeople] = useState(SCENARIO_PRESETS[0].affected);
  const [scope, setScope] = useState<DeploymentScope>("mandal_office");
  const [voiceResult, setVoiceResult] = useState<VoicePipelineResult | null>(null);
  const [recording, setRecording] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [recordedBase64, setRecordedBase64] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const speechRecRef = useRef<SpeechRecLike | null>(null);

  function applyPreset(idx: number) {
    const p = SCENARIO_PRESETS[idx];
    setTranscript(p.transcript);
    setLocation(p.location);
    setLatitude(p.lat);
    setLongitude(p.lon);
    setLanguage(p.lang);
    setSeverity(p.severity);
    setAffectedPeople(p.affected);
    setRecordedBase64(null);
    setStatusMsg(`Loaded scenario preset: ${p.label}`);
  }

  function toggleLiveDictation() {
    setError(null);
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
      setError("Live speech dictation unavailable on this WebView; use Record Mic instead.");
      return;
    }
    const rec = new Rec();
    rec.lang = language === "en-IN" ? "en-IN" : "te-IN";
    rec.interimResults = false;
    rec.continuous = false;
    rec.onresult = (ev) => {
      const spoken = ev.results?.[0]?.[0]?.transcript;
      if (spoken) {
        setTranscript(spoken);
        setRecordedBase64(null);
        setStatusMsg("Captured live speech transcript.");
      }
    };
    rec.onerror = (ev) => {
      setError(`Speech recognition error: ${ev.error}`);
      setDictating(false);
    };
    rec.onend = () => setDictating(false);
    speechRecRef.current = rec;
    rec.start();
    setDictating(true);
    setStatusMsg(`Dictating (${rec.lang})... speak now.`);
  }

  async function toggleMicRecording() {
    setError(null);
    setStatusMsg(null);
    if (recording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setRecording(false);
      return;
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Microphone capture unavailable on this device/context.");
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
        const arrayBuf = await blob.arrayBuffer();
        const bytes = new Uint8Array(arrayBuf);
        let binary = "";
        for (let i = 0; i < bytes.byteLength; i += 1) {
          binary += String.fromCharCode(bytes[i]);
        }
        setRecordedBase64(btoa(binary));
        setStatusMsg(
          `Captured ${Math.round(blob.size / 1024)} KB audio buffer (discarded after STT).`
        );
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecording(true);
      setStatusMsg("Recording from device microphone...");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Microphone permission denied");
    }
  }

  function detectDeviceGps() {
    if (!navigator.geolocation) {
      setError("GPS geolocation not supported on this device.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLatitude(Number(pos.coords.latitude.toFixed(4)));
        setLongitude(Number(pos.coords.longitude.toFixed(4)));
        setStatusMsg("Updated coordinates from device GPS.");
      },
      (geoErr) => setError(`GPS error: ${geoErr.message}`),
      { enableHighAccuracy: true, timeout: 6000 }
    );
  }

  async function handleVoiceExtract() {
    setError(null);
    try {
      const res = await onProcessVoice({
        audio_base64: recordedBase64 || undefined,
        sample_transcript: recordedBase64 ? undefined : transcript,
        reported_location: location,
        latitude,
        longitude,
        language_hint: language,
      });
      setVoiceResult(res);
      if (res.transcript) setTranscript(res.transcript);
      if (res.extracted_incident) {
        setLanguage(res.detected_language);
        setSeverity(res.extracted_incident.severity);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice processing failed");
    }
  }

  async function handleOneTapAutoSwarm() {
    setError(null);
    try {
      await onAutoVoiceWorkflow({
        audio_base64: recordedBase64 || undefined,
        sample_transcript: recordedBase64 ? undefined : transcript,
        reported_location: location,
        latitude,
        longitude,
        language_hint: language,
      });
      setRecordedBase64(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Auto voice-to-swarm failed");
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await onSubmitWorkflow({
        hazard_type: voiceResult?.extracted_incident?.hazard_type || "multi_hazard",
        description: transcript,
        reported_location: location,
        latitude,
        longitude,
        language,
        severity,
        affected_people: affectedPeople,
        deployment_scope: scope,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow submission failed");
    }
  }

  return (
    <section className="panel">
      <header className="panel-header">
        <h2 className="panel-title">
          <Mic size={16} /> Voice-First Intake
        </h2>
        <span className="badge badge-green">Zero Audio Retention</span>
      </header>

      <form className="panel-body" onSubmit={handleSubmit}>
        <div className="alert-banner alert-info">
          Decision-support copilot only — zero auto-filings.{" "}
          {online ? "API connected." : "Offline: submits queue locally & sync later."}
        </div>

        {error && <div className="alert-banner alert-error">{error}</div>}
        {statusMsg && <div className="alert-banner alert-info">{statusMsg}</div>}

        <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
          {SCENARIO_PRESETS.map((p, idx) => (
            <button
              key={p.label}
              type="button"
              className="btn btn-secondary"
              style={{ fontSize: "0.72rem", padding: "0.3rem 0.5rem" }}
              onClick={() => applyPreset(idx)}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="row-between">
          <button
            type="button"
            className={`btn ${dictating ? "btn-reject" : "btn-secondary"}`}
            onClick={toggleLiveDictation}
            disabled={loading}
          >
            {dictating ? <MicOff size={15} /> : <Mic size={15} />}
            {dictating ? "Stop Dictate" : "Live Speak"}
          </button>

          <button
            type="button"
            className={`btn ${recording ? "btn-reject" : "btn-secondary"}`}
            onClick={toggleMicRecording}
            disabled={loading}
          >
            {recording ? <MicOff size={15} /> : <Mic size={15} />}
            {recording ? "Stop Rec" : "Record Audio"}
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={detectDeviceGps}
            disabled={loading}
          >
            <Crosshair size={15} /> GPS
          </button>
        </div>

        <label className="form-label">
          Institution / Onboarding Context
          <select
            className="select"
            value={scope}
            onChange={(e) => setScope(e.target.value as DeploymentScope)}
          >
            <option value="mandal_office">Mandal / Tahsildar Office</option>
            <option value="municipal_ward">Municipal Ward Control</option>
            <option value="college_campus">College / University Campus</option>
            <option value="coop_enterprise">Co-op / Industrial Estate / RWA</option>
            <option value="district_command">District Collector / APSDMA Command</option>
          </select>
        </label>

        <label className="form-label">
          Spoken / Simulated Report (Telugu, English, or Tenglish)
          <textarea
            className="textarea"
            rows={3}
            value={transcript}
            onChange={(e) => {
              setTranscript(e.target.value);
              setRecordedBase64(null);
            }}
            required
          />
        </label>

        <div className="row-between">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleVoiceExtract}
            disabled={loading}
          >
            <Volume2 size={15} /> Test Voice Extract
          </button>
          <select
            aria-label="Language Hint"
            className="select"
            style={{ width: "auto" }}
            value={language}
            onChange={(e) => setLanguage(e.target.value as LanguageCode)}
          >
            <option value="te-IN">Telugu (te-IN)</option>
            <option value="en-IN">English (en-IN)</option>
            <option value="te-en-mixed">Tenglish (Mixed)</option>
          </select>
        </div>

        {voiceResult && (
          <div className="data-card">
            <div className="row-between">
              <span className="badge badge-navy">{voiceResult.status}</span>
              <span className="muted">
                VAD {Math.round(voiceResult.vad_confidence * 100)}% | STT{" "}
                {Math.round(voiceResult.stt_confidence * 100)}%
              </span>
            </div>
            <div className="muted" style={{ marginTop: "0.35rem" }}>
              Lang: {voiceResult.detected_language} | Audio Retained:{" "}
              {voiceResult.audio_retained ? "Yes" : "No"}
            </div>
          </div>
        )}

        <label className="form-label">
          Reported Location
          <input
            className="input"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            required
          />
        </label>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
          <label className="form-label">
            Latitude
            <input
              className="input"
              type="number"
              step="0.0001"
              value={latitude}
              onChange={(e) => setLatitude(Number(e.target.value))}
              required
            />
          </label>
          <label className="form-label">
            Longitude
            <input
              className="input"
              type="number"
              step="0.0001"
              value={longitude}
              onChange={(e) => setLongitude(Number(e.target.value))}
              required
            />
          </label>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
          <label className="form-label">
            Severity
            <select
              className="select"
              value={severity}
              onChange={(e) => setSeverity(e.target.value as SeverityLevel)}
            >
              <option value="low">Low</option>
              <option value="moderate">Moderate</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
          </label>
          <label className="form-label">
            Estimated Affected
            <input
              className="input"
              type="number"
              min={0}
              value={affectedPeople}
              onChange={(e) => setAffectedPeople(Number(e.target.value))}
            />
          </label>
        </div>

        <div style={{ display: "grid", gap: "0.45rem" }}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleOneTapAutoSwarm}
            disabled={loading || !online}
          >
            <Sparkles size={15} /> {loading ? "Running..." : "One-Tap Auto Voice → Swarm Plan"}
          </button>

          <button type="submit" className="btn btn-secondary" disabled={loading}>
            <Send size={15} /> {online ? "Submit Form & Run Swarm" : "Queue Offline Report"}
          </button>
        </div>
      </form>
    </section>
  );
}
