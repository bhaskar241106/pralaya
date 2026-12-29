"""Voice processing API endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.database.session import get_db_session
from app.schemas.api import UserProfile, VoicePipelineResult, VoiceProcessRequest
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.audit_service import AuditService
from app.voice.pipeline import VoicePipeline

router = APIRouter(prefix="/voice", tags=["voice"])
audit_service = AuditService()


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
