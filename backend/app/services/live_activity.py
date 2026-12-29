"""Lets the code deep inside an agent tell consoles what it is doing at this moment."""

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from app.api.ws import ws_manager

_TextCheck = Callable[[str], str]
_LiveAgent = tuple[str, str, _TextCheck | None]
_current: ContextVar[_LiveAgent | None] = ContextVar("live_agent", default=None)


def set_live_agent(incident_id: str, agent_id: str, check: _TextCheck | None = None) -> None:
    """Everything reported from this task now belongs to this agent.

    `check` cleans the AI's text before anyone sees it.
    """
    _current.set((incident_id, agent_id, check))


async def report_activity(**activity: Any) -> None:
    """Send `reading` (data used), `model` (AI in use) or `text` (the draft written so far)."""
    current = _current.get()
    if current is None:
        return
    incident_id, agent_id, check = current
    if check and activity.get("text"):
        activity["text"] = check(activity["text"])
    await ws_manager.broadcast(
        "agent_activity", {"incident_id": incident_id, "agent_id": agent_id, **activity}
    )
