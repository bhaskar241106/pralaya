"""WebSocket connection manager for live operational picture updates."""

from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.config.settings import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class OperationalWebSocketManager:
    """Broadcasts incident and approval state changes to connected operational consoles."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)
        logger.info("ws_client_connected", active_connections=len(self._connections))

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)
        logger.info("ws_client_disconnected", active_connections=len(self._connections))

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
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
    try:
        await websocket.send_json(
            {"event": "connected", "payload": {"channel": "pralaya-x-operations"}}
        )
        while True:
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
