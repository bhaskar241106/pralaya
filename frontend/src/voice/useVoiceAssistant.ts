import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiClient } from "../services/api";
import type { AssistantContext, AssistantReply, LanguageCode } from "../types/contracts";
import { playChime } from "./clapDetector";
import { MicLoop } from "./micLoop";
import { deviceSpeaksTelugu, speakAloud } from "./speech";
import { useListeningTab } from "./useListeningTab";

export type VoicePhase =
  | "off"
  | "other-tab"
  | "starting"
  | "needs-permission"
  | "needs-touch"
  | "listening"
  | "hearing"
  | "thinking"
  | "speaking"
  | "paused";

/** Latitude and longitude stay null until really known: a guess would pin a report wrongly. */
export interface VoicePosition {
  latitude: number | null;
  longitude: number | null;
  label: string;
  /** Metres. Large for a position guessed from the internet address. */
  accuracy?: number | null;
}

export const UNKNOWN_PLACE = "Voice-Active Field Sector";
/** A position looked up from an internet address can be in the wrong town. */
export const INTERNET_ACCURACY_M = 50000;

interface VoiceAssistantOptions {
  enabled: boolean;
  /** Spoken once, when the microphone first opens. */
  greeting: string;
  activeIncidentId?: string | null;
  getPosition: () => VoicePosition;
  /** Sign in if needed; `renew` is set when the saved session was refused. */
  ensureSession: (renew: boolean) => Promise<void>;
  onReply: (reply: AssistantReply) => void;
  /** Start asleep, waiting for two claps, two snaps or "wake up". */
  startAsleep?: boolean;
  /** Go back to sleep after this long without anything it acted on. Other talk does not count. */
  sleepAfterMs?: number;
  onWake?: () => void;
  /** No connection: keep the recording and return what to say about it. */
  onOffline?: (wavBase64: string) => string;
}

export interface VoiceAssistantState {
  phase: VoicePhase;
  heard: string;
  said: string;
  problem: string | null;
  announce: (text: string, lang: LanguageCode) => void;
  wake: () => void;
  pause: () => void;
  sendText: (transcript: string) => Promise<void>;
}

// The room keeps echoing briefly after playback ends.
const WAKE_SPEECH = "PRALAYA X is awake. What is happening?";
const SLEEP_SPEECH = "Going to sleep. Clap twice to wake me.";
const ECHO_TAIL_MS = 400;
/** The same after a reload, so a refreshed page is not mistaken for a second one. */
const LISTENER_ID = (() => {
  const fresh = Math.random().toString(36).slice(2);
  try {
    const kept = sessionStorage.getItem("pralaya_listener") ?? fresh;
    sessionStorage.setItem("pralaya_listener", kept);
    return kept;
  } catch {
    return fresh;
  }
})();
/** With PRALAYA-X open in two browsers, only the page being used should answer. */
const attention = () => (document.visibilityState !== "visible" ? 0 : document.hasFocus() ? 2 : 1);
// Said while the previous sentence was still being understood.
const MAX_WAITING = 3;
// While asleep only "wake up" matters; longer sound is people talking or background noise.
const LONGEST_WAKE_PHRASE_MS = 5000;
// Long enough that quick commands are answered directly.
const STILL_WORKING_MS = 6000;

