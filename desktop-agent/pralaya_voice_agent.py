"""PRALAYA-X Standalone Desktop Voice-Only Agent.

Zero-keyboard hands-free disaster intelligence agent for Windows, macOS, and Linux.
Listens continuously via microphone VAD, transcribes Telugu/English/Tenglish speech
(Sarvam Saaras online or faster-whisper offline), executes the 12-Capability Swarm
via the PRALAYA-X server (or falls back offline to local Ollama qwen3:8b), and
speaks actionable briefings back using Sarvam Bulbul or OS native speech synthesis.
"""

from __future__ import annotations

import base64
import io
import json
import os
import platform
import queue
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

DEFAULT_SERVER = os.getenv("PRALAYA_SERVER_URL", "http://127.0.0.1:8010").rstrip("/")
DEFAULT_OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_USER = os.getenv("PRALAYA_USERNAME", "collector.ntr")
DEFAULT_PASS = os.getenv("PRALAYA_PASSWORD", "PralayaDev!2026")
DEFAULT_LANG = os.getenv("PRALAYA_LANGUAGE", "te-IN")
SAMPLE_RATE = 16000


def speak(text: str) -> None:
    """Speak response hands-free using Windows SAPI / macOS say / espeak."""
    print(f"\n[PRALAYA-X VOICE]: {text}\n")
    system = platform.system()
    try:
        if system == "Windows":
            safe = text.replace("'", " ")
            cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Speak('{safe}')"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif system == "Darwin":
            subprocess.run(["say", text], check=False)
        else:
            subprocess.run(["espeak", text], check=False)
    except Exception:
        pass


def http_json(url: str, payload: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def record_utterance_vad(
    silence_threshold: float = 0.015,
    silence_seconds: float = 1.4,
    max_seconds: float = 15.0,
) -> bytes | None:
    """Record a single spoken utterance automatically using energy VAD (no keyboard)."""
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError:
        print("Install voice dependencies first: pip install sounddevice numpy faster-whisper")
        return None

    audio_q: queue.Queue = queue.Queue()
    block_size = int(SAMPLE_RATE * 0.1)  # 100ms chunks

    def callback(indata, _frames, _time, _status):
        audio_q.put(indata.copy())

    print("Listening hands-free... speak Telugu or English (say 'exit' to quit).")
    chunks = []
    speech_started = False
    silent_blocks = 0
    max_silent = int(silence_seconds / 0.1)
    max_blocks = int(max_seconds / 0.1)

    with sd.InputStream(
        samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=block_size, callback=callback
    ):
        for _ in range(max_blocks):
            chunk = audio_q.get()
            rms = float(np.sqrt(np.mean(np.square(chunk))))
            if rms >= silence_threshold:
                speech_started = True
                silent_blocks = 0
                chunks.append(chunk)
            elif speech_started:
                silent_blocks += 1
                chunks.append(chunk)
                if silent_blocks >= max_silent:
                    break

    if not speech_started or not chunks:
        return None

    pcm = np.concatenate(chunks, axis=0)
    pcm_i16 = np.clip(pcm * 32767.0, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_i16.tobytes())
    return buf.getvalue()


def offline_ollama_fallback(transcript: str) -> str:
    """Direct offline Ollama qwen3:8b reasoning when server is unreachable."""
    try:
        res = http_json(
            f"{DEFAULT_OLLAMA}/api/generate",
            payload={
                "model": "qwen3:8b",
                "prompt": (
                    "You are PRALAYA-X Voice Agent in offline mode. "
                    f"Analyze this disaster report concisely in 2 sentences: {transcript}"
                ),
                "stream": False,
                "think": False,
                "options": {"num_ctx": 2048, "num_predict": 90},
            },
        )
        return str(res.get("response", "")).strip() or "Offline assessment recorded locally."
    except Exception:
        return "Network and local Ollama unavailable; report logged locally."


def run_voice_loop() -> None:
    print("=" * 60)
    print("  PRALAYA-X STANDALONE VOICE AGENT (ZERO-KEYBOARD MODE)")
    print("=" * 60)

    token: str | None = None
    try:
        auth = http_json(
            f"{DEFAULT_SERVER}/api/v1/auth/login",
            payload={"username": DEFAULT_USER, "password": DEFAULT_PASS},
        )
        token = auth.get("access_token")
        speak("PRALAYA X voice agent online and ready. Listening for hazard reports.")
    except Exception:
        speak("PRALAYA X server unreachable. Switching to offline local voice mode.")

    last_pending_approval_id: str | None = None

    while True:
        wav_bytes = record_utterance_vad()
        if wav_bytes is None:
            time.sleep(0.2)
            continue

        # Voice command handling or full swarm execution
        if token:
            try:
                audio_b64 = base64.b64encode(wav_bytes).decode("ascii")
                wf = http_json(
                    f"{DEFAULT_SERVER}/api/v1/voice/auto-workflow",
                    payload={
                        "audio_base64": audio_b64,
                        "reported_location": "Desktop Voice Terminal",
                        "coordinates": {"latitude": 16.5062, "longitude": 80.6480},
                        "language_hint": DEFAULT_LANG,
                        "consent_to_retain_audio": False,
                    },
                    token=token,
                )
                transcript = wf["incident"]["description"].lower()
                if any(w in transcript for w in ("quit", "exit", "stop agent")):
                    speak("PRALAYA X voice agent shutting down.")
                    break

                approvals = wf.get("approvals", [])
                if approvals:
                    last_pending_approval_id = approvals[0]["approval_id"]

                if "approve" in transcript and last_pending_approval_id:
                    http_json(
                        f"{DEFAULT_SERVER}/api/v1/approvals/{last_pending_approval_id}/decision",
                        payload={
                            "decision": "approved",
                            "decision_reason": "Approved via desktop voice command.",
                        },
                        token=token,
                    )
                    speak("Action approved by voice command and logged to audit trail.")
                    continue

                briefing = wf.get("intelligence", {}).get(
                    "spoken_briefing_text", "Incident analyzed and queued for human approval."
                )
                speak(briefing)
                continue
            except Exception as exc:
                print(f"[Server fallback]: {exc}")

        # Pure offline Whisper + Ollama fallback
        try:
            from faster_whisper import WhisperModel

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(wav_bytes)
                tmp_path = Path(tmp.name)
            try:
                model = WhisperModel("small", device="auto", compute_type="int8")
                segments, _ = model.transcribe(str(tmp_path), beam_size=2)
                text = " ".join(s.text.strip() for s in segments).strip()
            finally:
                tmp_path.unlink(missing_ok=True)
            if text:
                if any(w in text.lower() for w in ("quit", "exit", "stop agent")):
                    speak("Shutting down offline voice agent.")
                    break
                speak(offline_ollama_fallback(text))
        except Exception as exc:
            speak("Offline speech module requires faster whisper and sounddevice.")
            print(exc)
            sys.exit(1)


if __name__ == "__main__":
    run_voice_loop()
