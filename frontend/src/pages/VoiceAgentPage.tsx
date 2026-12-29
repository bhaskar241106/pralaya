import { useEffect, useState } from "react";
import { Mic, MicOff, Send, Volume2 } from "lucide-react";
import { TopBarNav, type AppView } from "../components/TopBarNav";
import { PHASE_LABELS, isVoiceBlocked } from "../components/VoiceDock";
import { useOperationalSocket } from "../hooks/useOperationalSocket";
import { apiClient } from "../services/api";
import type { AgentTraceStep, UserProfile } from "../types/contracts";
import type { VoiceAssistantState, VoicePhase } from "../voice/useVoiceAssistant";

interface VoiceAgentPageProps {
  user: UserProfile | null;
  assistant: VoiceAssistantState;
  activeIncidentId: string | null;
  activeIncidentLabel?: string | null;
  onNavigate: (view: AppView) => void;
  onLogout?: () => void;
}

const SAY_THIS = [
  "Flood water is rising near Mangalagiri",
  "Latest incident",
  "What is pending",
  "Show routes",
  "Nearest hospital",
  "Approve",
  "మేలుకో",
];

// The orb already has animations for these four states.
const ORB_CLASS: Partial<Record<VoicePhase, string>> = {
  listening: "listening",
  hearing: "listening",
  thinking: "swarming",
  speaking: "speaking",
};

/** Full-screen view of the assistant. Everything here is driven by speech. */
export function VoiceAgentPage({
  user,
  assistant,
  activeIncidentId,
  activeIncidentLabel,
  onNavigate,
  onLogout,
}: VoiceAgentPageProps) {
  const { phase, heard, said, problem, wake, pause, sendText } = assistant;
  const [traceSteps, setTraceSteps] = useState<AgentTraceStep[]>([]);
  const [manualCmd, setManualCmd] = useState("");

  useOperationalSocket(
    Boolean(user),
    () => {},
    (step) => setTraceSteps((prev) => (step.step_index === 1 ? [step] : [...prev, step]))
  );

  useEffect(() => {
    if (!activeIncidentId || !user) return;
    let cancelled = false;
    apiClient
      .getIncidentDetail(activeIncidentId)
      .then((detail) => {
        if (!cancelled) setTraceSteps(detail.intelligence?.agent_trace ?? []);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [activeIncidentId, user]);

  const orb = ORB_CLASS[phase] ?? "idle";
  const isWaiting = isVoiceBlocked(phase) || phase === "paused";
  const handleOrbClick = () => {
    if (isWaiting || phase === "speaking") wake();
    else if (phase === "listening" || phase === "hearing") pause();
  };
  const submitManual = async () => {
    const clean = manualCmd.trim();
    if (!clean) return;
    setManualCmd("");
    await sendText(clean);
  };
  return (
    <div className="voice-agent-shell">
      <TopBarNav
        activeView="voice"
        user={user}
        activeIncidentLabel={activeIncidentLabel}
        variant="floating"
        onNavigate={onNavigate}
        onLogout={onLogout}
      />

      <main className="voice-agent-stage">
        <div className="orb-container">
          <div className={`orb-ring orb-ring-outer ${orb}`} />
          <div className={`orb-ring orb-ring-inner ${orb}`} />
          <button
            type="button"
            className={`acoustic-orb ${orb}`}
            aria-label={isWaiting ? "Tap to wake microphone" : "Tap to pause or interrupt"}
            onClick={handleOrbClick}
          >
            {isWaiting ? (
              <MicOff size={44} />
            ) : phase === "speaking" ? (
              <Volume2 size={44} />
            ) : (
              <Mic size={44} />
            )}
          </button>
        </div>

        <h1 className="voice-state-heading" role="status">
          {PHASE_LABELS[phase]}
        </h1>
        <p className="voice-status-line">
          {problem ||
            (isWaiting
              ? "Tap the orb above or clap twice to start listening."
              : "Listening live — speak Telugu, English, or Tenglish, or tap a phrase below.")}
        </p>

        <div className="voice-readout-grid">
          <div className="voice-readout-card">
            <span className="voice-card-label">YOU SAID</span>
            <p className="voice-card-text">{heard || "Waiting for you to speak."}</p>
          </div>
          <div className="voice-readout-card">
            <span className="voice-card-label">PRALAYA-X SAID</span>
            <p className="voice-card-text">{said || "Replies are spoken aloud and shown here."}</p>
          </div>
        </div>

        <div className="lechat-input-row" style={{ width: "100%", maxWidth: 680 }}>
          <input
            className="lechat-input"
            aria-label="Send voice command by text"
            placeholder="Optional backup: type a Telugu or English command if mic is muted..."
            value={manualCmd}
            onChange={(e) => setManualCmd(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void submitManual();
            }}
          />
          <button
            type="button"
            className="lechat-send-btn"
            disabled={phase === "thinking"}
            onClick={() => void submitManual()}
          >
            <Send size={14} /> Send
          </button>
        </div>

        <div className="voice-sample-chips" aria-label="Things you can say">
          {SAY_THIS.map((phrase) => (
            <button
              key={phrase}
              type="button"
              className="voice-sample-chip"
              onClick={() => void sendText(phrase)}
            >
              “{phrase}”
            </button>
          ))}
        </div>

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
