"""Configurable voice-to-incident processing pipeline."""

import base64
import binascii
import re

from app.config.settings import Settings, get_settings
from app.core.exceptions import ValidationError
from app.schemas.api import VoicePipelineResult, VoiceProcessRequest
from app.schemas.enums import (
    HazardType,
    IncidentSource,
    IncidentStatus,
    InformationTier,
    LanguageCode,
    SeverityLevel,
)
from app.schemas.incident import Incident
from app.security.sanitization import sanitize_untrusted_text
from app.voice.interfaces import (
    AudioPayload,
    NoiseProcessorProvider,
    STTProvider,
    VADProvider,
)
from app.voice.providers import build_voice_providers

TELUGU_SCRIPT_RE = re.compile(r"[\u0C00-\u0C7F]")
ASCII_WORD_RE = re.compile(r"[A-Za-z]{2,}")


def identify_language(
    transcript: str, fallback: LanguageCode = LanguageCode.TELUGU
) -> LanguageCode:
    """Identify Telugu, English, or Telugu-English mixed speech from transcript text."""
    has_telugu = bool(TELUGU_SCRIPT_RE.search(transcript))
    has_english = bool(ASCII_WORD_RE.search(transcript))
    if has_telugu and has_english:
        return LanguageCode.TELUGU_ENGLISH_MIXED
    if has_telugu:
        return LanguageCode.TELUGU
    if has_english:
        return LanguageCode.ENGLISH
    return fallback


def extract_incident_fields(transcript: str) -> tuple[HazardType, SeverityLevel]:
    """Deterministic baseline hazard & severity classifier for voice transcripts."""
    lowered = transcript.lower()
    is_flood = any(
        kw in lowered
        for kw in ("కాలువ", "నీరు", "వరద", "flood", "canal", "water", "overflow", "bridge")
    )
    is_road = any(kw in lowered for kw in ("రోడ్డు", "road", "bridge", "వంతెన", "blocked"))
    is_urgent = any(
        kw in lowered
        for kw in ("వేగంగా", "rapidly", "rising", "trapped", "hospital", "ambulance", "పెరుగుతోంది")
    )

    if is_flood and is_road:
        hazard = HazardType.MULTI_HAZARD
    elif is_flood:
        hazard = HazardType.FLOOD
    elif is_road:
        hazard = HazardType.ROAD_DISRUPTION
    else:
        hazard = HazardType.OTHER

    severity = SeverityLevel.HIGH if is_urgent else SeverityLevel.MODERATE
    return hazard, severity


class VoicePipeline:
    """Orchestrates Audio Validation -> Noise -> VAD -> STT -> Transcript -> Incident."""

    LOW_CONFIDENCE_THRESHOLD = 0.65

    def __init__(
        self,
        noise_processor: NoiseProcessorProvider,
        vad_provider: VADProvider,
        stt_provider: STTProvider,
        settings: Settings | None = None,
    ) -> None:
        self.noise_processor = noise_processor
        self.vad_provider = vad_provider
        self.stt_provider = stt_provider
        self.settings = settings or get_settings()

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "VoicePipeline":
        cfg = settings or get_settings()
        noise_p, vad_p, stt_p, _ = build_voice_providers(cfg)
        return cls(noise_p, vad_p, stt_p, settings=cfg)

    def _validate_audio_input(self, request: VoiceProcessRequest) -> AudioPayload:
        if request.audio_base64 is not None:
            if not request.audio_base64.strip():
                raise ValidationError("Audio payload cannot be empty.")
            try:
                raw_bytes = base64.b64decode(request.audio_base64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValidationError("Invalid base64 audio payload.") from exc
            if len(raw_bytes) == 0:
                raise ValidationError("Decoded audio payload is empty.")
            return AudioPayload(raw_bytes=raw_bytes)

        if request.sample_transcript is not None:
            text = request.sample_transcript.strip()
            if not text:
                raise ValidationError("Sample transcript cannot be empty.")
            raw_bytes = f"SIM_SPEECH:{text}".encode()
            return AudioPayload(raw_bytes=raw_bytes)

        raise ValidationError("Either audio_base64 or sample_transcript must be provided.")

    async def process(
        self,
        request: VoiceProcessRequest,
        *,
        actor_id: str | None = None,
    ) -> VoicePipelineResult:
        audio = self._validate_audio_input(request)
        noise_result = await self.noise_processor.process(audio)
        vad_result = await self.vad_provider.detect_speech(noise_result.cleaned_audio)

        # Retention requires BOTH system policy and explicit user consent.
        audio_retained = bool(
            self.settings.audio_retention_enabled and request.consent_to_retain_audio
        )

        providers_used = {
            "noise": noise_result.provider_name,
            "vad": vad_result.provider_name,
            "stt": self.stt_provider.provider_name,
        }

        if not vad_result.speech_detected:
            return VoicePipelineResult(
                status="no_speech_detected",
                speech_detected=False,
                vad_confidence=vad_result.confidence,
                stt_confidence=0.0,
                detected_language=request.language_hint,
                transcript="",
                low_confidence_warning=True,
                audio_retained=audio_retained,
                providers_used=providers_used,
                extracted_incident=None,
            )

        stt_result = await self.stt_provider.transcribe(
            noise_result.cleaned_audio, request.language_hint
        )
        cleaned_transcript, _ = sanitize_untrusted_text(stt_result.transcript)

        if len(cleaned_transcript) < 5:
            return VoicePipelineResult(
                status="invalid_or_empty_transcript",
                speech_detected=True,
                vad_confidence=vad_result.confidence,
                stt_confidence=stt_result.confidence,
                detected_language=stt_result.detected_language,
                transcript=cleaned_transcript,
                low_confidence_warning=True,
                audio_retained=audio_retained,
                providers_used=providers_used,
                extracted_incident=None,
            )

        detected_lang = identify_language(cleaned_transcript, fallback=stt_result.detected_language)
        low_conf = stt_result.confidence < self.LOW_CONFIDENCE_THRESHOLD
        hazard_type, severity = extract_incident_fields(cleaned_transcript)

        incident = Incident(
            hazard_type=hazard_type,
            description=cleaned_transcript,
            reported_location=request.reported_location,
            coordinates=request.coordinates,
            language=detected_lang,
            source=IncidentSource.CITIZEN_VOICE,
            severity=severity,
            confidence=stt_result.confidence,
            affected_people=0,
            status=IncidentStatus.REPORTED,
            information_tier=InformationTier.CITIZEN_REPORTED,
            created_by=actor_id,
        )

        return VoicePipelineResult(
            status="low_confidence_extracted" if low_conf else "incident_extracted",
            speech_detected=True,
            vad_confidence=vad_result.confidence,
            stt_confidence=stt_result.confidence,
            detected_language=detected_lang,
            transcript=cleaned_transcript,
            low_confidence_warning=low_conf,
            audio_retained=audio_retained,
            providers_used=providers_used,
            extracted_incident=incident,
        )
