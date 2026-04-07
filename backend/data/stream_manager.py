"""
Unified streaming manager for real-time market data and order updates.

Manages lifecycle of broker WebSocket connections:
  - start/stop broker price and order streams
  - subscribe/unsubscribe to instrument symbols
  - Route ticks and order updates to registered callbacks

Usage:
    manager = get_stream_manager()
    await manager.start(broker_name="dhan", credentials={...})
    await manager.subscribe(["RELIANCE", "TCS", "INFY"])
    await manager.stop()
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from backend.data.streams.base_stream import BasePriceStream, BaseOrderStream

logger = logging.getLogger(__name__)


class StreamManager:
    """Manages lifecycle of broker WebSocket connections."""

    def __init__(self) -> None:
        self._price_stream: Optional[BasePriceStream] = None
        self._order_stream: Optional[BaseOrderStream] = None
        self._running = False
        self._broker_name: str = ""
        self._on_tick: Optional[Callable] = None
        self._on_order_update: Optional[Callable] = None
        self._subscribed_symbols: set[str] = set()

    async def start(
        self,
        broker_name: str,
        credentials: dict,
        on_tick: Optional[Callable] = None,
        on_order_update: Optional[Callable] = None,
    ) -> None:
        """Start WebSocket connections for the given broker."""
        if self._running:
            logger.warning("StreamManager already running, stopping first")
            await self.stop()

        self._broker_name = broker_name
        self._on_tick = on_tick
        self._on_order_update = on_order_update

        if broker_name == "dhan":
            from backend.data.streams.dhan_stream import DhanPriceStream, DhanOrderStream
            self._price_stream = DhanPriceStream(credentials, self._handle_tick)
            self._order_stream = DhanOrderStream(credentials, self._handle_order)
        elif broker_name == "zerodha":
            from backend.data.streams.zerodha_stream import ZerodhaPriceStream
            self._price_stream = ZerodhaPriceStream(credentials, self._handle_tick)
            # Zerodha sends order updates on same WS — handled inside ZerodhaPriceStream
        elif broker_name == "shoonya":
            from backend.data.streams.shoonya_stream import ShoonyaPriceStream
            self._price_stream = ShoonyaPriceStream(credentials, self._handle_tick)
        else:
            logger.warning("No streaming support for broker: %s", broker_name)
            return

        if self._price_stream:
            await self._price_stream.connect()
        if self._order_stream:
            await self._order_stream.connect()

        self._running = True
        logger.info("StreamManager started for %s", broker_name)

    async def stop(self) -> None:
        """Disconnect all WebSocket connections."""
        if self._price_stream:
            await self._price_stream.disconnect()
            self._price_stream = None
        if self._order_stream:
            await self._order_stream.disconnect()
            self._order_stream = None
        self._running = False
        self._subscribed_symbols.clear()
        logger.info("StreamManager stopped")

    async def subscribe(self, symbols: list[str]) -> None:
        """Subscribe to price ticks for given symbols."""
        if self._price_stream and self._price_stream.is_connected:
            await self._price_stream.subscribe(symbols)
            self._subscribed_symbols.update(symbols)
            logger.info("Subscribed to %d symbols (total: %d)", len(symbols), len(self._subscribed_symbols))

    async def unsubscribe(self, symbols: list[str]) -> None:
        """Unsubscribe from price ticks."""
        if self._price_stream and self._price_stream.is_connected:
            await self._price_stream.unsubscribe(symbols)
            self._subscribed_symbols -= set(symbols)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def broker_name(self) -> str:
        return self._broker_name

    @property
    def subscribed_symbols(self) -> set[str]:
        return self._subscribed_symbols.copy()

    async def _handle_tick(self, tick: dict) -> None:
        """Process incoming price tick and forward to callback."""
        if self._on_tick:
            try:
                result = self._on_tick(tick)
                if hasattr(result, "__await__"):
                    await result
            except Exception as exc:
                logger.error("Tick callback error: %s", exc)

    async def _handle_order(self, update: dict) -> None:
        """Process incoming order status update."""
        if self._on_order_update:
            try:
                result = self._on_order_update(update)
                if hasattr(result, "__await__"):
                    await result
            except Exception as exc:
                logger.error("Order update callback error: %s", exc)


# Process-wide singleton
_stream_manager: StreamManager | None = None


def get_stream_manager() -> StreamManager:
    global _stream_manager
    if _stream_manager is None:
        _stream_manager = StreamManager()
    return _stream_manager
