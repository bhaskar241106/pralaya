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
import collections
import io
import json
import math
import os
import platform
import queue
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

DEFAULT_SERVER = os.getenv("PRALAYA_SERVER_URL", "http://127.0.0.1:8010").rstrip("/")
DEFAULT_OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_USER = os.getenv("PRALAYA_USERNAME", "collector.ntr")
DEFAULT_PASS = os.getenv("PRALAYA_PASSWORD", "PralayaDev!2026")
try:
    _timeout_val = float(os.getenv("PRALAYA_HTTP_TIMEOUT", "60"))
    DEFAULT_HTTP_TIMEOUT = max(5.0, _timeout_val) if math.isfinite(_timeout_val) else 60.0
except ValueError:
    DEFAULT_HTTP_TIMEOUT = 60.0
SAMPLE_RATE = 16000
IDLE_SECONDS = 30.0  # return this often while nobody speaks, to resend saved reports
OFFLINE_DIR = Path(__file__).resolve().parent / "offline_reports"


def _configure_console_encoding() -> None:
    """Prevent UnicodeEncodeError on legacy Windows cp1252/cp437 consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="replace")
            except Exception:
                pass


def speak(text: str, *, quiet: bool = False) -> None:
    """Speak response hands-free using Windows SAPI / macOS say / espeak."""
    print(f"\n[PRALAYA-X VOICE]: {text}\n")
    if quiet:
        return
    clean = " ".join(text.splitlines()).strip()
    if not clean:
        return
    system = platform.system()
    try:
        if system == "Windows":
            # Passed as an environment variable so spoken text can never run as a command.
            cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Speak($env:PRALAYA_SAY)"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=45,
                env={**os.environ, "PRALAYA_SAY": clean},
            )
        elif system == "Darwin":
            subprocess.run(["say", clean], check=False, timeout=45)
        else:
            subprocess.run(["espeak", clean], check=False, timeout=45)
    except Exception:
        pass


def http_json(
    url: str,
    payload: dict | None = None,
    token: str | None = None,
    timeout: float | None = None,
) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload, allow_nan=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers)
    effective_timeout = DEFAULT_HTTP_TIMEOUT if timeout is None else timeout
    with urllib.request.urlopen(req, timeout=effective_timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# (latitude, longitude, label, accuracy in metres). Latitude is None when unknown.
Position = tuple[float | None, float | None, str, float | None]
GEOIP_ACCURACY_M = 50000.0
UNKNOWN_POSITION: Position = (None, None, "Desktop Voice Terminal", None)


def detect_live_coordinates(server_url: str) -> Position:
    """Detect real-time latitude/longitude from Windows Location Service or live GeoIP."""
    if platform.system() == "Windows":
        try:
            ps_cmd = (
                "Add-Type -AssemblyName System.Device; "
                "$w = New-Object System.Device.Location.GeoCoordinateWatcher; "
                "$w.TryStart($false, [TimeSpan]::FromMilliseconds(1800)) | Out-Null; "
                "$c = $w.Position.Location; "
                "if (-not $c.IsUnknown) { "
                "$inv = [System.Globalization.CultureInfo]::InvariantCulture; "
                "Write-Output ($c.Latitude.ToString($inv) + ',' + $c.Longitude.ToString($inv) "
                "+ ',' + $c.HorizontalAccuracy.ToString($inv)) "
                "}"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=4,
            )
            line = res.stdout.strip()
            if "," in line:
                lat, lon, accuracy = (float(part) for part in line.split(","))
                if not math.isfinite(accuracy):
                    accuracy = GEOIP_ACCURACY_M
                if math.isfinite(lat) and math.isfinite(lon):
                    return lat, lon, "Desktop Voice Terminal", min(accuracy, 100000.0)
        except Exception:
            pass

    try:
        pub = http_json(f"{server_url}/api/v1/feeds/public", timeout=8)
        sec = pub.get("sector", {})
        if sec.get("source") == "live-geoip":
            lat, lon = float(sec["latitude"]), float(sec["longitude"])
            if math.isfinite(lat) and math.isfinite(lon):
                return lat, lon, str(sec.get("label", "Live Sector")), GEOIP_ACCURACY_M
    except Exception:
        pass

    return UNKNOWN_POSITION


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
    pre_roll: collections.deque = collections.deque(maxlen=4)
    speech_started = False
    silent_blocks = 0
    waited = 0
    max_wait = int(IDLE_SECONDS / 0.1)
    max_silent = int(silence_seconds / 0.1)
    max_blocks = int(max_seconds / 0.1)

    try:
        with sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=block_size, callback=callback
        ):
            # Waiting for speech does not use up the time allowed for speaking.
            while len(chunks) < max_blocks:
                try:
                    chunk = audio_q.get(timeout=2.0)
                except queue.Empty:
                    break
                rms = float(np.sqrt(np.mean(np.square(chunk))))
                if rms >= silence_threshold:
                    if not speech_started:
                        chunks.extend(pre_roll)
                    speech_started = True
                    silent_blocks = 0
                    chunks.append(chunk)
                elif speech_started:
                    silent_blocks += 1
                    chunks.append(chunk)
                    if silent_blocks >= max_silent:
                        break
                else:
                    pre_roll.append(chunk)
                    waited += 1
                    if waited >= max_wait:
                        return None
    except Exception as exc:
        print(f"[Audio input unavailable]: {exc}")
        time.sleep(3)
        return None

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


def offline_ollama_fallback(transcript: str, *, quiet: bool | None = None) -> str:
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
            timeout=DEFAULT_HTTP_TIMEOUT,
        )
        advice = str(res.get("response", "")).strip() or "No offline advice is available."
    except Exception:
        advice = "No offline advice is available."
    if quiet is not None:
        speak(advice, quiet=quiet)
    return advice


class AssistantClient:
    """Sends each utterance to the shared assistant and carries the conversation forward."""

    def __init__(self, coords: Position, *, quiet: bool = False) -> None:
        self.coords = coords
        self.quiet = quiet
        self.token: str | None = None
        self.context: dict = {}

    def login(self) -> None:
        auth = http_json(
            f"{DEFAULT_SERVER}/api/v1/auth/login",
            payload={"username": DEFAULT_USER, "password": DEFAULT_PASS},
            timeout=12,
        )
        self.token = auth["access_token"]

    def _post(self, path: str, payload: dict, timeout: float) -> dict:
        if self.token is None:
            self.login()
        url = f"{DEFAULT_SERVER}/api/v1{path}"
        try:
            return http_json(url, payload=payload, token=self.token, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code != 401:
                raise
            self.login()  # The session expired: sign in again without anyone's help.
            return http_json(url, payload=payload, token=self.token, timeout=timeout)

    def send(
        self,
        *,
        audio: bytes | None = None,
        transcript: str | None = None,
        location: Position | None = None,
        from_offline_queue: bool = False,
    ) -> dict:
        lat, lon, label, accuracy = location or self.coords
        payload: dict = {
            "reported_location": label,
            "coordinates": (
                None
                if lat is None or lon is None
                else {"latitude": lat, "longitude": lon, "accuracy_meters": accuracy}
            ),
            "context": {} if from_offline_queue else self.context,
            "from_offline_queue": from_offline_queue,
            "device_speaks_telugu": False,
        }
        if audio is not None:
            payload["audio_base64"] = base64.b64encode(audio).decode("ascii")
        else:
            payload["transcript"] = transcript
        reply = self._post("/voice/assistant", payload, max(120.0, DEFAULT_HTTP_TIMEOUT))
        if not from_offline_queue:
            self.context = reply["context"]
        return reply

    def say(self, text: str, language: str = "en-IN") -> None:
        """Use the server's voice (it speaks Telugu); fall back to the computer's own."""
        if not text:
            return
        if not self.quiet and self.token and platform.system() == "Windows":
            try:
                tts = self._post("/voice/synthesize", {"text": text, "language": language}, 30)
                if not tts["is_mock"]:
                    import winsound

                    print(f"\n[PRALAYA-X VOICE]: {text}\n")
                    winsound.PlaySound(base64.b64decode(tts["audio_base64"]), winsound.SND_MEMORY)
                    return
            except Exception:
                pass
        speak(text, quiet=self.quiet)

    def save_offline(self, audio: bytes) -> bool:
        try:
            OFFLINE_DIR.mkdir(exist_ok=True)
            name = OFFLINE_DIR / str(time.time_ns())
            name.with_suffix(".json").write_text(json.dumps(self.coords), encoding="utf-8")
            name.with_suffix(".wav").write_bytes(audio)
            return True
        except OSError as exc:
            print(f"[Could not save report]: {exc}")
            return False

    def resend_offline(self) -> None:
        """Send reports saved while the server was unreachable, oldest first."""
        if not OFFLINE_DIR.is_dir():
            return
        sent = 0
        for wav in sorted(OFFLINE_DIR.glob("*.wav")):
            place = wav.with_suffix(".json")
            try:
                meta = json.loads(place.read_text(encoding="utf-8"))
                lat, lon, label, accuracy = meta if len(meta) == 4 else (*meta, None)
                if lat is None or lon is None:
                    # Recorded before the position was known: use where this computer is now.
                    lat, lon, label, accuracy = self.coords
                else:
                    lat, lon = float(lat), float(lon)
                if lat is not None and not (math.isfinite(lat) and math.isfinite(lon)):
                    raise ValueError("Non-finite coordinates in offline report metadata")
                audio_bytes = wav.read_bytes()
            except (FileNotFoundError, json.JSONDecodeError, ValueError, TypeError, OSError) as exc:
                print(f"[Skipping corrupt offline report {wav.name}]: {exc}")
                for broken in (wav, place):
                    if broken.exists():
                        try:
                            broken.replace(broken.with_suffix(broken.suffix + ".corrupt"))
                        except OSError:
                            pass
                continue
            try:
                reply = self.send(
                    audio=audio_bytes,
                    location=(lat, lon, str(label), accuracy),
                    from_offline_queue=True,
                )
            except Exception as exc:
                if is_offline_error(exc):
                    print(f"[Saved reports not sent yet]: {exc}")
                    break
                print(f"[Skipping failed offline report {wav.name}]: {exc}")
                continue
            sent += int(bool(reply.get("report_recorded")))
            wav.unlink(missing_ok=True)
            place.unlink(missing_ok=True)
        if sent:
            self.say(f"Connection is back. {sent} saved reports were sent.")


def is_offline_error(exc: Exception) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 502
    return isinstance(exc, OSError)


def _is_cuda_runtime_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("cuda", "cublas", "cudnn", "gpu", "dll")) or isinstance(
        exc, RuntimeError
    )


def transcribe_offline(wav_bytes: bytes, cache: dict) -> str:
    """Local speech-to-text; returns nothing if the module or its model is missing."""
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        print(f"[Offline speech unavailable]: {exc}")
        return ""

    device = cache.get("device", "auto")
    try:
        if "model" not in cache:
            try:
                cache["model"] = WhisperModel("small", device=device, compute_type="int8")
            except Exception as exc:
                if device == "cpu" or not _is_cuda_runtime_error(exc):
                    raise
                print(f"[Offline STT CUDA unavailable, falling back to CPU]: {exc}")
                cache["device"] = "cpu"
                cache["model"] = WhisperModel("small", device="cpu", compute_type="int8")

        try:
            segments, _ = cache["model"].transcribe(io.BytesIO(wav_bytes), beam_size=2)
            return " ".join(s.text.strip() for s in segments).strip()
        except Exception as exc:
            if cache.get("device", "auto") == "cpu" or not _is_cuda_runtime_error(exc):
                raise
            print(f"[Offline STT CUDA failed during inference, switching to CPU]: {exc}")
            cache["device"] = "cpu"
            cache["model"] = WhisperModel("small", device="cpu", compute_type="int8")
            segments, _ = cache["model"].transcribe(io.BytesIO(wav_bytes), beam_size=2)
            return " ".join(s.text.strip() for s in segments).strip()
    except Exception as exc:
        print(f"[Offline speech unavailable]: {exc}")
        return ""


def run_voice_loop(test_phrase: str | None = None, quiet: bool = False) -> None:
    _configure_console_encoding()
    print("=" * 60)
    print("  PRALAYA-X STANDALONE VOICE AGENT (ZERO-KEYBOARD MODE)")
    print("=" * 60)

    coords = detect_live_coordinates(DEFAULT_SERVER)
    if coords[0] is None:
        print("[LOCATION UNKNOWN]: name the town when you report a hazard.")
    else:
        print(f"[LIVE LOCATION]: {coords[2]} ({coords[0]:.4f}, {coords[1]:.4f})")
    client = AssistantClient(coords, quiet=quiet)

    if test_phrase:
        try:
            reply = client.send(transcript=test_phrase)
        except Exception as exc:
            if is_offline_error(exc):
                print("PRALAYA X server unreachable. Switching to offline local voice mode.")
                offline_ollama_fallback(test_phrase, quiet=quiet)
                return
            raise
        print(f"[RESOLVED LOCATION]: {reply.get('incident_location') or coords[2]}")
        print(f"[INTENT]: {reply['intent']} | [INCIDENT]: {reply['incident_id']}")
        client.say(reply["speech"], reply["speech_language"])
        return

    try:
        client.login()
        client.say("PRALAYA X is listening. Describe a hazard, or say help.")
    except Exception as exc:
        print(f"[Server unreachable]: {exc}")
        client.say("The server is unreachable. I will save reports and send them later.")

    whisper_cache: dict = {}
    while True:
        # The microphone is closed while speaking, so the agent never hears itself.
        wav_bytes = record_utterance_vad()
        if wav_bytes is None:
            client.resend_offline()
            time.sleep(0.2)
            continue
        try:
            reply = client.send(audio=wav_bytes)
        except Exception as exc:
            print(f"[Server error]: {exc}")
            if client.context.get("paused"):
                continue
            if not is_offline_error(exc):
                client.say("Sorry, that did not work. Please say it again.")
                continue
            text = transcribe_offline(wav_bytes, whisper_cache)
            if text.lower().strip(" .!") in {"exit", "quit", "stop agent", "goodbye"}:
                client.say("Goodbye.")
                return
            if not client.save_offline(wav_bytes):
                client.say("Warning. The report could not be saved on this computer.")
                continue
            client.say("No connection. Your report is saved and will be sent automatically.")
            if text:
                client.say(offline_ollama_fallback(text))
            continue

        if reply["transcript"]:
            print(f"[YOU SAID]: {reply['transcript']}")
        client.say(reply["speech"], reply["speech_language"])
        if reply["control"] == "exit":
            return
        client.resend_offline()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PRALAYA-X Desktop Voice Agent")
    parser.add_argument("--test-once", type=str, help="Send one phrase as text, print the reply, and exit")
    parser.add_argument("--no-tts", action="store_true", help="Print replies without speaking them")
    args = parser.parse_args()
    run_voice_loop(test_phrase=args.test_once, quiet=args.no_tts)
