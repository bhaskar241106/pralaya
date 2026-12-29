"""Health-check and readiness endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.config.settings import Settings, get_settings
from app.database.session import DatabaseManager, get_db_manager
from app.schemas.api import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(
    settings: Settings = Depends(get_settings),
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> HealthResponse:
    """Return service liveness, database connectivity, and active provider configuration."""
    db_health = await db_manager.check_health()
    overall = "ok" if db_health.get("connected") else "degraded"
    return HealthResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
        providers={
            "ai": settings.ai_provider,
            "voice_stt": settings.voice_stt_provider,
            "voice_tts": settings.voice_tts_provider,
            "voice_vad": settings.voice_vad_provider,
            "voice_noise": settings.voice_noise_provider,
        },
        database=db_health,
    )
