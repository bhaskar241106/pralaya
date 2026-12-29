"""Health-check, readiness, and masked provider pool telemetry endpoints."""

from datetime import UTC, datetime
from importlib.util import find_spec
from typing import Any

from fastapi import APIRouter, Depends

from app.config.settings import Settings, get_settings
from app.database.session import DatabaseManager, get_db_manager
from app.schemas.api import HealthResponse, UserProfile
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.ai_provider import get_shared_groq_pool, get_shared_nvidia_pool
from app.services.live_feeds import check_ollama_available
from app.voice.providers import get_shared_sarvam_pool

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


@router.get("/health/providers")
async def provider_pool_health(
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return masked multi-key pool health and local failover readiness."""
    groq_snap = get_shared_groq_pool(settings).snapshot()
    nvidia_snap = get_shared_nvidia_pool(settings).snapshot()
    sarvam_snap = get_shared_sarvam_pool(settings).snapshot()
    ollama_status = await check_ollama_available(settings=settings)
    whisper_installed = find_spec("faster_whisper") is not None

    if groq_snap["ready_keys"] > 0 and settings.ai_provider in {"hybrid", "groq"}:
        active_ai = "cloud:groq"
    elif nvidia_snap["ready_keys"] > 0 and settings.ai_provider in {"hybrid", "nvidia"}:
        active_ai = "cloud:nvidia"
    elif ollama_status.get("available"):
        active_ai = "offline:ollama"
    else:
        active_ai = "fallback:deterministic"
    active_voice = (
        "cloud:sarvam"
        if sarvam_snap["ready_keys"] > 0 and settings.voice_stt_provider in {"hybrid", "sarvam"}
        else ("offline:faster-whisper" if whisper_installed else "fallback:browser-mock")
    )

    return {
        "active_ai_mode": active_ai,
        "active_voice_mode": active_voice,
        "groq": groq_snap,
        "nvidia": nvidia_snap,
        "sarvam": sarvam_snap,
        "ollama": ollama_status,
        "faster_whisper_installed": whisper_installed,
    }
