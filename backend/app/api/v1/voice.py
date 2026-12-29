"""Voice processing, automated voice-to-swarm, and TTS synthesis endpoints."""

import base64
from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.ws import ws_manager
from app.config.settings import Settings, get_settings
from app.core.exceptions import ValidationError
from app.database.session import get_db_session
from app.schemas.api import (
    IncidentWorkflowResponse,
    UserProfile,
    VoicePipelineResult,
    VoiceProcessRequest,
    VoiceSynthesizeRequest,
    VoiceSynthesizeResponse,
)
from app.schemas.common import GeoPoint
from app.schemas.enums import IncidentSource
from app.schemas.incident import IncidentCreate
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.audit_service import AuditService
from app.services.incident_service import IncidentService
from app.services.live_feeds import (
    extract_place_from_transcript,
    fetch_live_osm_infrastructure,
    fetch_point_weather_live,
    forward_geocode_place,
    reverse_geocode_osm,
)
from app.voice.pipeline import VoicePipeline
from app.voice.providers import build_voice_providers
from app.workflows.incident_workflow import IncidentWorkflowCoordinator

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
) -> tuple[VoicePipelineResult, IncidentCreate]:
    """Process speech and resolve spoken city or live GPS into a structured IncidentCreate."""
    pipeline = VoicePipeline.from_settings(settings)
    voice_result = await pipeline.process(payload, actor_id=user.username)
    if voice_result.extracted_incident is None:
        raise ValidationError(
            f"Voice pipeline could not extract a valid incident ({voice_result.status}).",
            error_code="voice_no_incident",
        )

    extracted = voice_result.extracted_incident
    coords = extracted.coordinates
    location_label = extracted.reported_location

    spoken_place = extract_place_from_transcript(extracted.description)
    if spoken_place:
        geocoded = await forward_geocode_place(spoken_place, settings=settings)
        if geocoded:
            coords = GeoPoint(
                latitude=geocoded["latitude"],
                longitude=geocoded["longitude"],
                district=geocoded["district"],
                mandal=spoken_place,
            )
            location_label = geocoded["display_name"]
    elif location_label in GENERIC_LOCATION_LABELS:
        rev = await reverse_geocode_osm(coords.latitude, coords.longitude, settings=settings)
        if rev.get("display_name"):
            location_label = rev["display_name"]
            coords = GeoPoint(
                latitude=coords.latitude,
                longitude=coords.longitude,
                district=rev.get("district") or coords.district,
                mandal=coords.mandal,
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


@router.post("/field-report", status_code=status.HTTP_201_CREATED)
async def mobile_field_voice_report(
    payload: VoiceProcessRequest,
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

    nearby_assets = await fetch_live_osm_infrastructure(
        incident.coordinates, radius_meters=4500, settings=settings
    )
    weather = await fetch_point_weather_live(
        incident.coordinates.latitude,
        incident.coordinates.longitude,
        settings=settings,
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
