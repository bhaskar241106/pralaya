import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Crosshair,
  Mic,
  MicOff,
  Radar,
  Radio,
  Volume2,
} from "lucide-react";
import { TopBarNav, type AppView } from "../components/TopBarNav";
import { apiClient } from "../services/api";
import type {
  AgentTraceStep,
  IncidentWorkflowResponse,
  LanguageCode,
  UserProfile,
} from "../types/contracts";

interface VoiceAgentPageProps {
  user: UserProfile | null;
  activeIncidentId: string | null;
  activeIncidentLabel?: string | null;
  onSessionEstablished: (user: UserProfile, token: string) => void;
  onIncidentCreated: (incidentId: string, label: string) => void;
  onNavigate: (view: AppView) => void;
  onLogout?: () => void;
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

type VoiceState = "idle" | "listening" | "swarming" | "speaking";

export function VoiceAgentPage({
  user,
  activeIncidentId,
  activeIncidentLabel,
  onSessionEstablished,
  onIncidentCreated,
  onNavigate,
  onLogout,
}: VoiceAgentPageProps) {
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [handsFree, setHandsFree] = useState(true);
  const [language, setLanguage] = useState<LanguageCode>("te-IN");
  const [lastTranscript, setLastTranscript] = useState(
    "Tap the acoustic orb once or speak in Telugu, English, or Tenglish — zero keyboard needed."
  );
  const [workflow, setWorkflow] = useState<IncidentWorkflowResponse | null>(null);
  const [traceSteps, setTraceSteps] = useState<AgentTraceStep[]>([]);
  const [statusNotice, setStatusNotice] = useState<string>("Connecting voice channel...");
  const [approvedNotice, setApprovedNotice] = useState<string | null>(null);
  const [liveSector, setLiveSector] = useState<{
    lat: number;
    lon: number;
    label: string;
    source: string;
  } | null>(null);

  const recRef = useRef<SpeechRecLike | null>(null);
  const mediaRecRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const refreshLiveLocation = useCallback(async () => {
    const resolveWithServer = async (lat?: number, lon?: number) => {
      try {
        const pub = await apiClient.getPublicTelemetry(lat, lon);
        setLiveSector({
          lat: pub.sector.latitude,
          lon: pub.sector.longitude,
          label: pub.sector.label,
          source: pub.sector.source,
        });
      } catch {
        // Offline-safe
      }
    };

    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) =>
          void resolveWithServer(
            Number(pos.coords.latitude.toFixed(4)),
            Number(pos.coords.longitude.toFixed(4))
          ),
        () => void resolveWithServer(),
        { timeout: 2500 }
      );
    } else {
      await resolveWithServer();
    }
  }, []);

  // Establish shared authenticated session & real-time sector location
  const ensureSession = useCallback(async () => {
    try {
      await apiClient.getHealth();
      if (!user) {
        const res = await apiClient.login("collector.ntr", "PralayaDev!2026");
        onSessionEstablished(res.user, res.access_token);
      }
      setStatusNotice("Voice Agent Ready · Say any hazard & city name or speak hands-free");
    } catch {
      setStatusNotice("Backend unreachable — verify API server on port 8010");
    }
  }, [onSessionEstablished, user]);

  useEffect(() => {
    void ensureSession();
    void refreshLiveLocation();
  }, [ensureSession, refreshLiveLocation]);

  // If navigating back with an active incident already open in Command Map, load its details
  useEffect(() => {
    if (activeIncidentId && !workflow) {
      apiClient
        .getIncidentDetail(activeIncidentId)
        .then((detail) => {
          setWorkflow({
            incident: detail.incident,
            tasks: detail.tasks,
            findings: detail.findings,
            evidence: detail.evidence,
            approvals: detail.approvals,
            intelligence: detail.intelligence,
            coordination_summary:
              detail.intelligence?.spoken_briefing_text || detail.incident.description,
            status: detail.incident.status,
            executed_at: detail.incident.reported_at,
            is_simulated_workflow: false,
            audit_events: [],
          });
          setLastTranscript(detail.incident.description);
          if (detail.intelligence?.agent_trace) {
            setTraceSteps(detail.intelligence.agent_trace);
          }
        })
        .catch(() => {
          // ignore if stale
        });
    }
  }, [activeIncidentId, workflow]);

  useEffect(() => {
    return () => {
      recRef.current?.stop();
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    };
  }, []);

  const speakResponse = useCallback(
    async (text: string, lang: LanguageCode) => {
      setVoiceState("speaking");
      try {
        const tts = await apiClient.synthesizeBriefing(text, lang);
        if (!tts.is_mock && tts.audio_base64) {
          const audio = new Audio(`data:audio/wav;base64,${tts.audio_base64}`);
          await new Promise<void>((resolve) => {
            audio.onended = () => resolve();
            audio.onerror = () => resolve();
            void audio.play().catch(() => resolve());
          });
          setVoiceState("idle");
          return;
        }
      } catch {
        // Fallback to browser Web Speech API
      }

      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        await new Promise<void>((resolve) => {
          const utter = new SpeechSynthesisUtterance(text);
          utter.lang = lang === "en-IN" ? "en-IN" : "te-IN";
          utter.onend = () => resolve();
          utter.onerror = () => resolve();
          window.speechSynthesis.speak(utter);
        });
      }
      setVoiceState("idle");
    },
    []
  );

  const executeVoiceInput = useCallback(
    async (opts: { transcript?: string; audioBase64?: string }) => {
      setApprovedNotice(null);
      setVoiceState("swarming");
      setTraceSteps([]);

      const spokenLower = (opts.transcript || "").toLowerCase().trim();

      // Hands-free Voice-Only Approval Gate
      if (
        spokenLower &&
        (spokenLower.includes("approve") || spokenLower.includes("ఆమోదించు")) &&
        workflow?.approvals?.[0]?.decision === "pending"
      ) {
        try {
          const appId = workflow.approvals[0].approval_id;
          const updated = await apiClient.decideApproval(
            appId,
            "approved",
            "Approved hands-free by voice command."
          );
          setWorkflow((prev) =>
            prev
              ? {
                  ...prev,
                  approvals: prev.approvals.map((a) =>
                    a.approval_id === updated.approval_id ? updated : a
                  ),
                }
              : prev
          );
          setApprovedNotice("Action Approved via Voice Command & Logged");
          await speakResponse(
            "Action approved and recorded in the audit log.",
            language
          );
          return;
        } catch (err) {
          setStatusNotice(err instanceof Error ? err.message : "Approval failed");
          setVoiceState("idle");
          return;
        }
      }

      try {
        let coords = liveSector
          ? { lat: liveSector.lat, lon: liveSector.lon, label: liveSector.label }
          : { lat: 16.5062, lon: 80.648, label: "Dynamic Sensor Sector" };

        if (navigator.geolocation) {
          coords = await new Promise((resolve) => {
            navigator.geolocation.getCurrentPosition(
              (pos) =>
                resolve({
                  lat: Number(pos.coords.latitude.toFixed(4)),
                  lon: Number(pos.coords.longitude.toFixed(4)),
                  label: liveSector?.label || "Live GPS Position",
                }),
              () => resolve(coords),
              { timeout: 1800 }
            );
          });
        }

        const wf = await apiClient.runAutoVoiceWorkflow({
          sample_transcript: opts.transcript,
          audio_base64: opts.audioBase64,
          reported_location: coords.label,
          latitude: coords.lat,
          longitude: coords.lon,
          language_hint: language,
        });

        setWorkflow(wf);
        setLastTranscript(wf.incident.description);
        onIncidentCreated(wf.incident.incident_id, wf.incident.reported_location);
        if (wf.intelligence?.agent_trace) {
          setTraceSteps(wf.intelligence.agent_trace);
        }
        const briefing =
          wf.intelligence?.spoken_briefing_text ||
          "Hazard analyzed across 12 specialist capabilities.";
        setStatusNotice(
          `Swarm complete in ${wf.intelligence?.evaluation_metrics?.end_to_end_latency_ms || 0} ms · Synced to Command Map`
        );
        await speakResponse(briefing, wf.incident.language);
      } catch (err) {
        setStatusNotice(err instanceof Error ? err.message : "Voice workflow failed");
        setVoiceState("idle");
      }
    },
    [language, liveSector, onIncidentCreated, speakResponse, workflow]
  );

  const startVoiceListen = useCallback(async () => {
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
      rec.continuous = false;
      rec.onresult = (ev) => {
        const spoken = ev.results?.[0]?.[0]?.transcript;
        if (spoken) {
          setLastTranscript(spoken);
          void executeVoiceInput({ transcript: spoken });
        } else {
          setVoiceState("idle");
        }
      };
      rec.onerror = () => {
        setVoiceState("idle");
      };
      rec.onend = () => {
        setVoiceState((prev) => (prev === "listening" ? "idle" : prev));
      };
      recRef.current = rec;
      setVoiceState("listening");
      setStatusNotice(`Listening (${rec.lang})... speak naturally`);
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
          void executeVoiceInput({ audioBase64: btoa(bin) });
        };
        mediaRecRef.current = recorder;
        recorder.start();
        setVoiceState("listening");
        setStatusNotice("Recording microphone clip... tap orb again when done");
        return;
      } catch {
        setStatusNotice("Microphone permission unavailable — tap a voice sample below.");
      }
    }

    void executeVoiceInput({
      transcript:
        "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది.",
    });
  }, [executeVoiceInput, language, voiceState]);

  const orbLabel =
    voiceState === "listening"
      ? "Listening..."
      : voiceState === "swarming"
      ? "12 Agents Analyzing..."
      : voiceState === "speaking"
      ? "Speaking Briefing..."
      : "Tap Orb & Speak";

  return (
    <div className="voice-agent-shell">
      <TopBarNav
        activeView="voice"
        user={user}
        activeIncidentLabel={activeIncidentLabel || workflow?.incident.reported_location}
        variant="floating"
        onNavigate={onNavigate}
        onLogout={onLogout}
      />

      <main className="voice-agent-stage">
        {/* Language & Hands-Free Pills */}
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
          <button
            type="button"
            className={`voice-lang-pill ${handsFree ? "active" : ""}`}
            onClick={() => setHandsFree((v) => !v)}
          >
            <Radio size={12} /> {handsFree ? "Zero-Keyboard Active" : "Manual"}
          </button>
          <button
            type="button"
            className="voice-lang-pill"
            onClick={() => void refreshLiveLocation()}
            title="Refresh live GPS / GeoIP sector coordinates"
          >
            <Crosshair size={12} />{" "}
            {liveSector
              ? `${liveSector.label} (${liveSector.lat.toFixed(2)}, ${liveSector.lon.toFixed(2)})`
              : "Detecting GPS..."}
          </button>
        </div>

        {/* Central Acoustic Orb */}
        <div className="orb-container">
          <div className={`orb-ring orb-ring-outer ${voiceState}`} />
          <div className={`orb-ring orb-ring-inner ${voiceState}`} />
          <button
            type="button"
            className={`acoustic-orb ${voiceState}`}
            onClick={() => void startVoiceListen()}
            aria-label={orbLabel}
          >
            {voiceState === "listening" ? (
              <MicOff size={44} />
            ) : voiceState === "speaking" ? (
              <Volume2 size={44} />
            ) : (
              <Mic size={44} />
            )}
          </button>
        </div>

        <h1 className="voice-state-heading">{orbLabel}</h1>
        <p className="voice-status-line">{statusNotice}</p>

        {/* Quick Voice Command Chips (no typing required) */}
        <div className="voice-sample-chips">
          <button
            type="button"
            className="voice-sample-chip"
            onClick={() =>
              void executeVoiceInput({
                transcript:
                  "గుంటూరు ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది.",
              })
            }
          >
            Speak Sample (Telugu · Guntur)
          </button>
          <button
            type="button"
            className="voice-sample-chip"
            onClick={() =>
              void executeVoiceInput({
                transcript:
                  "Heavy cyclone surge near Beach Road, Visakhapatnam blocking ambulance route to hospital.",
              })
            }
          >
            Speak Sample (Vizag Surge)
          </button>
          {workflow?.approvals?.[0]?.decision === "pending" && (
            <button
              type="button"
              className="voice-sample-chip approve"
              onClick={() => void executeVoiceInput({ transcript: "approve" })}
            >
              <CheckCircle2 size={14} /> Voice Command: &ldquo;Approve&rdquo;
            </button>
          )}
          {workflow?.incident && (
            <button
              type="button"
              className="voice-sample-chip map-jump"
              onClick={() => onNavigate("console")}
            >
              <Radar size={14} /> Inspect on Command Map
            </button>
          )}
        </div>

        {approvedNotice && (
          <div className="voice-approved-banner">
            <CheckCircle2 size={16} /> {approvedNotice}
          </div>
        )}

        {/* Transcript & Live Briefing Readout */}
        <div className="voice-readout-grid">
          <div className="voice-readout-card">
            <span className="voice-card-label">SPOKEN INPUT TRANSCRIPT</span>
            <p className="voice-card-text">{lastTranscript}</p>
          </div>

          <div className="voice-readout-card">
            <span className="voice-card-label">SPOKEN AGENT BRIEFING</span>
            <p className="voice-card-text">
              {workflow?.intelligence?.spoken_briefing_text ||
                "Waiting for voice report. Agents correlate live Open-Meteo weather, OpenStreetMap hospitals, BFS cascades, and OSRM bypass routes automatically."}
            </p>
          </div>
        </div>

        {/* Live Tool Trace Strip */}
        {traceSteps.length > 0 && (
          <div className="voice-trace-strip">
            {traceSteps.slice(-4).map((step) => (
              <div key={step.step_index} className="voice-trace-pill">
                <strong>
                  #{step.step_index} {step.tool_name}
                </strong>
                <span>
                  {step.data_source} · {step.latency_ms}ms
                </span>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
