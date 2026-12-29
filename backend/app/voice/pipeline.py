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
from app.voice.commands import VoiceIntent, interpret_command
from app.voice.interfaces import (
    AudioPayload,
    NoiseProcessorProvider,
    STTProvider,
    VADProvider,
)
from app.voice.providers import (
    LocalSTTAdapter,
    SleepingSTTProvider,
    build_voice_providers,
)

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


_HAZARD_KEYWORDS: tuple[tuple[HazardType, str, tuple[str, ...]], ...] = (
    (HazardType.CYCLONE, r"cyclone\w*|storm|gale|strong winds?", ("తుఫాను", "సైక్లోన్", "ఈదురు గాలు")),
    (HazardType.COASTAL_SURGE, r"surge|tsunami|high tide|sea water", ("ఉప్పెన", "సముద్ర")),
    (HazardType.LANDSLIDE, r"landslides?|mudslides?|rock ?fall", ("కొండచరియ", "ల్యాండ్‌స్లైడ్")),
    (
        HazardType.FLOOD,
        r"flood\w*|canal|water|overflow\w*|submerged|inundat\w*",
        ("కాలువ", "నీరు", "వరద", "ఫ్లడ్"),
    ),
    (
        HazardType.POWER_OUTAGE,
        r"power|transformer|substation|electric\w*|feeder",
        ("విద్యుత్", "కరెంట్", "ట్రాన్స్‌ఫార్మర్", "ట్రాన్స్ఫార్మర్"),
    ),
    (
        HazardType.ROAD_DISRUPTION,
        r"roads?|bridges?|blocked|highway",
        ("రోడ్డు", "వంతెన", "రోడ్", "బ్రిడ్జ్"),
    ),
    (
        HazardType.PUBLIC_SAFETY,
        r"fire|sos|trapped|stranded|injur\w*|collaps\w*|buried|rescue|accident|gas leak",
        ("మంటలు", "చిక్కుకు", "గాయ", "కూలి", "ప్రమాదం"),
    ),
)
_URGENT_EN = (
    r"rapidly|rising|trapped|stranded|buried|hospital|ambulance|injur\w*|drown\w*|collaps\w*|"
    r"fire|sos|emergency|immediately|spark\w*"
)
_URGENT_TE = (
    "వేగంగా", "పెరుగుతోంది", "చిక్కుకు", "గాయ", "ఆసుపత్రి", "అంబులెన్స్", "అత్యవసర", "మంటలు",
)


def extract_incident_fields(transcript: str) -> tuple[HazardType, SeverityLevel]:
    """Deterministic baseline hazard & severity classifier for voice transcripts."""
    lowered = transcript.lower()
    found = [
        hazard
        for hazard, english, telugu in _HAZARD_KEYWORDS
        if re.search(rf"\b(?:{english})\b", lowered) or any(word in lowered for word in telugu)
    ]
    # Rescue needs raise urgency; they do not turn a single hazard into a compound one.
    physical = [h for h in found if h != HazardType.PUBLIC_SAFETY]
    if len(physical) >= 2:
        hazard = HazardType.MULTI_HAZARD
    elif found:
        hazard = found[0]
    else:
        hazard = HazardType.OTHER

    is_urgent = bool(re.search(rf"\b(?:{_URGENT_EN})\b", lowered)) or any(
        word in lowered for word in _URGENT_TE
    )
    return hazard, SeverityLevel.HIGH if is_urgent else SeverityLevel.MODERATE


class VoicePipeline:
    """Orchestrates Audio Validation -> Noise -> VAD -> STT -> Transcript -> Incident."""

    LOW_CONFIDENCE_THRESHOLD = 0.45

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
    def from_settings(
        cls, settings: Settings | None = None, *, asleep: bool = False
    ) -> "VoicePipeline":
        cfg = settings or get_settings()
        noise_p, vad_p, stt_p, _ = build_voice_providers(cfg)
        if asleep:
            stt_p = SleepingSTTProvider(LocalSTTAdapter(cfg.local_whisper_model))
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
        is_short_hazard = (
            len(cleaned_transcript) < 5
            and bool(cleaned_transcript)
            and interpret_command(cleaned_transcript) == VoiceIntent.REPORT_HAZARD
        )

        if len(cleaned_transcript) < 5 and not is_short_hazard:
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
        description = (
            cleaned_transcript
            if len(cleaned_transcript) >= 5
            else f"Emergency hazard alert: {cleaned_transcript}"
        )

        if request.coordinates is None:
            return VoicePipelineResult(
                status="location_needed",
                speech_detected=True,
                vad_confidence=vad_result.confidence,
                stt_confidence=stt_result.confidence,
                detected_language=detected_lang,
                transcript=cleaned_transcript,
                low_confidence_warning=low_conf,
                audio_retained=audio_retained,
                providers_used=providers_used,
                extracted_incident=None,
            )

        incident = Incident(
            hazard_type=hazard_type,
            description=description,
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
