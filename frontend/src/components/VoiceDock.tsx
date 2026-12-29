import { Mic, MicOff } from "lucide-react";
import type { VoiceAssistantState, VoicePhase } from "../voice/useVoiceAssistant";

export const PHASE_LABELS: Record<VoicePhase, string> = {
  off: "Voice off",
  "other-tab": "Listening in another tab. Click to talk here",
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
  return phase === "needs-permission" || phase === "needs-touch" || phase === "off" || phase === "other-tab";
}

/** Shows what the assistant is doing on every page; clicking wakes or pauses hands-free listening. */
export function VoiceDock({ assistant }: { assistant: VoiceAssistantState }) {
  const { phase, heard, said, problem, wake, pause } = assistant;
  const detail = problem || (phase === "speaking" ? said : heard && `“${heard}”`);
  const canWake = phase === "paused" || isVoiceBlocked(phase);
  const handleToggle = () => {
    if (canWake || phase === "speaking") wake();
    else if (phase === "listening" || phase === "hearing") pause();
  };
  return (
    <button
      type="button"
      className={`voice-dock ${phase}`}
      role="status"
      aria-live="polite"
      onClick={handleToggle}
      title={canWake ? "Tap to wake microphone" : "Tap to pause or interrupt"}
    >
      <span className="voice-dock-icon">
        {isVoiceBlocked(phase) ? <MicOff size={16} /> : <Mic size={16} />}
      </span>
      <span className="voice-dock-text">
        <strong>{PHASE_LABELS[phase]}</strong>
        {detail && <span>{detail}</span>}
      </span>
    </button>
  );
}
