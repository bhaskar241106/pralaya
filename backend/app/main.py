"""FastAPI application entrypoint for PRALAYA-X."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_v1_router
from app.api.ws import ws_router
from app.config.settings import Settings, get_settings
from app.core.exceptions import PralayaError
from app.core.logging import configure_logging, get_logger
from app.database.session import get_db_manager
from app.security.rate_limit import RateLimitMiddleware
from app.services.warmup import warm_up_models

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    configure_logging(settings.log_level, settings.log_format)
    db_manager = get_db_manager()
    await db_manager.init_schema()
    logger.info(
        "pralaya_backend_started",
        version=settings.app_version,
        environment=settings.app_env,
        ai_provider=settings.ai_provider,
        stt_provider=settings.voice_stt_provider,
    )
    warm_up_models(settings)
    yield
    await db_manager.dispose()
    logger.info("pralaya_backend_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    app = FastAPI(
        title="PRALAYA-X Disaster Intelligence API",
        description=(
            "Voice-First Agentic Swarm for Multi-Hazard Disaster Intelligence "
            "and Emergency Decision Support."
        ),
        version=cfg.app_version,
        lifespan=lifespan,
    )
    app.state.settings = cfg

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=cfg.rate_limit_requests_per_minute,
    )

    @app.exception_handler(PralayaError)
    async def handle_pralaya_error(_request: Request, exc: PralayaError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.error_code, "detail": exc.message},
        )

    app.include_router(api_v1_router, prefix=cfg.api_v1_prefix)
    app.include_router(ws_router)
    return app


app = create_app()