export function useVoiceAssistant(options: VoiceAssistantOptions): VoiceAssistantState {
  const [phase, setPhase] = useState<VoicePhase>("off");
  const [heard, setHeard] = useState("");
  const [said, setSaid] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  const optionsRef = useRef(options);
  optionsRef.current = options;
  const contextRef = useRef<AssistantContext>({});
  const announcementsRef = useRef<{ text: string; lang: LanguageCode }[]>([]);
  const greetedRef = useRef(false);
  const drainRef = useRef<() => void>(() => {});
  const wakeRef = useRef<() => void>(() => {});
  const pauseRef = useRef<() => void>(() => {});
  const sendTextRef = useRef<(text: string) => Promise<void>>(async () => {});
  const { activeIncidentId } = options;
  const enabled = useListeningTab(options.enabled);
  const wanted = options.enabled;

  // Opening another incident on screen changes what "approve" and "briefing" refer to.
  useEffect(() => {
    if (activeIncidentId && contextRef.current.incident_id !== activeIncidentId) {
      contextRef.current = {
        ...contextRef.current,
        incident_id: activeIncidentId,
        // A new report waiting for "confirm" has nothing to do with the incident on screen.
        pending:
          contextRef.current.pending?.kind === "approval" ? null : contextRef.current.pending,
      };
    }
  }, [activeIncidentId]);

  useEffect(() => {
    if (!enabled) {
      setPhase(wanted ? "other-tab" : "off");
      return;
    }

    const stop = new AbortController();
    let mic: MicLoop | null = null;
    let busy = false;
    let waiting: { audio: string; durationMs: number }[] = [];
    let ready = false;
    let starting = false;
    let resuming = false;
    let currentPhase: VoicePhase = "starting";
    let greeted = greetedRef.current; // Taking over from another tab is not a new start
    let wokeAt = 0;
    let lastUsedAt = Date.now();
    // Someone asked for quiet. Falling asleep by itself still lets urgent news through.
    let quiet = false;
    let speech = new AbortController();
    stop.signal.addEventListener("abort", () => speech.abort());
    if (optionsRef.current.startAsleep && !greetedRef.current) contextRef.current.paused = true;

    const updatePhase = (next: VoicePhase) => {
      currentPhase = next;
      setPhase(next);
    };

    const idlePhase = (): VoicePhase => (contextRef.current.paused ? "paused" : "listening");

    const say = async (text: string, lang: LanguageCode) => {
      if (!text || stop.signal.aborted) return;
      setSaid(text);
      updatePhase("speaking");
      speech = new AbortController();
      waiting = []; // Said before this answer, so it cannot be a reply to it
      await speakMuted(text, lang, speech.signal);
    };

    /** The microphone is closed while speaking, so the app never hears itself. */
    const speakMuted = async (text: string, lang: LanguageCode, signal: AbortSignal) => {
      mic?.setMuted(true);
      try {
        await speakAloud(text, lang, signal);
        await new Promise((resolve) => setTimeout(resolve, ECHO_TAIL_MS));
      } finally {
        if (!stop.signal.aborted) mic?.setMuted(false);
      }
    };

    /**
     * One thing at a time. The microphone stays open while a sentence is being understood:
     * in a busy room it would otherwise miss the start of the next one.
     * Work returns false when nobody was using the app, such as after background talk.
     */
    const exclusively = async (work: () => Promise<boolean | void>) => {
      if (busy || stop.signal.aborted) return;
      busy = true;
      try {
        // Background talk must not keep it awake: awake, every sound goes to the online service.
        if ((await work()) !== false) lastUsedAt = Date.now();
      } finally {
        busy = false;
        if (!stop.signal.aborted) {
          updatePhase(idlePhase());
          const next = waiting.shift();
          if (next) onUtterance(next.audio, next.durationMs);
          else drainRef.current();
        }
      }
    };

    const drain = () => {
      const { pending } = contextRef.current;
      const awaitingConfirm = pending && Date.parse(pending.expires_at) > Date.now();
      if (!ready || busy || quiet || awaitingConfirm) return;
      const next = announcementsRef.current.shift();
      if (next) void exclusively(() => say(next.text, next.lang));
    };
    drainRef.current = drain;
    const sleepIfUnused = () => {
      const limit = optionsRef.current.sleepAfterMs;
      if (!limit || !ready || busy || contextRef.current.paused) return;
      if (Date.now() - lastUsedAt < limit) return;
      contextRef.current = { ...contextRef.current, paused: true, pending: null };
      void exclusively(() => say(SLEEP_SPEECH, "en-IN"));
    };
    // Announcements held back by an open confirmation go out once it lapses.
    const drainTimer = setInterval(() => {
      drain();
      sleepIfUnused();
    }, 5000);

    const onDoubleClap = () => {
      if (!ready) return;
      if (contextRef.current.paused) {
        contextRef.current = { ...contextRef.current, paused: false };
        quiet = false;
        wokeAt = lastUsedAt = Date.now();
        playChime();
        optionsRef.current.onWake?.();
        announcementsRef.current.unshift({ text: WAKE_SPEECH, lang: "en-IN" });
        updatePhase(busy ? "thinking" : "listening");
        drain();
      } else if (busy) {
        speech.abort(); // Clapping over a long answer cuts it short.
      } else {
        playChime();
      }
    };

    const ask = async (input: { audio?: string; transcript?: string }): Promise<AssistantReply> => {
      const send = () => {
        const at = optionsRef.current.getPosition();
        return apiClient.voiceAssistant({
          audio_base64: input.audio,
          transcript: input.transcript,
          reported_location: at.label,
          latitude: at.latitude,
          longitude: at.longitude,
          accuracy: at.accuracy,
          context: contextRef.current,
          device_speaks_telugu: deviceSpeaksTelugu(),
          listener_id: LISTENER_ID,
          attention: attention(),
        });
      };
      await optionsRef.current.ensureSession(false);
      try {
        return await send();
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 401) throw err;
        await optionsRef.current.ensureSession(true);
        return send();
      }
    };

    const submitTurn = async (input: { audio?: string; transcript?: string }): Promise<boolean> => {
      const askedAt = Date.now();
      if (!contextRef.current.paused || input.transcript) updatePhase("thinking");
      let reply: AssistantReply;
      let stillWorking = Promise.resolve();
      const slowTimer = setTimeout(() => {
        if (contextRef.current.paused) return;
        stillWorking = speakMuted("Working on it. Please wait.", "en-IN", stop.signal);
      }, STILL_WORKING_MS);
      try {
        reply = await ask(input).finally(() => clearTimeout(slowTimer));
        await stillWorking;
      } catch (err) {
        await stillWorking;
        if (stop.signal.aborted || (contextRef.current.paused && !input.transcript)) return false;
        const offline = !(err instanceof ApiError) || err.status >= 502;
        setProblem(offline ? "No connection to the server" : (err as Error).message);
        const text =
          offline && input.audio && optionsRef.current.onOffline
            ? optionsRef.current.onOffline(input.audio)
            : "Sorry, that did not work. Please try again.";
        await say(text, "en-IN");
        return false;
      }
      if (stop.signal.aborted) return false;
      setProblem(null);
      // Clapped awake while the server was still checking for "wake up".
      const clapped = wokeAt > askedAt;
      contextRef.current = clapped ? { ...reply.context, paused: false } : reply.context;
      if (reply.control) quiet = reply.control === "pause" && !clapped;
      if (reply.control === "resume") {
        playChime();
        optionsRef.current.onWake?.();
      }
      if (reply.transcript && !(reply.context.paused && !reply.control)) {
        setHeard(reply.transcript);
      }
      optionsRef.current.onReply(reply);
      await say(reply.speech, reply.speech_language);
      return Boolean(reply.speech || reply.control);
    };

    const onUtterance = (audio: string, durationMs: number) => {
      if (contextRef.current.paused && durationMs > LONGEST_WAKE_PHRASE_MS) return;
      if (busy) {
        waiting = [...waiting, { audio, durationMs }].slice(-MAX_WAITING);
        return;
      }
      void exclusively(() => submitTurn({ audio }));
    };

    sendTextRef.current = async (transcript: string) => {
      const clean = transcript.trim();
      if (!clean || stop.signal.aborted) return;
      contextRef.current = { ...contextRef.current, paused: false };
      quiet = false;
      speech.abort();
      for (let i = 0; i < 40 && busy && !stop.signal.aborted; i += 1) {
        await new Promise((r) => setTimeout(r, 50));
      }
      if (stop.signal.aborted) return;
      setHeard(clean);
      await exclusively(() => submitTurn({ transcript: clean }));
    };

    const finishReady = async () => {
      if (stop.signal.aborted || ready) return;
      ready = true;
      setProblem(null);
      updatePhase(idlePhase());
      void optionsRef.current.ensureSession(false).catch(() => {
        if (!stop.signal.aborted) setProblem("No connection to the server");
      });
      if (!greeted) {
        greeted = true;
        greetedRef.current = true;
        if (!contextRef.current.paused) {
          void exclusively(() => say("PRALAYA X is listening. Describe a hazard or command.", "en-IN"));
        }
      }
    };

    const begin = async () => {
      if (stop.signal.aborted || ready || starting) return;
      starting = true;
      try {
        updatePhase("starting");
        mic?.dispose();
        const current = new MicLoop({
          onSpeechStart: () => !busy && !contextRef.current.paused && updatePhase("hearing"),
          onDiscarded: () => !busy && updatePhase(idlePhase()),
          onDoubleClap,
          onUtterance,
          onLost: () => {
            ready = false;
            setProblem("Microphone disconnected");
            void begin();
          },
        });
        mic = current;
        try {
          await current.start();
        } catch (err) {
          if (stop.signal.aborted || mic !== current) return;
          const refused = err instanceof DOMException && err.name === "NotAllowedError";
          setProblem(refused ? null : (err as Error).message);
          updatePhase("needs-permission");
          return;
        }
        if (stop.signal.aborted || mic !== current) return;
        if (!(await current.resume())) {
          if (!stop.signal.aborted) updatePhase("needs-touch");
          return;
        }
        if (stop.signal.aborted || ready || mic !== current) return;
        starting = false;
        await finishReady();
      } finally {
        starting = false;
      }
    };

    const resumeFromTouch = async () => {
      if (stop.signal.aborted || ready || resuming || !mic || currentPhase !== "needs-touch") {
        return;
      }
      resuming = true;
      const target = mic;
      try {
        const resumed = await target.resume();
        if (stop.signal.aborted || mic !== target || ready) return;
        if (resumed) {
          await finishReady();
        }
      } finally {
        resuming = false;
      }
    };

    // Recover when permission is granted, a microphone is plugged in, or a suspended AudioContext is touched.
    const onPermissionChange = () => {
      if (permission?.state !== "denied") void begin();
    };
    const onDeviceChange = () => {
      if (!ready && currentPhase !== "needs-touch") void begin();
    };
    const onTouchOrFocus = () => {
      if (currentPhase === "needs-touch") {
        void resumeFromTouch();
      }
    };
    wakeRef.current = () => {
      if (stop.signal.aborted) return;
      contextRef.current = { ...contextRef.current, paused: false };
      quiet = false;
      wokeAt = lastUsedAt = Date.now();
      if (currentPhase === "needs-touch") {
        void resumeFromTouch();
        return;
      }
      if (!ready && !starting) {
        void begin();
        return;
      }
      if (currentPhase === "speaking") {
        speech.abort();
      }
      if (ready && !busy) {
        updatePhase("listening");
      }
    };

    pauseRef.current = () => {
      if (stop.signal.aborted) return;
      speech.abort();
      contextRef.current = { ...contextRef.current, paused: true, pending: null };
      if (ready && !busy) updatePhase("paused");
    };

    let permission: PermissionStatus | null = null;
    navigator.permissions
      ?.query({ name: "microphone" as PermissionName })
      .then((status) => {
        if (stop.signal.aborted) return;
        permission = status;
        status.addEventListener("change", onPermissionChange);
      })
      .catch(() => {});
    navigator.mediaDevices?.addEventListener?.("devicechange", onDeviceChange);
    window.addEventListener("pointerdown", onTouchOrFocus);
    window.addEventListener("focus", onTouchOrFocus);
    void begin();

    return () => {
      stop.abort();
      clearInterval(drainTimer);
      permission?.removeEventListener("change", onPermissionChange);
      navigator.mediaDevices?.removeEventListener?.("devicechange", onDeviceChange);
      window.removeEventListener("pointerdown", onTouchOrFocus);
      window.removeEventListener("focus", onTouchOrFocus);
      mic?.dispose();
    };
  }, [enabled, wanted]);

  const announce = useCallback((text: string, lang: LanguageCode) => {
    announcementsRef.current.push({ text, lang });
    drainRef.current();
  }, []);

  const wake = useCallback(() => wakeRef.current(), []);
  const pause = useCallback(() => pauseRef.current(), []);
  const sendText = useCallback((transcript: string) => sendTextRef.current(transcript), []);

  return { phase, heard, said, problem, announce, wake, pause, sendText };
}
