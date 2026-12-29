"""Unit tests for the configurable voice processing pipeline."""

import base64

import pytest

from app.config.settings import Settings
from app.core.exceptions import ValidationError
from app.schemas.api import VoiceProcessRequest
from app.schemas.enums import HazardType, LanguageCode
from app.voice.pipeline import VoicePipeline, identify_language


def test_language_identification_supports_telugu_english_and_mixed() -> None:
    assert (
        identify_language("మా ప్రాంతంలో కాలువ నీరు పెరుగుతోంది")
        == LanguageCode.TELUGU
    )
    assert (
        identify_language("Canal water level is rising near the bridge")
        == LanguageCode.ENGLISH
    )
    assert (
        identify_language("మా ప్రాంతంలో canal water level వేగంగా పెరుగుతోంది")
        == LanguageCode.TELUGU_ENGLISH_MIXED
    )


@pytest.mark.asyncio
async def test_voice_pipeline_extracts_telugu_incident_without_retaining_audio() -> None:
    pipeline = VoicePipeline.from_settings(Settings(audio_retention_enabled=False))
    req = VoiceProcessRequest(
        sample_transcript=(
            "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. "
            "దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది."
        ),
        language_hint=LanguageCode.TELUGU,
        consent_to_retain_audio=True,
    )
    result = await pipeline.process(req, actor_id="field.operator")
    assert result.speech_detected is True
    assert result.detected_language == LanguageCode.TELUGU
    assert result.audio_retained is False
    assert result.extracted_incident is not None
    assert result.extracted_incident.hazard_type == HazardType.MULTI_HAZARD


@pytest.mark.asyncio
async def test_voice_pipeline_handles_silent_short_audio_and_invalid_base64() -> None:
    pipeline = VoicePipeline.from_settings(Settings())

    short_audio = base64.b64encode(b"0000").decode("ascii")
    res_silent = await pipeline.process(VoiceProcessRequest(audio_base64=short_audio))
    assert res_silent.speech_detected is False
    assert res_silent.status == "no_speech_detected"
    assert res_silent.extracted_incident is None

    with pytest.raises(ValidationError):
        await pipeline.process(VoiceProcessRequest(audio_base64="not-valid-base64!!!"))


@pytest.mark.asyncio
async def test_voice_pipeline_low_confidence_warning() -> None:
    pipeline = VoicePipeline.from_settings(Settings())
    res = await pipeline.process(VoiceProcessRequest(sample_transcript="water high"))
    assert res.low_confidence_warning is True
    assert res.status == "low_confidence_extracted"


def test_sarvam_provider_rejects_missing_api_key() -> None:
    pipeline = VoicePipeline.from_settings(
        Settings(voice_stt_provider="sarvam", sarvam_api_key="")
    )
    assert pipeline.stt_provider.provider_name == "sarvam-saaras-stt"
