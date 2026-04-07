"""
Shoonya / Finvasia WebSocket stream.

Uses the NorenRestApiPy SDK's built-in WebSocket:
  - api.start_websocket(order_update_callback, subscribe_callback, socket_open_callback)
  - api.subscribe("NSE|26000#NSE|26009")
  - Callbacks run in SDK's thread — bridged to asyncio

Tick data fields: lp (LTP), v (volume), oi, h, l, o, c
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

from backend.data.streams.base_stream import BasePriceStream

logger = logging.getLogger(__name__)


class ShoonyaPriceStream(BasePriceStream):
    """Shoonya WebSocket client wrapping SDK's start_websocket."""

    def __init__(self, credentials: dict, on_tick: Callable) -> None:
        super().__init__(credentials, on_tick)
        self._api = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subscribed_instruments: set[str] = set()
        self._on_order_callback: Optional[Callable] = None

    def set_order_callback(self, callback: Callable) -> None:
        self._on_order_callback = callback

    async def connect(self) -> None:
        try:
            self._api = self._credentials.get("api_instance")
            if not self._api:
                logger.error("Shoonya stream requires api_instance in credentials")
                return

            self._loop = asyncio.get_event_loop()

            # Start websocket in a thread (SDK blocks)
            await asyncio.to_thread(
                self._api.start_websocket,
                order_update_callback=self._on_order_sync,
                subscribe_callback=self._on_tick_sync,
                socket_open_callback=self._on_open_sync,
            )
            self._connected = True
            logger.info("Shoonya price stream started")
        except Exception as exc:
            logger.error("Shoonya stream connect failed: %s", exc)
            self._connected = False

    async def disconnect(self) -> None:
        # Shoonya SDK doesn't expose a clean disconnect method
        self._connected = False
        self._subscribed_instruments.clear()
        logger.info("Shoonya price stream disconnected")

    async def subscribe(self, symbols: list[str]) -> None:
        """Subscribe to symbols in exchange|token format."""
        if not self._api:
            return
        # Format: "NSE|26000#NSE|26009"
        instrument_str = "#".join(f"NSE|{s}" for s in symbols)
        try:
            await asyncio.to_thread(self._api.subscribe, instrument_str)
            self._subscribed_instruments.update(symbols)
        except Exception as exc:
            logger.error("Shoonya subscribe failed: %s", exc)

    async def unsubscribe(self, symbols: list[str]) -> None:
        if not self._api:
            return
        instrument_str = "#".join(f"NSE|{s}" for s in symbols)
        try:
            await asyncio.to_thread(self._api.unsubscribe, instrument_str)
            self._subscribed_instruments -= set(symbols)
        except Exception as exc:
            logger.error("Shoonya unsubscribe failed: %s", exc)

    # ---- Sync callbacks (called from SDK's thread) ----
    def _on_tick_sync(self, tick: dict) -> None:
        """Called by Shoonya SDK on market data."""
        if not tick:
            return
        normalized = {
            "symbol": tick.get("tk", ""),
            "ltp": float(tick.get("lp", 0)),
            "open": float(tick.get("o", 0)),
            "high": float(tick.get("h", 0)),
            "low": float(tick.get("l", 0)),
            "close": float(tick.get("c", 0)),
            "volume": int(tick.get("v", 0)),
            "oi": int(tick.get("oi", 0)),
            "source": "shoonya",
        }
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._on_tick(normalized), self._loop
            )

    def _on_order_sync(self, order_data: dict) -> None:
        """Called by Shoonya SDK on order updates."""
        if not order_data:
            return
        if not self._loop or not self._loop.is_running():
            return

        update = {
            "broker": "shoonya",
            "broker_order_id": order_data.get("norenordno", ""),
            "status": order_data.get("status", ""),
            "symbol": order_data.get("tsym", ""),
            "side": "BUY" if order_data.get("trantype") == "B" else "SELL",
            "quantity": int(order_data.get("fillshares", order_data.get("qty", 0))),
            "price": float(order_data.get("flprc", 0)),
            "raw": order_data,
        }

        # Forward to order callback if set
        if self._on_order_callback:
            asyncio.run_coroutine_threadsafe(
                self._on_order_callback(update), self._loop
            )

        # Phase 9: Publish to event bus
        asyncio.run_coroutine_threadsafe(
            self._publish_order_event(update), self._loop
        )

    @staticmethod
    async def _publish_order_event(update: dict) -> None:
        """Publish order update to the event bus."""
        from backend.core.events import event_bus
        from backend.events import event_types

        status_map = {
            "COMPLETE": event_types.ORDER_FILLED,
            "REJECTED": event_types.ORDER_REJECTED,
            "CANCELLED": event_types.ORDER_CANCELLED,
        }
        event = status_map.get(update.get("status", ""))
        if event:
            await event_bus.publish(event, update)

    def _on_open_sync(self) -> None:
        logger.info("Shoonya WebSocket opened")
        self._connected = True
