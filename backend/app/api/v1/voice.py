"""Voice processing, automated voice-to-swarm, and TTS synthesis endpoints."""

import asyncio
import base64
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.ws import ws_manager
from app.config.settings import Settings, get_settings
from app.core.exceptions import LocationNeededError, ValidationError
from app.core.logging import get_logger
from app.database.session import get_db_manager, get_db_session
from app.schemas.api import (
    IncidentWorkflowResponse,
    UserProfile,
    VoicePipelineResult,
    VoiceProcessRequest,
    VoiceSynthesizeRequest,
    VoiceSynthesizeResponse,
)
from app.schemas.assistant import AssistantReply, AssistantRequest
from app.schemas.common import GeoPoint
from app.schemas.enums import IncidentSource, LanguageCode
from app.schemas.incident import Incident, IncidentCreate
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission, has_permission
from app.services.audit_service import AuditService
from app.services.incident_service import IncidentService
from app.services.live_feeds import (
    HOME_STATE,
    extract_place_from_transcript,
    fetch_live_osm_infrastructure,
    fetch_point_weather_live,
    forward_geocode_place,
    reverse_geocode_osm,
)
from app.voice.assistant import VoiceAssistant
from app.voice.commands import VoiceIntent
from app.voice.listeners import may_answer, woken
from app.voice.pipeline import VoicePipeline
from app.voice.providers import build_voice_providers, get_shared_sarvam_pool
from app.workflows.incident_workflow import IncidentWorkflowCoordinator

logger = get_logger(__name__)
router = APIRouter(prefix="/voice", tags=["voice"])
audit_service = AuditService()
incident_service = IncidentService()
workflow_coordinator = IncidentWorkflowCoordinator()

GENERIC_LOCATION_LABELS = {
    "",
    "Krishna District Canal Corridor",
    "Voice-Active Field Sector",
    "Desktop Voice Terminal",
    "Dynamic Sensor Sector",
}


@router.post("/process", response_model=VoicePipelineResult)
async def process_voice_input(
    payload: VoiceProcessRequest,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.VOICE_PROCESS)),
    settings: Settings = Depends(get_settings),
) -> VoicePipelineResult:
    """Run the configurable voice pipeline and return transcript + extracted incident draft."""
    pipeline = VoicePipeline.from_settings(settings)
    result = await pipeline.process(payload, actor_id=user.username)
    await audit_service.log_event(
        session,
        actor_id=user.username,
        action="voice.processed",
        resource_type="voice_pipeline",
        resource_id=str(result.extracted_incident.incident_id)
        if result.extracted_incident
        else "no_incident",
        metadata={
            "status": result.status,
            "detected_language": result.detected_language.value,
            "stt_confidence": result.stt_confidence,
            "audio_retained": result.audio_retained,
        },
    )
    await session.commit()
    return result


async def _extract_and_geocode_incident(
    payload: VoiceProcessRequest,
    user: UserProfile,
    settings: Settings,
    *,
    default_source: IncidentSource | None = None,
    spoken_place: str | None = None,
    must_find_place: bool = False,
    home_state_only: bool = False,
) -> tuple[VoicePipelineResult, IncidentCreate]:
    """Process speech and resolve spoken city or live GPS into a structured IncidentCreate.

    `must_find_place` is for headquarters, whose own position says nothing about a place they
    name. `home_state_only` refuses a named place elsewhere in India, which is nearly always a
    misheard word. Raises LocationNeededError when no real position is known.
    """
    pipeline = VoicePipeline.from_settings(settings)
    voice_result = await pipeline.process(payload, actor_id=user.username)
    if voice_result.extracted_incident is None and voice_result.status != "location_needed":
        raise ValidationError(
            f"Voice pipeline could not extract a valid incident ({voice_result.status}).",
            error_code="voice_no_incident",
        )

    place = spoken_place or extract_place_from_transcript(voice_result.transcript)
    if place is None and payload.coordinates is None:
        typed = payload.reported_location.strip()
        place = None if typed in GENERIC_LOCATION_LABELS else typed
    geocoded = await forward_geocode_place(place, settings=settings) if place else None
    device = payload.coordinates if payload.coordinates and payload.coordinates.is_precise else None
    location_label = payload.reported_location
    if geocoded and home_state_only and geocoded["state"] != HOME_STATE:
        raise LocationNeededError(place, outside_state=True)
    if geocoded:
        coords = GeoPoint(
            latitude=geocoded["latitude"],
            longitude=geocoded["longitude"],
            district=geocoded["district"],
            mandal=str(place)[:120],
        )
        location_label = geocoded["display_name"]
    elif device is None or (place and must_find_place):
        raise LocationNeededError(place)
    else:
        coords = device
        if location_label in GENERIC_LOCATION_LABELS:
            rev = await reverse_geocode_osm(coords.latitude, coords.longitude, settings=settings)
            location_label = rev.get("display_name") or location_label
            coords = coords.model_copy(update={"district": rev.get("district") or coords.district})

    extracted = voice_result.extracted_incident
    if extracted is None:
        # The place is known now, so the same words can become an incident.
        located = await pipeline.process(
            VoiceProcessRequest(
                sample_transcript=voice_result.transcript,
                reported_location=location_label,
                coordinates=coords,
                language_hint=voice_result.detected_language,
            ),
            actor_id=user.username,
        )
        extracted = located.extracted_incident
        if extracted is None:
            raise ValidationError(
                f"Voice pipeline could not extract a valid incident ({located.status}).",
                error_code="voice_no_incident",
            )
        extracted = extracted.model_copy(update={"confidence": voice_result.stt_confidence})
        voice_result = voice_result.model_copy(
            update={"status": located.status, "extracted_incident": extracted}
        )

    create_payload = IncidentCreate(
        hazard_type=extracted.hazard_type,
        description=extracted.description,
        reported_location=location_label,
        coordinates=coords,
        language=extracted.language,
        source=default_source or extracted.source,
        severity=extracted.severity,
        confidence=extracted.confidence,
        affected_people=extracted.affected_people,
    )
    return voice_result, create_payload


