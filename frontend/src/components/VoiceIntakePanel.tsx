import { useState, type FormEvent } from "react";
import { Mic, Send, Volume2 } from "lucide-react";
import type { LanguageCode, SeverityLevel, VoicePipelineResult } from "../types/contracts";

interface VoiceIntakePanelProps {
  onProcessVoice: (params: {
    sample_transcript: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language_hint: LanguageCode;
  }) => Promise<VoicePipelineResult>;
  onSubmitWorkflow: (params: {
    hazard_type: string;
    description: string;
    reported_location: string;
    latitude: number;
    longitude: number;
    language: LanguageCode;
    severity: SeverityLevel;
    affected_people: number;
  }) => Promise<void>;
  loading: boolean;
}

const DEFAULT_TELUGU_SAMPLE =
  "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది.";

export function VoiceIntakePanel({
  onProcessVoice,
  onSubmitWorkflow,
  loading,
}: VoiceIntakePanelProps) {
  const [transcript, setTranscript] = useState(DEFAULT_TELUGU_SAMPLE);
  const [location, setLocation] = useState("Bandar Canal Road near Benz Circle, Vijayawada");
  const [latitude, setLatitude] = useState(16.5062);
  const [longitude, setLongitude] = useState(80.648);
  const [language, setLanguage] = useState<LanguageCode>("te-IN");
  const [severity, setSeverity] = useState<SeverityLevel>("high");
  const [affectedPeople, setAffectedPeople] = useState(180);
  const [voiceResult, setVoiceResult] = useState<VoicePipelineResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleVoiceExtract() {
    setError(null);
    try {
      const res = await onProcessVoice({
        sample_transcript: transcript,
        reported_location: location,
        latitude,
        longitude,
        language_hint: language,
      });
      setVoiceResult(res);
      if (res.extracted_incident) {
        setLanguage(res.detected_language);
        setSeverity(res.extracted_incident.severity);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice processing failed");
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
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow submission failed");
    }
  }

  return (
    <section className="panel">
      <header className="panel-header">
        <h2 className="panel-title">
          <Mic size={16} /> Voice-First Incident Intake (Mock Pipeline)
        </h2>
        <span className="badge badge-navy">te-IN / en-IN</span>
      </header>

      <form className="panel-body" onSubmit={handleSubmit}>
        <div className="alert-banner alert-info">
          Audio retention is disabled by default. Mock STT/VAD/Noise adapters active for Milestone 1.
        </div>

        {error && <div className="alert-banner alert-error">{error}</div>}

        <label className="form-label">
          Spoken / Simulated Citizen Report (Telugu, English, or Mixed)
          <textarea
            className="textarea"
            rows={3}
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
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
            <Volume2 size={15} /> Run Voice Extraction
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
            <option value="te-en-mixed">Telugu-English Mixed</option>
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

        <button type="submit" className="btn btn-primary" disabled={loading}>
          <Send size={15} /> {loading ? "Executing Swarm..." : "Submit & Run Swarm Workflow"}
        </button>
      </form>
    </section>
  );
}
