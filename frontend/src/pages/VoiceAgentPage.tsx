import { useEffect, useState } from "react";
import { Mic, MicOff, Volume2 } from "lucide-react";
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
  "“Flood water is rising near <your city or street>”",
  "“Latest incident”",
  "“What is pending”",
  "“Approve”, then “Confirm”",
  "“Show routes”",
  "“Nearest hospital”",
  "“మేలుకో” · “పాజ్”",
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
  const { phase, heard, said, problem } = assistant;
  const [traceSteps, setTraceSteps] = useState<AgentTraceStep[]>([]);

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
          <div className={`acoustic-orb ${orb}`} aria-hidden="true">
            {isVoiceBlocked(phase) || phase === "paused" ? (
              <MicOff size={44} />
            ) : phase === "speaking" ? (
              <Volume2 size={44} />
            ) : (
              <Mic size={44} />
            )}
          </div>
        </div>

        <h1 className="voice-state-heading" role="status">
          {PHASE_LABELS[phase]}
        </h1>
        <p className="voice-status-line">
          {problem || "Speak Telugu, English, or both. No clicking or typing needed."}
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

        <div className="voice-sample-chips" aria-label="Things you can say">
          {SAY_THIS.map((phrase) => (
            <span key={phrase} className="voice-phrase">
              {phrase}
            </span>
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