@router.post(
    "/auto-workflow",
    response_model=IncidentWorkflowResponse,
    status_code=status.HTTP_201_CREATED,
)
async def voice_auto_workflow(
    payload: VoiceProcessRequest,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.WORKFLOW_EXECUTE)),
    settings: Settings = Depends(get_settings),
) -> IncidentWorkflowResponse:
    """Zero-touch HQ flow: Voice -> STT -> Incident -> 12-Capability Swarm -> Plan."""
    _, create_payload = await _extract_and_geocode_incident(payload, user, settings)
    return await workflow_coordinator.submit_and_analyze(
        session, create_payload, actor_id=user.username
    )


async def _auto_analyze(incident_id: UUID) -> None:
    """Analyse a field report after it is saved. Officials still approve every action."""
    try:
        async with get_db_manager().session_factory() as session:
            await workflow_coordinator.analyze_existing_incident(
                session, incident_id, actor_id="auto_triage"
            )
    except Exception as exc:
        logger.error("auto_triage_failed", incident_id=str(incident_id), error=str(exc))


async def _store_field_report(
    session: AsyncSession,
    create_payload: IncidentCreate,
    user: UserProfile,
    settings: Settings,
    background: BackgroundTasks,
) -> Incident:
    """Save a field report, tell HQ consoles, and queue its analysis."""
    incident = await incident_service.create_incident(
        session, create_payload, created_by=user.username
    )
    await audit_service.log_event(
        session,
        actor_id=user.username,
        action="field.voice_reported",
        resource_type="incident",
        resource_id=str(incident.incident_id),
        metadata={
            "hazard_type": incident.hazard_type.value,
            "severity": incident.severity.value,
            "location": incident.reported_location,
        },
    )
    await session.commit()

    await ws_manager.broadcast(
        "field_report_received",
        {
            "incident_id": str(incident.incident_id),
            "reported_location": incident.reported_location,
            "severity": incident.severity.value,
            "actor_id": user.username,
        },
    )
    if settings.auto_analyze_field_reports:
        background.add_task(_auto_analyze, incident.incident_id)
    return incident


