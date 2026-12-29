"""Lets the code deep inside an agent tell consoles what it is doing at this moment."""

from contextvars import ContextVar
from typing import Any

from app.api.ws import ws_manager

_current: ContextVar[tuple[str, str] | None] = ContextVar("live_agent", default=None)


def set_live_agent(incident_id: str, agent_id: str) -> None:
    """Everything reported from this task now belongs to this agent."""
    _current.set((incident_id, agent_id))


async def report_activity(**activity: Any) -> None:
    """Send `reading` (data used), `model` (AI in use) or `text` (the draft written so far)."""
    current = _current.get()
    if current is None:
        return
    incident_id, agent_id = current
    await ws_manager.broadcast(
        "agent_activity", {"incident_id": incident_id, "agent_id": agent_id, **activity}
    )
