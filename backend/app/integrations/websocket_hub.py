"""WebSocket connection hub with airline-scoped and passenger-scoped delivery."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from app.monitoring.metrics import ACTIVE_WS_CONNECTIONS
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketHub:
    def __init__(self) -> None:
        self._connections: dict[WebSocket, dict[str, str]] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        role: str = "guest",
        user_id: str = "",
        airline_id: str = "",
    ) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[websocket] = {
                "role": role,
                "user_id": user_id,
                "airline_id": airline_id,
            }
            ACTIVE_WS_CONNECTIONS.set(len(self._connections))
        logger.info(
            "WebSocket connected (role=%s, airline=%s, total=%d)",
            role,
            airline_id or "-",
            len(self._connections),
        )

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.pop(websocket, None)
            ACTIVE_WS_CONNECTIONS.set(len(self._connections))

    async def _send_filtered(
        self,
        event_type: str,
        payload: dict[str, Any],
        predicate,
    ) -> None:
        message = json.dumps({"event": event_type, "payload": payload}, default=str)
        async with self._lock:
            targets = [ws for ws, meta in self._connections.items() if predicate(meta)]
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.pop(ws, None)
                ACTIVE_WS_CONNECTIONS.set(len(self._connections))

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        await self._send_filtered(event_type, payload, lambda _meta: True)

    async def send_to_airline(
        self, airline_id: str, event_type: str, payload: dict[str, Any]
    ) -> None:
        """Deliver operational events only to staff belonging to the owning airline."""
        await self._send_filtered(
            event_type,
            payload,
            lambda meta: meta.get("role") == "staff" and meta.get("airline_id") == airline_id,
        )

    async def send_to_user(
        self, user_id: str, event_type: str, payload: dict[str, Any]
    ) -> None:
        """Deliver passenger-specific notifications only to that passenger."""
        await self._send_filtered(
            event_type,
            payload,
            lambda meta: meta.get("user_id") == user_id,
        )

    def active_count(self) -> int:
        return len(self._connections)


ws_hub = WebSocketHub()
