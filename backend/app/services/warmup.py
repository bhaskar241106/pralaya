"""Load the local models before anyone speaks: the first report should not wait for them."""

import asyncio
import time

import httpx

from app.config.settings import Settings
from app.core.logging import get_logger
from app.services.ai_provider import OllamaAIProvider
from app.voice.providers import LocalSTTAdapter

logger = get_logger(__name__)
_REPEAT_AFTER_S = 600.0
_last_run: float | None = None
_task: asyncio.Task[None] | None = None


async def _warm_up(settings: Settings) -> None:
    started = time.monotonic()
    if settings.voice_stt_provider in {"hybrid", "local"}:
        try:
            await asyncio.to_thread(LocalSTTAdapter(settings.local_whisper_model).load)
        except Exception as exc:
            logger.warning("speech_model_not_loaded", error=str(exc))
    if settings.ai_provider in {"hybrid", "ollama"}:
        try:
            await OllamaAIProvider(settings.ollama_base_url, settings.ollama_model).load()
        except (httpx.HTTPError, OSError) as exc:
            logger.warning("local_ai_not_loaded", error=str(exc))
    logger.info("local_models_ready", seconds=round(time.monotonic() - started, 1))


def warm_up_models(settings: Settings) -> None:
    """Start loading in the background; repeated calls within ten minutes do nothing."""
    global _last_run, _task
    if settings.app_env == "test":
        return
    now = time.monotonic()
    if _last_run is not None and now - _last_run < _REPEAT_AFTER_S:
        return
    _last_run = now
    _task = asyncio.create_task(_warm_up(settings))
