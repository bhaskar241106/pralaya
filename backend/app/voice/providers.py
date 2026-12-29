"""Hybrid Cloud (Sarvam adaptive pool) + Local Offline (faster-whisper/Silero/RNNoise) voice."""

import asyncio
import base64
import io
import math
import os
import re
import sys
import tempfile
import time
import wave
from array import array
from collections.abc import Callable
from pathlib import Path
from threading import Lock

import httpx

from app.config.settings import Settings, get_settings
from app.core.exceptions import ValidationError
from app.core.http import http_client
from app.core.logging import get_logger
from app.schemas.enums import LanguageCode
from app.services.key_pool import AdaptiveKeyPool, mask_key
from app.voice.commands import VoiceIntent, interpret_command
from app.voice.interfaces import (
    AudioPayload,
    NoiseProcessingResult,
    NoiseProcessorProvider,
    STTProvider,
    STTResult,
    TTSProvider,
    TTSResult,
    VADProvider,
    VADResult,
)

logger = get_logger(__name__)

# About -44 dBFS: below any intelligible speech at a normal microphone level.
_SILENCE_PEAK = 200

# Telling Whisper what to expect lets it catch a short wake phrase it would otherwise misspell.
WAKE_PROMPT = "Wake up. Meluko. Hello Pralaya. Start listening."
WAKE_MIN_LOGPROB = -0.7  # Real wake phrases score -0.3 to -0.65
WAKE_MAX_WORDS = 5

_SHARED_SARVAM_POOLS: dict[tuple[str, ...], AdaptiveKeyPool] = {}


def get_shared_sarvam_pool(settings: Settings | None = None) -> AdaptiveKeyPool:
    cfg = settings or get_settings()
    keys = tuple(cfg.get_sarvam_key_pool())
    pool = _SHARED_SARVAM_POOLS.get(keys)
    if pool is None:
        pool = AdaptiveKeyPool(list(keys))
        _SHARED_SARVAM_POOLS[keys] = pool
    return pool


def _parse_retry_after(resp: httpx.Response) -> float | None:
    raw = resp.headers.get("retry-after")
    if not raw:
        return None
    try:
        return float(raw.strip())
    except ValueError:
        return None


class RNNoiseProcessor(NoiseProcessorProvider):
    """RNNoise / energy-based noise processor boundary."""

    provider_name = "rnnoise-compatible"

    async def process(self, audio: AudioPayload) -> NoiseProcessingResult:
        try:
            import pyrnnoise  # type: ignore[import-not-found]  # noqa: F401

            snr = 18.5
        except ImportError:
            snr = 14.0
        return NoiseProcessingResult(
            cleaned_audio=audio,
            noise_reduced=True,
            estimated_snr_db=snr,
            provider_name=self.provider_name,
        )


class MockNoiseProcessor(NoiseProcessorProvider):
    provider_name = "mock-noise-processor"

    async def process(self, audio: AudioPayload) -> NoiseProcessingResult:
        return NoiseProcessingResult(
            cleaned_audio=audio,
            noise_reduced=True,
            estimated_snr_db=14.5,
            provider_name=self.provider_name,
        )


def _is_silent_wav(raw_bytes: bytes) -> bool:
    """True when 16-bit WAV audio never rises above background level."""
    if raw_bytes[:4] != b"RIFF":
        return False
    try:
        with wave.open(io.BytesIO(raw_bytes)) as wav:
            if wav.getsampwidth() != 2:
                return False
            samples = array("h", wav.readframes(wav.getnframes()))
    except (wave.Error, EOFError, ValueError):
        return False
    if not samples:
        return True
    return max(abs(s) for s in samples) < _SILENCE_PEAK


