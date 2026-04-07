"""
WebSocket server for real-time UI updates.

Events:
- pnl_update: P&L changes for paper/live
- trade_executed: New trade opened
- position_update: Position price changes
- signal_generated: Strategy signal created
- risk_alert: Risk rule triggered
- market_status: Market open/close transitions
"""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket connections and broadcasts events to all clients."""

    def __init__(self) -> None:
        self.active_connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info(
            "WebSocket connected. Active connections: %d",
            len(self.active_connections),
        )

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)
        logger.info(
            "WebSocket disconnected. Active connections: %d",
            len(self.active_connections),
        )

    async def broadcast(self, event: str, data: Any) -> None:
        """Send an event to all connected clients. Silently drops dead connections."""
        if not self.active_connections:
            return

        message = json.dumps({"event": event, "data": data})
        dead: list[WebSocket] = []

        for ws in self.active_connections:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)

        for ws in dead:
            self.active_connections.discard(ws)

    async def send_personal(self, websocket: WebSocket, event: str, data: Any) -> None:
        """Send an event to a single client."""
        try:
            await websocket.send_text(json.dumps({"event": event, "data": data}))
        except Exception:
            self.active_connections.discard(websocket)

    @property
    def connection_count(self) -> int:
        return len(self.active_connections)


# Process-wide singleton
ws_manager = ConnectionManager()

# ---------------------------------------------------------------------------
# Streaming bridge — broker WS ticks → frontend WS broadcast
# ---------------------------------------------------------------------------
from backend.data.stream_manager import get_stream_manager


async def on_market_tick(tick: dict) -> None:
    """Bridge: broker WS tick → frontend WS broadcast."""
    await ws_manager.broadcast("price_update", tick)


async def on_order_update(update: dict) -> None:
    """Bridge: broker order WS → frontend WS broadcast."""
    await ws_manager.broadcast("order_update", update)
