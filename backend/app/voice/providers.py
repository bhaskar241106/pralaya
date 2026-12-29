"""Mock and adapter implementations for STT, TTS, VAD, and noise reduction."""

import base64

import httpx

from app.config.settings import Settings
from app.core.exceptions import ValidationError
from app.schemas.enums import LanguageCode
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


class MockNoiseProcessor(NoiseProcessorProvider):
    provider_name = "mock-noise-processor"

    async def process(self, audio: AudioPayload) -> NoiseProcessingResult:
        return NoiseProcessingResult(
            cleaned_audio=audio,
            noise_reduced=True,
            estimated_snr_db=14.5,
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
        if len(audio.raw_bytes) < 32:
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
        # Allows deterministic pipeline tests when raw bytes carry UTF-8 simulated speech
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
    """Adapter for Sarvam Saaras STT over HTTPS."""

    provider_name = "sarvam-saaras-stt"

    def __init__(self, api_key: str, base_url: str) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        if not self.api_key:
            raise ValidationError(
                "Sarvam Saaras STT selected, but SARVAM_API_KEY is not configured.",
                error_code="voice_provider_unconfigured",
            )
        lang_code = "te-IN" if language_hint != LanguageCode.ENGLISH else "en-IN"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.base_url}/speech-to-text",
                headers={"api-subscription-key": self.api_key},
                data={"language_code": lang_code, "model": "saaras:v2"},
                files={"file": ("audio.wav", audio.raw_bytes, "audio/wav")},
            )
            resp.raise_for_status()
            data = resp.json()
        transcript = str(data.get("transcript", "")).strip()
        return STTResult(
            transcript=transcript,
            confidence=0.88 if transcript else 0.2,
            detected_language=language_hint,
            provider_name=self.provider_name,
            is_mock=False,
        )


class LocalSTTAdapter(STTProvider):
    """Adapter boundary for local offline Whisper/Faster-Whisper STT."""

    provider_name = "local-offline-stt"

    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        raise NotImplementedError(
            "Local offline STT runtime is an architectural interface stub in Milestone 1."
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
    """Adapter for Sarvam Bulbul TTS over HTTPS."""

    provider_name = "sarvam-bulbul-tts"

    def __init__(self, api_key: str, base_url: str) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    async def synthesize(self, text: str, language: LanguageCode) -> TTSResult:
        if not self.api_key:
            raise ValidationError(
                "Sarvam Bulbul TTS selected, but SARVAM_API_KEY is not configured.",
                error_code="voice_provider_unconfigured",
            )
        target_lang = "te-IN" if language != LanguageCode.ENGLISH else "en-IN"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.base_url}/text-to-speech",
                headers={"api-subscription-key": self.api_key},
                json={
                    "inputs": [text[:500]],
                    "target_language_code": target_lang,
                    "speaker": "meera",
                    "model": "bulbul:v1",
                },
            )
            resp.raise_for_status()
            data = resp.json()
        audios = data.get("audios", [])
        audio_bytes = base64.b64decode(audios[0]) if audios else b""
        return TTSResult(
            audio_bytes=audio_bytes,
            content_type="audio/wav",
            language=language,
            provider_name=self.provider_name,
            is_mock=False,
        )


def build_voice_providers(
    settings: Settings,
) -> tuple[NoiseProcessorProvider, VADProvider, STTProvider, TTSProvider]:
    """Instantiate configured voice pipeline providers behind abstract interfaces."""
    noise_provider: NoiseProcessorProvider = MockNoiseProcessor()
    vad_provider: VADProvider = MockVADProvider()

    if settings.voice_stt_provider == "sarvam":
        stt_provider: STTProvider = SarvamSaarasSTTAdapter(
            settings.sarvam_api_key, settings.sarvam_api_base_url
        )
    elif settings.voice_stt_provider == "local":
        stt_provider = LocalSTTAdapter()
    else:
        stt_provider = MockSTTProvider()

    if settings.voice_tts_provider == "sarvam":
        tts_provider: TTSProvider = SarvamBulbulTTSAdapter(
            settings.sarvam_api_key, settings.sarvam_api_base_url
        )
    else:
        tts_provider = MockTTSProvider()

    return noise_provider, vad_provider, stt_provider, tts_provider
