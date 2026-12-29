"""WebSocket connection manager for live operational picture updates."""

import time
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.config.settings import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_RUN_EVENTS = {"pipeline_started", "agent_status", "agent_activity"}
_RUN_ENDED = {"incident_analyzed", "pipeline_failed"}
_MAX_RUNS = 5
_MAX_EVENTS_PER_RUN = 300
_RUN_EXPIRES_S = 600.0


class OperationalWebSocketManager:
    """Broadcasts incident and approval state changes to connected operational consoles."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        # Analyses in progress, so a console opened halfway through can catch up.
        self._runs: dict[str, list[tuple[float, str, dict[str, Any]]]] = {}

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)
        logger.info("ws_client_connected", active_connections=len(self._connections))

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)
        logger.info("ws_client_disconnected", active_connections=len(self._connections))

    def _remember(self, event_type: str, payload: dict[str, Any]) -> None:
        incident_id = str(payload.get("incident_id", ""))
        if event_type in _RUN_ENDED:
            self._runs.pop(incident_id, None)
        if event_type not in _RUN_EVENTS:
            return
        if event_type == "pipeline_started":
            self._runs[incident_id] = []
            while len(self._runs) > _MAX_RUNS:
                self._runs.pop(next(iter(self._runs)))
        run = self._runs.get(incident_id)
        if run is None:
            return
        if "text" in payload and run and "text" in run[-1][2]:
            run.pop()  # Each draft contains the previous one
        if len(run) < _MAX_EVENTS_PER_RUN:
            run.append((time.monotonic(), event_type, payload))

    async def send_runs_in_progress(self, websocket: WebSocket) -> None:
        now = time.monotonic()
        for run in list(self._runs.values()):
            if not run or now - run[-1][0] > _RUN_EXPIRES_S:
                continue
            for at, event_type, payload in list(run):
                age_ms = round((now - at) * 1000)
                await websocket.send_json(
                    {"event": event_type, "payload": {**payload, "age_ms": age_ms}}
                )

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        self._remember(event_type, payload)
        if not self._connections:
            return
        message = {"event": event_type, "payload": payload}
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


ws_manager = OperationalWebSocketManager()
ws_router = APIRouter()


@ws_router.websocket("/ws/incidents")
async def incidents_websocket(
    websocket: WebSocket,
    token: str | None = None,
    settings: Settings = Depends(get_settings),
) -> None:
    from app.security.jwt_auth import decode_access_token

    try:
        if token is None or not token.strip():
            raise ValueError("Missing or empty token")
        decode_access_token(token, settings=settings)
    except Exception:
        await websocket.accept()
        await websocket.close(code=4401)
        return
    await ws_manager.connect(websocket)
    # Someone opened the app: have the models ready by the time they speak.
    from app.services.warmup import warm_up_models

    warm_up_models(settings)
    try:
        await websocket.send_json(
            {"event": "connected", "payload": {"channel": "pralaya-x-operations"}}
        )
        await ws_manager.send_runs_in_progress(websocket)
        while True:
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
