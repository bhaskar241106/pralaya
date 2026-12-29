"""PRALAYA-X Standalone Desktop Voice-Only Agent.

Zero-keyboard hands-free disaster intelligence agent for Windows, macOS, and Linux.
Automatically resolves live device/GeoIP coordinates, listens via microphone VAD,
transcribes Telugu/English/Tenglish speech (Sarvam Saaras online or faster-whisper
offline), executes the 12-Capability Swarm via the PRALAYA-X server (or falls back
offline to local Ollama qwen3:8b), and speaks actionable briefings back hands-free.
"""

from __future__ import annotations

import argparse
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


def speak(text: str, *, quiet: bool = False) -> None:
    """Speak response hands-free using Windows SAPI / macOS say / espeak."""
    print(f"\n[PRALAYA-X VOICE]: {text}\n")
    if quiet:
        return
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
    with urllib.request.urlopen(req, timeout=35) as resp:
        return json.loads(resp.read().decode("utf-8"))


def detect_live_coordinates(server_url: str) -> tuple[float, float, str]:
    """Detect real-time latitude/longitude from Windows Location Service or live GeoIP."""
    if platform.system() == "Windows":
        try:
            ps_cmd = (
                "Add-Type -AssemblyName System.Device; "
                "$w = New-Object System.Device.Location.GeoCoordinateWatcher; "
                "$w.TryStart($false, [TimeSpan]::FromMilliseconds(1800)) | Out-Null; "
                "$c = $w.Position.Location; "
                "if (-not $c.IsUnknown) { Write-Output ($c.Latitude.ToString() + ',' + $c.Longitude.ToString()) }"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=4,
            )
            line = res.stdout.strip()
            if "," in line:
                lat_s, lon_s = line.split(",", 1)
                return float(lat_s), float(lon_s), "Windows Live Location"
        except Exception:
            pass

    try:
        pub = http_json(f"{server_url}/api/v1/feeds/public")
        sec = pub.get("sector", {})
        if "latitude" in sec and "longitude" in sec:
            return float(sec["latitude"]), float(sec["longitude"]), str(sec.get("label", "Live Sector"))
    except Exception:
        pass

    return 16.5062, 80.6480, "Offline Last-Known Sector"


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
    block_size = int(SAMPLE_RATE * 0.1)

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


def dispatch_voice_report(
    *,
    server_url: str,
    token: str | None,
    coords: tuple[float, float, str],
    audio_bytes: bytes | None = None,
    transcript: str | None = None,
    quiet: bool = False,
) -> dict | None:
    """Submit speech or transcript to live swarm and return result."""
    lat, lon, loc_label = coords
    payload: dict = {
        "reported_location": loc_label,
        "coordinates": {"latitude": lat, "longitude": lon, "district": loc_label},
        "language_hint": DEFAULT_LANG,
        "consent_to_retain_audio": False,
    }
    if audio_bytes is not None:
        payload["audio_base64"] = base64.b64encode(audio_bytes).decode("ascii")
    elif transcript is not None:
        payload["sample_transcript"] = transcript

    if token:
        wf = http_json(f"{server_url}/api/v1/voice/auto-workflow", payload=payload, token=token)
        briefing = wf.get("intelligence", {}).get(
            "spoken_briefing_text", "Incident analyzed and queued for human approval."
        )
        resolved_loc = wf.get("incident", {}).get("reported_location", loc_label)
        print(f"[RESOLVED LOCATION]: {resolved_loc}")
        print(
            f"[INCIDENT]: {wf['incident']['incident_id']} · {wf['incident']['hazard_type']} · {wf['incident']['severity']}"
        )
        speak(briefing, quiet=quiet)
        return wf
    return None


def run_voice_loop(test_phrase: str | None = None, quiet: bool = False) -> None:
    print("=" * 60)
    print("  PRALAYA-X STANDALONE VOICE AGENT (ZERO-KEYBOARD MODE)")
    print("=" * 60)

    lat, lon, loc_label = detect_live_coordinates(DEFAULT_SERVER)
    print(f"[LIVE LOCATION]: {loc_label} ({lat:.4f}, {lon:.4f})")

    token: str | None = None
    try:
        auth = http_json(
            f"{DEFAULT_SERVER}/api/v1/auth/login",
            payload={"username": DEFAULT_USER, "password": DEFAULT_PASS},
        )
        token = auth.get("access_token")
        speak(
            f"PRALAYA X voice agent online at {loc_label}. Ready for hazard reports.",
            quiet=quiet,
        )
    except Exception:
        speak("PRALAYA X server unreachable. Switching to offline local voice mode.", quiet=quiet)

    if test_phrase:
        if token:
            dispatch_voice_report(
                server_url=DEFAULT_SERVER,
                token=token,
                coords=(lat, lon, loc_label),
                transcript=test_phrase,
                quiet=quiet,
            )
        else:
            speak(offline_ollama_fallback(test_phrase), quiet=quiet)
        return

    last_pending_approval_id: str | None = None

    while True:
        wav_bytes = record_utterance_vad()
        if wav_bytes is None:
            time.sleep(0.2)
            continue

        if token:
            try:
                wf = dispatch_voice_report(
                    server_url=DEFAULT_SERVER,
                    token=token,
                    coords=(lat, lon, loc_label),
                    audio_bytes=wav_bytes,
                    quiet=quiet,
                )
                if wf:
                    transcript = wf["incident"]["description"].lower()
                    if any(w in transcript for w in ("quit", "exit", "stop agent")):
                        speak("PRALAYA X voice agent shutting down.", quiet=quiet)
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
                        speak("Action approved by voice command and logged to audit trail.", quiet=quiet)
                continue
            except Exception as exc:
                print(f"[Server fallback]: {exc}")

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
                    speak("Shutting down offline voice agent.", quiet=quiet)
                    break
                speak(offline_ollama_fallback(text), quiet=quiet)
        except Exception as exc:
            speak("Offline speech module requires faster whisper and sounddevice.", quiet=quiet)
            print(exc)
            sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PRALAYA-X Desktop Voice Agent")
    parser.add_argument("--test-once", type=str, help="Run a single spoken-phrase verification pass and exit")
    parser.add_argument("--no-tts", action="store_true", help="Print voice output without blocking on desktop speaker")
    args = parser.parse_args()
    run_voice_loop(test_phrase=args.test_once, quiet=args.no_tts)