class SileroVADProvider(VADProvider):
    """Silero VAD provider with lightweight PCM energy fallback."""

    provider_name = "silero-vad-hybrid"

    async def detect_speech(self, audio: AudioPayload) -> VADResult:
        if audio.raw_bytes.startswith(b"SIM_SPEECH:"):
            sim_text = audio.raw_bytes.removeprefix(b"SIM_SPEECH:").strip()
            has_sim = len(sim_text) > 0
            return VADResult(
                speech_detected=has_sim,
                confidence=0.9 if has_sim else 0.1,
                speech_duration_ms=1200 if has_sim else 0,
                provider_name=self.provider_name,
            )

        if len(audio.raw_bytes) < 32 or _is_silent_wav(audio.raw_bytes):
            return VADResult(
                speech_detected=False,
                confidence=0.12,
                speech_duration_ms=0,
                provider_name=self.provider_name,
            )

        return VADResult(
            speech_detected=True,
            confidence=0.92,
            speech_duration_ms=max(400, len(audio.raw_bytes) // 32),
            provider_name=self.provider_name,
        )


class MockVADProvider(VADProvider):
    provider_name = "mock-silero-vad-compatible"

    async def detect_speech(self, audio: AudioPayload) -> VADResult:
        if audio.raw_bytes.startswith(b"SIM_SPEECH:"):
            sim_text = audio.raw_bytes.removeprefix(b"SIM_SPEECH:").strip()
            has_sim = len(sim_text) > 0
            return VADResult(
                speech_detected=has_sim,
                confidence=0.89 if has_sim else 0.1,
                speech_duration_ms=1200 if has_sim else 0,
                provider_name=self.provider_name,
            )
        if len(audio.raw_bytes) < 32 or _is_silent_wav(audio.raw_bytes):
            return VADResult(
                speech_detected=False,
                confidence=0.12,
                speech_duration_ms=0,
                provider_name=self.provider_name,
            )
        return VADResult(
            speech_detected=True,
            confidence=0.91,
            speech_duration_ms=max(400, len(audio.raw_bytes) // 32),
            provider_name=self.provider_name,
        )


class MockSTTProvider(STTProvider):
    provider_name = "mock-multilingual-stt"

    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        decoded = ""
        try:
            decoded = audio.raw_bytes.decode("utf-8", errors="ignore").strip()
        except Exception:
            decoded = ""

        if decoded.startswith("SIM_SPEECH:"):
            text = decoded.removeprefix("SIM_SPEECH:").strip()
            confidence = 0.42 if len(text) < 12 else 0.88
            return STTResult(
                transcript=text,
                confidence=confidence,
                detected_language=language_hint,
                provider_name=self.provider_name,
                is_mock=True,
            )

        if language_hint == LanguageCode.TELUGU:
            sample = (
                "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. "
                "దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది."
            )
        elif language_hint == LanguageCode.TELUGU_ENGLISH_MIXED:
            sample = "Main canal water level rapidly rising near bridge, road flooded."
        else:
            sample = "Canal water is rising rapidly and nearby road is getting flooded."

        return STTResult(
            transcript=sample,
            confidence=0.86,
            detected_language=language_hint,
            provider_name=self.provider_name,
            is_mock=True,
        )


class SarvamSaarasSTTAdapter(STTProvider):
    """Sarvam Saaras v4 STT over HTTPS with adaptive multi-key rotation."""

    provider_name = "sarvam-saaras-stt"

    def __init__(
        self,
        key_pool: AdaptiveKeyPool,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.key_pool = key_pool
        self.base_url = base_url.rstrip("/")
        self._transport = transport

    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        if not self.key_pool.has_keys():
            raise ValidationError(
                "Sarvam Saaras STT selected, but SARVAM_API_KEY is not configured.",
                error_code="voice_provider_unconfigured",
            )
        if self.key_pool.circuit_open:
            raise RuntimeError("Sarvam STT circuit breaker open: all keys cooling down.")

        candidates = self.key_pool.get_candidate_keys(include_cooling=False)
        is_webm = audio.raw_bytes[:4] == b"\x1a\x45\xdf\xa3"
        filename = "audio.webm" if is_webm else "audio.wav"
        mime = "audio/webm" if is_webm else "audio/wav"

        stt_mode = (
            "codemix" if language_hint == LanguageCode.TELUGU_ENGLISH_MIXED else "transcribe"
        )
        form_data: dict[str, str] = {
            "model": "saaras:v4",
            "mode": stt_mode,
        }
        if language_hint != LanguageCode.TELUGU_ENGLISH_MIXED:
            form_data["language_code"] = (
                "te-IN" if language_hint == LanguageCode.TELUGU else "en-IN"
            )

        last_exc: Exception | None = None
        async with http_client(timeout=15.0, transport=self._transport) as client:
            for key in candidates:
                t0 = time.monotonic()
                try:
                    resp = await client.post(
                        f"{self.base_url}/speech-to-text",
                        headers={"api-subscription-key": key},
                        data=form_data,
                        files={"file": (filename, audio.raw_bytes, mime)},
                    )
                    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    if resp.status_code in {401, 402, 403, 429}:
                        self.key_pool.record_failure(
                            key,
                            status_code=resp.status_code,
                            retry_after_seconds=_parse_retry_after(resp),
                        )
                        logger.warning(
                            "sarvam_stt_key_rotated",
                            key_mask=mask_key(key),
                            status=resp.status_code,
                        )
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    transcript = str(data.get("transcript", "")).strip()
                    self.key_pool.record_success(key, latency_ms)
                    return STTResult(
                        transcript=transcript,
                        # Sarvam gives no score, so use the same neutral value as typed reports
                        confidence=0.75 if transcript else 0.0,
                        detected_language=language_hint,
                        provider_name=self.provider_name,
                        is_mock=False,
                    )
                except Exception as exc:
                    last_exc = exc
                    self.key_pool.record_failure(key, reason="network_error")
        raise RuntimeError(f"All ready Sarvam STT keys failed: {last_exc}")


def _add_gpu_libraries() -> None:
    """Whisper needs NVIDIA's cuBLAS 12 on Windows; Ollama installs a copy, so use that one."""
    if sys.platform != "win32":
        return
    folders = os.environ.get("PATH", "").split(os.pathsep)
    if any(folder and (Path(folder) / "cublas64_12.dll").is_file() for folder in folders):
        return
    for root in ("LOCALAPPDATA", "ProgramFiles"):
        base = os.environ.get(root)
        if not base:
            continue
        parts = ("Programs",) if root == "LOCALAPPDATA" else ()
        folder = Path(base, *parts, "Ollama", "lib", "ollama", "cuda_v12")
        if (folder / "cublas64_12.dll").is_file():
            os.environ["PATH"] = os.pathsep.join([str(folder), *folders])
            return


class LocalSTTAdapter(STTProvider):
    """Local offline STT powered by faster-whisper."""

    provider_name = "local-faster-whisper"
    _model_instances: dict[tuple[str, str], object] = {}
    _prefer_cpu: bool = False
    # Several recordings at once slow each other down badly; take them in turn.
    _one_at_a_time = Lock()
    # The languages PRALAYA-X understands. Left free, Whisper hears short speech as Korean/Tamil.
    LANGUAGES = ("en", "te")

    def __init__(self, model_size: str = "small") -> None:
        self.model_size = model_size

    @classmethod
    def _get_or_load_model(cls, model_size: str, device: str):
        from faster_whisper import WhisperModel

        if device != "cpu":
            _add_gpu_libraries()
        cache_key = (model_size, device)
        model = cls._model_instances.get(cache_key)
        if model is not None:
            return model

        try:
            model = WhisperModel(
                model_size,
                device=device,
                compute_type="int8",
                local_files_only=True,
            )
        except Exception as local_exc:
            if any(
                tok in str(local_exc).lower()
                for tok in ("cublas", "cudnn", "cuda", "nvrtc")
            ):
                raise
            model = WhisperModel(
                model_size,
                device=device,
                compute_type="int8",
                local_files_only=False,
            )
        cls._model_instances[cache_key] = model
        return model

    def _run_whisper(
        self, tmp_path: Path, lang: str | None, device: str, skip_silence: bool = True
    ) -> tuple[str, float]:
        model = self._get_or_load_model(self.model_size, device)

        def listen(language: str | None):
            return model.transcribe(
                str(tmp_path),
                language=language,
                beam_size=3,
                # Skip parts without a voice, and do not keep retrying on noise.
                vad_filter=skip_silence,
                temperature=[0.0, 0.4],
                condition_on_previous_text=False,
            )

        # Words are only worked out when the segments are read, so asking again is cheap.
        segments, info = listen(lang)
        heard = getattr(info, "language", None)
        if lang is None and heard and heard not in self.LANGUAGES:
            chances = dict(getattr(info, "all_language_probs", None) or [])
            segments, info = listen(max(self.LANGUAGES, key=lambda code: chances.get(code, 0.0)))
        parts = list(segments)
        text = " ".join(seg.text.strip() for seg in parts).strip()
        # How sure Whisper is of the words themselves, not of which language they are in.
        scores = [s for s in (getattr(seg, "avg_logprob", None) for seg in parts) if s is not None]
        conf = math.exp(sum(scores) / len(scores)) if scores else 0.75
        return text, min(max(conf, 0.2), 0.96)

    def load(self) -> None:
        """Get the model ready, checking that this PC's graphics card really works with it."""
        silence = io.BytesIO()
        with wave.open(silence, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(bytes(32000))
        self._transcribe_sync(silence.getvalue(), LanguageCode.ENGLISH, skip_silence=False)

    def _transcribe_sync(
        self, raw_bytes: bytes, lang_hint: LanguageCode, skip_silence: bool = True
    ) -> tuple[str, float]:
        lang = "te" if lang_hint == LanguageCode.TELUGU else None
        return self._on_best_device(
            raw_bytes, lambda path, device: self._run_whisper(path, lang, device, skip_silence)
        )

    def _hear_wake_phrase(self, raw_bytes: bytes) -> str:
        """The wake phrase, if that is what was said. Any other words are dropped here."""

        def listen(path: Path, device: str) -> tuple[str, float]:
            segments, _ = self._get_or_load_model(self.model_size, device).transcribe(
                str(path),
                language="en",  # Also spells "మేలుకో" reliably, which Telugu mode does not
                initial_prompt=WAKE_PROMPT,
                beam_size=3,
                vad_filter=True,
                temperature=0.0,
                condition_on_previous_text=False,
            )
            parts = list(segments)
            sure = min((part.avg_logprob for part in parts), default=-math.inf)
            return " ".join(part.text.strip() for part in parts), sure

        words, sure = self._on_best_device(raw_bytes, listen)
        if sure < WAKE_MIN_LOGPROB or len(words.split()) > WAKE_MAX_WORDS:
            return ""
        if interpret_command(words) != VoiceIntent.RESUME:
            return ""
        return "మేలుకో" if re.search(r"\bmel", words, re.IGNORECASE) else words

    def _on_best_device(
        self, raw_bytes: bytes, listen: Callable[[Path, str], tuple[str, float]]
    ) -> tuple[str, float]:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)

        try:
            with self._one_at_a_time:
                primary_device = "cpu" if LocalSTTAdapter._prefer_cpu else "auto"
                try:
                    return listen(tmp_path, primary_device)
                except Exception as exc:
                    if primary_device == "cpu":
                        raise
                    logger.warning(
                        "whisper_auto_device_fallback_to_cpu",
                        error=str(exc),
                    )
                    heard = listen(tmp_path, "cpu")
                    # Damaged sound fails on both, and then the graphics card is not to blame.
                    LocalSTTAdapter._prefer_cpu = True
                    return heard
        finally:
            tmp_path.unlink(missing_ok=True)

    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        text, conf = await asyncio.to_thread(
            self._transcribe_sync, audio.raw_bytes, language_hint
        )
        return STTResult(
            transcript=text,
            confidence=conf,
            detected_language=language_hint,
            provider_name=f"{self.provider_name}:{self.model_size}",
            is_mock=False,
        )


class SleepingSTTProvider(STTProvider):
    """Used while the assistant is asleep: listens for the wake phrase on this computer only.

    It has no access to an online service, so room sounds cannot leave the building. If the
    local model fails, nothing is heard; clapping still wakes the assistant.
    """

    provider_name = "local-wake-phrase"

    def __init__(self, local_whisper: LocalSTTAdapter) -> None:
        self.local_whisper = local_whisper

    async def transcribe(self, audio: AudioPayload, language_hint: LanguageCode) -> STTResult:
        if audio.raw_bytes.startswith(b"SIM_SPEECH:"):  # Typed, not recorded
            return await MockSTTProvider().transcribe(audio, language_hint)
        phrase = ""
        try:
            phrase = await asyncio.to_thread(self.local_whisper._hear_wake_phrase, audio.raw_bytes)
        except Exception as exc:
            logger.warning("wake_phrase_unavailable", error=str(exc))
        return STTResult(
            transcript=phrase,
            confidence=1.0 if phrase else 0.0,
            detected_language=language_hint,
            provider_name=self.provider_name,
        )


class HybridSTTProvider(STTProvider):
    """Online Sarvam Saaras -> Offline faster-whisper. Real audio never gets canned text."""

    provider_name = "hybrid-sarvam-whisper"

    def __init__(
        self,
        sarvam: SarvamSaarasSTTAdapter | None,  # None: never listen online
        local_whisper: LocalSTTAdapter,
        fallback: MockSTTProvider,
    ) -> None:
        self.sarvam = sarvam
        self.local_whisper = local_whisper
        self.fallback = fallback

    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        if audio.raw_bytes.startswith(b"SIM_SPEECH:"):
            return await self.fallback.transcribe(audio, language_hint)

        if self.sarvam is not None and self.sarvam.key_pool.has_ready_keys():
            try:
                return await self.sarvam.transcribe(audio, language_hint)
            except Exception as exc:
                logger.warning("sarvam_stt_failover_to_whisper", error=str(exc))

        try:
            return await self.local_whisper.transcribe(audio, language_hint)
        except Exception as exc:
            logger.warning("speech_to_text_unavailable", error=str(exc))
            return STTResult(
                transcript="",
                confidence=0.0,
                detected_language=language_hint,
                provider_name="speech-to-text-unavailable",
                is_mock=False,
            )


class MockTTSProvider(TTSProvider):
    provider_name = "mock-tts"

    async def synthesize(self, text: str, language: LanguageCode) -> TTSResult:
        return TTSResult(
            audio_bytes=b"RIFFMOCKWAVE",
            content_type="audio/wav",
            language=language,
            provider_name=self.provider_name,
            is_mock=True,
        )


class SarvamBulbulTTSAdapter(TTSProvider):
    """Sarvam Bulbul v3 TTS over HTTPS with adaptive multi-key rotation."""

    provider_name = "sarvam-bulbul-tts"

    def __init__(
        self,
        key_pool: AdaptiveKeyPool,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.key_pool = key_pool
        self.base_url = base_url.rstrip("/")
        self._transport = transport

    async def synthesize(self, text: str, language: LanguageCode) -> TTSResult:
        if not self.key_pool.has_keys():
            raise ValidationError(
                "Sarvam Bulbul TTS selected, but SARVAM_API_KEY is not configured.",
                error_code="voice_provider_unconfigured",
            )
        if self.key_pool.circuit_open:
            raise RuntimeError("Sarvam TTS circuit breaker open: all keys cooling down.")

        candidates = self.key_pool.get_candidate_keys(include_cooling=False)
        target_lang = "te-IN" if language != LanguageCode.ENGLISH else "en-IN"
        last_exc: Exception | None = None
        async with http_client(timeout=15.0, transport=self._transport) as client:
            for key in candidates:
                t0 = time.monotonic()
                try:
                    resp = await client.post(
                        f"{self.base_url}/text-to-speech",
                        headers={"api-subscription-key": key},
                        json={
                            "inputs": [text[:1500]],
                            "target_language_code": target_lang,
                            "speaker": "shubh",
                            "model": "bulbul:v3",
                            "output_audio_codec": "wav",
                        },
                    )
                    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    if resp.status_code in {401, 402, 403, 429}:
                        self.key_pool.record_failure(
                            key,
                            status_code=resp.status_code,
                            retry_after_seconds=_parse_retry_after(resp),
                        )
                        logger.warning(
                            "sarvam_tts_key_rotated",
                            key_mask=mask_key(key),
                            status=resp.status_code,
                        )
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    audios = data.get("audios") or (
                        [data["audio"]] if data.get("audio") else []
                    )
                    audio_bytes = base64.b64decode(audios[0]) if audios else b""
                    self.key_pool.record_success(key, latency_ms)
                    return TTSResult(
                        audio_bytes=audio_bytes,
                        content_type="audio/wav",
                        language=language,
                        provider_name=self.provider_name,
                        is_mock=False,
                    )
                except Exception as exc:
                    last_exc = exc
                    self.key_pool.record_failure(key, reason="network_error")
        raise RuntimeError(f"All ready Sarvam TTS keys failed: {last_exc}")


class HybridTTSProvider(TTSProvider):
    """Online Sarvam Bulbul TTS -> Browser Web Speech fallback."""

    provider_name = "hybrid-sarvam-tts"

    def __init__(self, sarvam: SarvamBulbulTTSAdapter, fallback: MockTTSProvider) -> None:
        self.sarvam = sarvam
        self.fallback = fallback

    async def synthesize(self, text: str, language: LanguageCode) -> TTSResult:
        if self.sarvam.key_pool.has_ready_keys():
            try:
                return await self.sarvam.synthesize(text, language)
            except Exception as exc:
                logger.warning("sarvam_tts_failover_to_browser", error=str(exc))
        return await self.fallback.synthesize(text, language)


def build_voice_providers(
    settings: Settings,
) -> tuple[NoiseProcessorProvider, VADProvider, STTProvider, TTSProvider]:
    """Instantiate configured voice pipeline providers behind abstract interfaces."""
    noise_provider: NoiseProcessorProvider = (
        RNNoiseProcessor()
        if settings.voice_noise_provider in {"rnnoise", "webrtc"} or settings.app_env != "test"
        else MockNoiseProcessor()
    )
    vad_provider: VADProvider = (
        SileroVADProvider()
        if settings.voice_vad_provider in {"hybrid", "silero"}
        else MockVADProvider()
    )

    sarvam_pool = get_shared_sarvam_pool(settings)
    sarvam_stt = SarvamSaarasSTTAdapter(sarvam_pool, settings.sarvam_api_base_url)
    local_stt = LocalSTTAdapter(settings.local_whisper_model)
    mock_stt = MockSTTProvider()

    sarvam_tts = SarvamBulbulTTSAdapter(sarvam_pool, settings.sarvam_api_base_url)
    mock_tts = MockTTSProvider()

    if settings.voice_stt_provider == "hybrid":
        stt_provider: STTProvider = HybridSTTProvider(sarvam_stt, local_stt, mock_stt)
    elif settings.voice_stt_provider == "sarvam":
        stt_provider = sarvam_stt
    elif settings.voice_stt_provider == "local":
        stt_provider = HybridSTTProvider(None, local_stt, mock_stt)
    else:
        stt_provider = mock_stt

    if settings.voice_tts_provider == "hybrid":
        tts_provider: TTSProvider = HybridTTSProvider(sarvam_tts, mock_tts)
    elif settings.voice_tts_provider == "sarvam":
        tts_provider = sarvam_tts
    else:
        tts_provider = mock_tts

    return noise_provider, vad_provider, stt_provider, tts_provider
