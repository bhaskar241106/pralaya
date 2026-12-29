"""Incident ingestion, geospatial context, and swarm workflow endpoints."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db_session
from app.geospatial.spatial import SIMULATED_AP_INFRASTRUCTURE, incidents_to_geojson
from app.schemas.api import (
    IncidentDetailResponse,
    IncidentListResponse,
    IncidentWorkflowResponse,
    UserProfile,
)
from app.schemas.incident import Incident, IncidentCreate
from app.security.jwt_auth import require_permission
from app.security.rbac import Permission
from app.services.audit_service import AuditService
from app.services.incident_service import IncidentService
from app.workflows.incident_workflow import IncidentWorkflowCoordinator

router = APIRouter(tags=["incidents"])
incident_service = IncidentService()
audit_service = AuditService()
workflow_coordinator = IncidentWorkflowCoordinator()


@router.post("/incidents", response_model=Incident, status_code=status.HTTP_201_CREATED)
async def create_incident(
    payload: IncidentCreate,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.INCIDENT_CREATE)),
) -> Incident:
    """Create and persist a structured incident report without auto-executing swarm."""
    incident = await incident_service.create_incident(
        session, payload, created_by=user.username
    )
    await audit_service.log_event(
        session,
        actor_id=user.username,
        action="incident.created",
        resource_type="incident",
        resource_id=str(incident.incident_id),
        metadata={"hazard_type": incident.hazard_type.value},
    )
    await session.commit()
    return incident


@router.post(
    "/incidents/workflow",
    response_model=IncidentWorkflowResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_incident_workflow(
    payload: IncidentCreate,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.WORKFLOW_EXECUTE)),
) -> IncidentWorkflowResponse:
    """Demonstrable Milestone 1 flow: validate -> store -> orchestrate -> specialist findings."""
    return await workflow_coordinator.submit_and_analyze(
        session, payload, actor_id=user.username
    )


@router.post("/incidents/{incident_id}/analyze", response_model=IncidentWorkflowResponse)
async def analyze_existing_incident(
    incident_id: UUID,
    session: AsyncSession = Depends(get_db_session),
    user: UserProfile = Depends(require_permission(Permission.WORKFLOW_EXECUTE)),
) -> IncidentWorkflowResponse:
    """Run the LangGraph orchestrator on an already persisted incident."""
    return await workflow_coordinator.analyze_existing_incident(
        session, incident_id, actor_id=user.username
    )


@router.get("/incidents", response_model=IncidentListResponse)
async def list_incidents(
    session: AsyncSession = Depends(get_db_session),
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
) -> IncidentListResponse:
    """List recent incidents ordered by report timestamp."""
    items = await incident_service.list_incidents(session)
    return IncidentListResponse(items=items, total=len(items))


@router.get("/incidents/geojson")
async def get_incidents_geojson(
    session: AsyncSession = Depends(get_db_session),
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
) -> dict[str, Any]:
    """Export stored incidents as a GeoJSON FeatureCollection for Leaflet mapping."""
    items = await incident_service.list_incidents(session)
    return incidents_to_geojson(items)


@router.get("/incidents/{incident_id}", response_model=IncidentDetailResponse)
async def get_incident_detail(
    incident_id: UUID,
    session: AsyncSession = Depends(get_db_session),
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
) -> IncidentDetailResponse:
    """Fetch complete incident operational picture including findings, evidence, and approvals."""
    return await incident_service.get_incident_detail(session, incident_id)


@router.get("/geospatial/infrastructure")
async def list_reference_infrastructure(
    _user: UserProfile = Depends(require_permission(Permission.INCIDENT_READ)),
) -> dict[str, Any]:
    """Return simulated Andhra Pradesh reference infrastructure nodes for map context."""
    return {
        "is_simulated": True,
        "items": [
            {
                "asset_id": a.asset_id,
                "name": a.name,
                "asset_type": a.asset_type,
                "department": a.department,
                "district": a.district,
                "latitude": a.latitude,
                "longitude": a.longitude,
                "is_simulated": a.is_simulated,
            }
            for a in SIMULATED_AP_INFRASTRUCTURE
        ],
    }