@router.post("/assistant", response_model=AssistantReply)
async def voice_assistant(
    payload: AssistantRequest,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.VOICE_PROCESS)),
    settings: Settings = Depends(get_settings),
) -> AssistantReply:
    """Hands-free operation: understand one utterance, act on it, and reply in speech."""
    is_hq = has_permission(user.role, Permission.WORKFLOW_EXECUTE)
    if (
        is_hq
        and payload.audio_base64 is not None
        and not payload.context.paused
        and not may_answer(user.username, payload.listener_id, payload.attention)
    ):
        # Another open page is answering. This one sleeps, and its sound goes nowhere.
        logger.info("voice_left_to_other_page", attention=payload.attention)
        return AssistantReply(
            transcript="",
            intent=VoiceIntent.SILENCE.value,
            speech="",
            speech_language=LanguageCode.ENGLISH,
            control="pause",
            context=payload.context.model_copy(update={"paused": True, "pending": None}),
        )

    # Asleep, it hears whatever is said in the room: that sound must stay on this computer.
    heard = await VoicePipeline.from_settings(settings, asleep=payload.context.paused).process(
        VoiceProcessRequest(
            audio_base64=payload.audio_base64,
            sample_transcript=payload.transcript,
            reported_location=payload.reported_location,
            coordinates=payload.coordinates,
            language_hint=payload.language_hint,
        ),
        actor_id=user.username,
    )

    async def prepare_report(
        transcript: str, confidence: float, spoken_place: str | None = None
    ) -> IncidentCreate:
        _, create_payload = await _extract_and_geocode_incident(
            VoiceProcessRequest(
                sample_transcript=transcript,
                reported_location=payload.reported_location,
                coordinates=payload.coordinates,
                language_hint=payload.language_hint,
            ),
            user,
            settings,
            spoken_place=spoken_place,
            must_find_place=is_hq or spoken_place is not None,
            home_state_only=is_hq,
        )
        return create_payload.model_copy(update={"confidence": confidence})

    async def record_report(
        transcript: str, confidence: float, spoken_place: str | None = None
    ) -> Incident:
        create_payload = await prepare_report(transcript, confidence, spoken_place)
        if is_hq:
            result = await workflow_coordinator.submit_and_analyze(
                session, create_payload, actor_id=user.username
            )
            return result.incident
        return await _store_field_report(
            session,
            create_payload.model_copy(update={"source": IncidentSource.FIELD_OFFICER}),
            user,
            settings,
            background,
        )

    assistant = VoiceAssistant(
        session=session,
        user=user,
        settings=settings,
        request=payload,
        workflow=workflow_coordinator,
        prepare_report=prepare_report,
        record_report=record_report,
        telugu_voice_available=payload.device_speaks_telugu
        or (
            settings.voice_tts_provider in {"hybrid", "sarvam"}
            and get_shared_sarvam_pool(settings).has_ready_keys()
        ),
    )
    reply = await assistant.respond(
        heard.transcript,
        detected_language=heard.detected_language,
        confidence=heard.stt_confidence,
    )
    if is_hq and payload.context.paused and not reply.context.paused:
        woken(user.username, payload.listener_id, payload.attention)
    # Shows where each sound was understood. Never the words: people may be talking privately.
    logger.info(
        "voice_turn",
        asleep=payload.context.paused,
        role=user.role.value,
        heard_by=heard.providers_used.get("stt") if heard.speech_detected else "nothing_heard",
        intent=reply.intent,
        answered=bool(reply.speech),
    )
    return reply


@router.post("/field-report", status_code=status.HTTP_201_CREATED)
async def mobile_field_voice_report(
    payload: VoiceProcessRequest,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.VOICE_PROCESS)),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Mobile Field Sentinel intake: capture voice/GPS alert for HQ swarm triage."""
    voice_result, create_payload = await _extract_and_geocode_incident(
        payload,
        user,
        settings,
        default_source=IncidentSource.FIELD_OFFICER,
    )
    incident = await _store_field_report(
        session, create_payload, user, settings, background
    )

    raw_assets, raw_weather = await asyncio.gather(
        fetch_live_osm_infrastructure(
            incident.coordinates, radius_meters=4500, settings=settings
        ),
        fetch_point_weather_live(
            incident.coordinates.latitude,
            incident.coordinates.longitude,
            settings=settings,
        ),
        return_exceptions=True,
    )
    nearby_assets = raw_assets if isinstance(raw_assets, list) else []
    weather = (
        raw_weather
        if isinstance(raw_weather, dict)
        else {
            "temperature_c": 28.0,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 0.0,
            "wind_gusts_kmh": 0.0,
            "pressure_hpa": 1010.0,
            "next_3h_rain_mm": 0.0,
            "river_discharge_m3s": 0.0,
            "source": "enrichment-fallback",
            "is_live": False,
        }
    )
    ack = (
        f"Field alert transmitted to Command HQ for {incident.reported_location}. "
        f"Found {len(nearby_assets)} nearby hospitals/facilities. Awaiting HQ triage."
    )
    return {
        "incident": incident.model_dump(mode="json"),
        "voice_status": voice_result.status,
        "providers_used": voice_result.providers_used,
        "nearby_assets": [a.model_dump(mode="json") for a in nearby_assets[:8]],
        "point_weather": weather,
        "acknowledgement_text": ack,
    }


@router.post("/synthesize", response_model=VoiceSynthesizeResponse)
async def synthesize_voice_briefing(
    payload: VoiceSynthesizeRequest,
    _user: UserProfile = Depends(require_permission(Permission.VOICE_PROCESS)),
    settings: Settings = Depends(get_settings),
) -> VoiceSynthesizeResponse:
    """Synthesize an operational explanation using the configured TTS provider."""
    _, _, _, tts_provider = build_voice_providers(settings)
    result = await tts_provider.synthesize(payload.text, payload.language)
    return VoiceSynthesizeResponse(
        audio_base64=base64.b64encode(result.audio_bytes).decode("ascii"),
        content_type=result.content_type,
        language=result.language,
        provider_name=result.provider_name,
        is_mock=result.is_mock,
    )
