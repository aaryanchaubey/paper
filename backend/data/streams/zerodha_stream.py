"""
Zerodha Kite WebSocket stream.

Uses the kiteconnect.KiteTicker wrapper which handles:
  - Binary packet parsing (ltp/quote/full modes)
  - Auto-reconnection
  - Heartbeat ping/pong
  - Order postbacks (text messages on same connection)

KiteTicker runs its own event loop in a thread.
We bridge callbacks to asyncio using run_coroutine_threadsafe.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

from backend.data.streams.base_stream import BasePriceStream

logger = logging.getLogger(__name__)


class ZerodhaPriceStream(BasePriceStream):
    """Kite WebSocket client wrapping KiteTicker."""

    def __init__(self, credentials: dict, on_tick: Callable) -> None:
        super().__init__(credentials, on_tick)
        self._ticker = None
        self._thread = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subscribed_tokens: set[int] = set()
        self._on_order_callback: Optional[Callable] = None

    def set_order_callback(self, callback: Callable) -> None:
        """Set callback for order updates received on the same WS."""
        self._on_order_callback = callback

    async def connect(self) -> None:
        try:
            from kiteconnect import KiteTicker

            api_key = self._credentials.get("api_key", "")
            access_token = self._credentials.get("access_token", "")

            self._ticker = KiteTicker(api_key, access_token)
            self._loop = asyncio.get_event_loop()

            self._ticker.on_ticks = self._on_ticks_sync
            self._ticker.on_connect = self._on_connect_sync
            self._ticker.on_close = self._on_close_sync
            self._ticker.on_error = self._on_error_sync
            self._ticker.on_order_update = self._on_order_sync

            # Run ticker in a background thread (it blocks)
            self._thread = asyncio.get_event_loop().run_in_executor(
                None, self._ticker.connect, True  # threaded=True
            )
            self._connected = True
            logger.info("Zerodha price stream started")
        except ImportError:
            logger.error("kiteconnect not installed for streaming")
            self._connected = False
        except Exception as exc:
            logger.error("Zerodha stream connect failed: %s", exc)
            self._connected = False

    async def disconnect(self) -> None:
        if self._ticker:
            try:
                self._ticker.close()
            except Exception:
                pass
        self._connected = False
        self._subscribed_tokens.clear()
        logger.info("Zerodha price stream disconnected")

    async def subscribe(self, symbols: list[str]) -> None:
        """Subscribe by instrument tokens (symbols must be numeric tokens for Kite)."""
        if not self._ticker:
            return
        tokens = []
        for s in symbols:
            try:
                tokens.append(int(s))
            except ValueError:
                logger.warning("Kite subscribe requires instrument tokens, got: %s", s)
        if tokens:
            self._ticker.subscribe(tokens)
            self._ticker.set_mode(self._ticker.MODE_QUOTE, tokens)
            self._subscribed_tokens.update(tokens)

    async def unsubscribe(self, symbols: list[str]) -> None:
        if not self._ticker:
            return
        tokens = []
        for s in symbols:
            try:
                tokens.append(int(s))
            except ValueError:
                pass
        if tokens:
            self._ticker.unsubscribe(tokens)
            self._subscribed_tokens -= set(tokens)

    # ---- Sync callbacks (called from KiteTicker's thread) ----
    def _on_ticks_sync(self, ws, ticks: list) -> None:
        """Called by KiteTicker on market data — bridge to async."""
        for tick in ticks:
            normalized = {
                "symbol": str(tick.get("instrument_token", "")),
                "ltp": tick.get("last_price", 0),
                "open": tick.get("ohlc", {}).get("open", 0),
                "high": tick.get("ohlc", {}).get("high", 0),
                "low": tick.get("ohlc", {}).get("low", 0),
                "close": tick.get("ohlc", {}).get("close", 0),
                "volume": tick.get("volume_traded", tick.get("volume", 0)),
                "oi": tick.get("oi", 0),
                "source": "zerodha",
            }
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self._on_tick(normalized), self._loop
                )

    def _on_connect_sync(self, ws, response) -> None:
        logger.info("Kite WS connected: %s", response)

    def _on_close_sync(self, ws, code, reason) -> None:
        logger.warning("Kite WS closed: code=%s reason=%s", code, reason)
        self._connected = False

    def _on_error_sync(self, ws, code, reason) -> None:
        logger.error("Kite WS error: code=%s reason=%s", code, reason)

    def _on_order_sync(self, ws, data) -> None:
        """Order update postback on same WS connection."""
        if not self._loop or not self._loop.is_running():
            return

        update = {
            "broker": "zerodha",
            "broker_order_id": data.get("order_id", ""),
            "status": data.get("status", ""),
            "symbol": data.get("tradingsymbol", ""),
            "side": data.get("transaction_type", ""),
            "quantity": data.get("filled_quantity", 0),
            "price": data.get("average_price", 0),
            "raw": data,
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
