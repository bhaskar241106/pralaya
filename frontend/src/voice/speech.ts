import { apiClient } from "../services/api";
import type { LanguageCode } from "../types/contracts";

const CACHE_PREFIX = "pralaya_phrase_v1:";
const MAX_PLAYBACK_MS = 90000;
const SERVER_TTS_BACKOFF_MS = 120000;
let serverTtsUnavailableUntil = 0;

const cacheKey = (text: string, lang: LanguageCode) => `${CACHE_PREFIX}${lang}:${text}`;

/** Android's own voice, exposed by MainActivity: its WebView has no speechSynthesis. */
interface NativeVoice {
  canSpeak(lang: string): boolean;
  speak(text: string, lang: string): void;
  isSpeaking(): boolean;
  stop(): void;
}

const nativeVoice = (window as unknown as { PralayaVoice?: NativeVoice }).PralayaVoice;
// Browsers load their voice list late; asking once at startup gets it ready.
window.speechSynthesis?.getVoices();

export function deviceSpeaksTelugu(): boolean {
  if (nativeVoice) return nativeVoice.canSpeak("te-IN");
  return Boolean(window.speechSynthesis?.getVoices().some((v) => v.lang.startsWith("te")));
}

async function speakWithAndroid(voice: NativeVoice, text: string, lang: string, signal: AbortSignal) {
  voice.speak(text, lang);
  const deadline = Date.now() + Math.min(MAX_PLAYBACK_MS, 3000 + text.length * 110);
  do {
    await new Promise((resolve) => setTimeout(resolve, 200));
  } while (voice.isSpeaking() && Date.now() < deadline && !signal.aborted);
  voice.stop();
}

async function synthesize(text: string, lang: LanguageCode): Promise<string | null> {
  if (Date.now() < serverTtsUnavailableUntil) return null;
  if (!apiClient.getToken("web") && !apiClient.getToken("mobile")) return null;
  const tts = await apiClient.synthesizeBriefing(text, lang);
  if (tts.is_mock) {
    serverTtsUnavailableUntil = Date.now() + SERVER_TTS_BACKOFF_MS;
    return null;
  }
  return tts.audio_base64 || null;
}

/** Keep a fixed phrase on the device: Android has no built-in voice when it is offline. */
export async function prefetchPhrase(text: string, lang: LanguageCode): Promise<void> {
  try {
    if (localStorage.getItem(cacheKey(text, lang))) return;
    const audio = await synthesize(text, lang);
    if (audio) localStorage.setItem(cacheKey(text, lang), audio);
  } catch {
    // The phrase is still shown as text.
  }
}

function playAudio(base64: string, signal: AbortSignal): Promise<boolean> {
  return new Promise((resolve) => {
    const audio = new Audio(`data:audio/wav;base64,${base64}`);
    const finish = (played: boolean) => {
      clearTimeout(timer);
      signal.removeEventListener("abort", stop);
      audio.pause();
      resolve(played);
    };
    const stop = () => finish(true);
    const timer = setTimeout(stop, MAX_PLAYBACK_MS);
    signal.addEventListener("abort", stop);
    audio.onended = stop;
    audio.onerror = () => finish(false);
    audio.play().catch(() => finish(false));
  });
}

function speakWithBrowser(text: string, lang: LanguageCode, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (!("speechSynthesis" in window) || !window.speechSynthesis) {
      resolve();
      return;
    }
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      clearTimeout(watchdog);
      signal.removeEventListener("abort", finish);
      window.speechSynthesis.cancel();
      resolve();
    };
    // Some browsers never report the end of an utterance.
    const timer = setTimeout(finish, Math.min(MAX_PLAYBACK_MS, 3000 + text.length * 110));
    signal.addEventListener("abort", finish);
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lang === "en-IN" ? "en-IN" : "te-IN";
    utterance.onend = finish;
    utterance.onerror = finish;
    window.speechSynthesis.speak(utterance);
    // If browser has no audio backend (e.g. muted/headless), don't lock the mic for 9s.
    const watchdog = setTimeout(() => {
      if (!window.speechSynthesis.speaking && !window.speechSynthesis.pending) {
        finish();
      }
    }, 350);
  });
}

const savedPhrase = (text: string, lang: LanguageCode): string | null => {
  try {
    return localStorage.getItem(cacheKey(text, lang));
  } catch {
    return null;
  }
};

/** A short opening is ready about a second sooner than a whole reply, so ask for it apart. */
function openingAndRest(text: string): string[] {
  const opening = /^.{8,60}?[.:?!](?=\s)/.exec(text)?.[0];
  const rest = opening ? text.slice(opening.length).trim() : "";
  return opening && rest.length > 20 ? [opening, rest] : [text];
}

/** Say text aloud and resolve when it has finished, so the microphone can reopen safely. */
export async function speakAloud(
  text: string,
  lang: LanguageCode,
  signal: AbortSignal
): Promise<void> {
  if (!text || signal.aborted) return;
  const parts = savedPhrase(text, lang) ? [text] : openingAndRest(text);
  // Both are requested now: the rest arrives while the opening is being spoken.
  const recordings = parts.map(
    async (part) => savedPhrase(part, lang) ?? (await synthesize(part, lang).catch(() => null))
  );
  for (const [i, part] of parts.entries()) {
    await speakPart(part, await recordings[i], lang, signal);
  }
}

async function speakPart(
  text: string,
  audio: string | null,
  lang: LanguageCode,
  signal: AbortSignal
): Promise<void> {
  if (signal.aborted) return;
  if (audio && (await playAudio(audio, signal))) return;
  if (signal.aborted) return;
  if (nativeVoice) await speakWithAndroid(nativeVoice, text, lang, signal);
  else await speakWithBrowser(text, lang, signal);
}
