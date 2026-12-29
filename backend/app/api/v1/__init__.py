"""API v1 router registration."""

from fastapi import APIRouter

from app.api.v1 import agent_dist, approvals, auth, feeds, health, incidents, voice

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(feeds.router)
api_v1_router.include_router(incidents.router)
api_v1_router.include_router(approvals.router)
api_v1_router.include_router(voice.router)
api_v1_router.include_router(agent_dist.router)
