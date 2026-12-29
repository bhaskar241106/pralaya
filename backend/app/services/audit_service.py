"""Audit event persistence service."""

from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tables import AuditEventRecord
from app.schemas.approval import AuditEvent


class AuditService:
    """Records and queries immutable audit trail entries."""

    async def log_event(
        self,
        session: AsyncSession,
        *,
        actor_id: str,
        action: str,
        resource_type: str,
        resource_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata=metadata or {},
        )
        record = AuditEventRecord(
            event_id=str(event.event_id),
            actor_id=event.actor_id,
            action=event.action,
            resource_type=event.resource_type,
            resource_id=event.resource_id,
            timestamp=event.timestamp,
            metadata_json=event.metadata,
        )
        session.add(record)
        await session.flush()
        return event

    async def list_events(self, session: AsyncSession, limit: int = 50) -> list[AuditEvent]:
        stmt = select(AuditEventRecord).order_by(desc(AuditEventRecord.timestamp)).limit(limit)
        rows = (await session.execute(stmt)).scalars().all()
        return [
            AuditEvent(
                event_id=row.event_id,
                actor_id=row.actor_id,
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                timestamp=row.timestamp,
                metadata=row.metadata_json or {},
            )
            for row in rows
        ]
