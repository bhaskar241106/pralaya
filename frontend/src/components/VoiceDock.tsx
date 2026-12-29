import { Mic, MicOff } from "lucide-react";
import type { VoiceAssistantState, VoicePhase } from "../voice/useVoiceAssistant";

export const PHASE_LABELS: Record<VoicePhase, string> = {
  off: "Voice off",
  starting: "Starting microphone...",
  "needs-permission": "Allow the microphone once to start",
  "needs-touch": "Touch anywhere once to start",
  listening: "Listening",
  hearing: "Hearing you...",
  thinking: "Working on it...",
  speaking: "Speaking",
  paused: "Asleep. Clap or snap twice",
};

export function isVoiceBlocked(phase: VoicePhase): boolean {
  return phase === "needs-permission" || phase === "needs-touch" || phase === "off";
}

/** Shows what the assistant is doing on every page. It is a display, not a control. */
export function VoiceDock({ assistant }: { assistant: VoiceAssistantState }) {
  const { phase, heard, said, problem } = assistant;
  const detail = problem || (phase === "speaking" ? said : heard && `“${heard}”`);
  return (
    <div className={`voice-dock ${phase}`} role="status" aria-live="polite">
      <span className="voice-dock-icon">
        {isVoiceBlocked(phase) ? <MicOff size={16} /> : <Mic size={16} />}
      </span>
      <span className="voice-dock-text">
        <strong>{PHASE_LABELS[phase]}</strong>
        {detail && <span>{detail}</span>}
      </span>
    </div>
  );
}
