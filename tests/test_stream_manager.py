"""
Tests for Phase 3 — WebSocket Streaming infrastructure.

Tests StreamManager lifecycle, base stream classes, and the ws bridge.
Broker-specific streams are mocked (no real WS connections in tests).

Run with:
    pytest tests/test_stream_manager.py -v
"""
from __future__ import annotations

import asyncio

import pytest

from backend.data.streams.base_stream import BasePriceStream, BaseOrderStream
from backend.data.stream_manager import StreamManager


# ===========================================================================
# Mock stream implementations for testing
# ===========================================================================
class MockPriceStream(BasePriceStream):
    """In-memory mock price stream for testing."""

    def __init__(self, credentials, on_tick):
        super().__init__(credentials, on_tick)
        self.subscribed: list[str] = []
        self.unsubscribed: list[str] = []

    async def connect(self):
        self._connected = True

    async def disconnect(self):
        self._connected = False

    async def subscribe(self, symbols):
        self.subscribed.extend(symbols)

    async def unsubscribe(self, symbols):
        self.unsubscribed.extend(symbols)

    async def simulate_tick(self, tick: dict):
        """Simulate receiving a tick from the broker."""
        await self._on_tick(tick)


class MockOrderStream(BaseOrderStream):
    async def connect(self):
        self._connected = True

    async def disconnect(self):
        self._connected = False


# ===========================================================================
# StreamManager Tests
# ===========================================================================
class TestStreamManager:

    @pytest.mark.asyncio
    async def test_initial_state(self):
        mgr = StreamManager()
        assert mgr.is_running is False
        assert mgr.subscribed_symbols == set()
        assert mgr.broker_name == ""

    @pytest.mark.asyncio
    async def test_start_and_stop(self):
        mgr = StreamManager()
        mock_price = MockPriceStream({}, mgr._handle_tick)
        mock_order = MockOrderStream({}, mgr._handle_order)
        mgr._price_stream = mock_price
        mgr._order_stream = mock_order

        await mock_price.connect()
        await mock_order.connect()
        mgr._running = True
        mgr._broker_name = "test"

        assert mgr.is_running is True
        assert mock_price.is_connected is True
        assert mock_order.is_connected is True

        await mgr.stop()
        assert mgr.is_running is False

    @pytest.mark.asyncio
    async def test_subscribe_adds_symbols(self):
        mgr = StreamManager()
        mock_price = MockPriceStream({}, mgr._handle_tick)
        await mock_price.connect()
        mgr._price_stream = mock_price
        mgr._running = True

        await mgr.subscribe(["RELIANCE", "TCS"])
        assert "RELIANCE" in mgr.subscribed_symbols
        assert "TCS" in mgr.subscribed_symbols
        assert mock_price.subscribed == ["RELIANCE", "TCS"]

    @pytest.mark.asyncio
    async def test_unsubscribe_removes_symbols(self):
        mgr = StreamManager()
        mock_price = MockPriceStream({}, mgr._handle_tick)
        await mock_price.connect()
        mgr._price_stream = mock_price
        mgr._running = True

        await mgr.subscribe(["RELIANCE", "TCS", "INFY"])
        await mgr.unsubscribe(["TCS"])
        assert "TCS" not in mgr.subscribed_symbols
        assert "RELIANCE" in mgr.subscribed_symbols

    @pytest.mark.asyncio
    async def test_tick_callback_invoked(self):
        received = []

        async def on_tick(tick):
            received.append(tick)

        mgr = StreamManager()
        mgr._on_tick = on_tick
        mock_price = MockPriceStream({}, mgr._handle_tick)
        await mock_price.connect()
        mgr._price_stream = mock_price
        mgr._running = True

        await mock_price.simulate_tick({"symbol": "RELIANCE", "ltp": 2500.0})
        assert len(received) == 1
        assert received[0]["symbol"] == "RELIANCE"
        assert received[0]["ltp"] == 2500.0

    @pytest.mark.asyncio
    async def test_order_callback_invoked(self):
        received = []

        async def on_order(update):
            received.append(update)

        mgr = StreamManager()
        mgr._on_order_update = on_order
        await mgr._handle_order({"broker": "dhan", "status": "TRADED"})
        assert len(received) == 1

    @pytest.mark.asyncio
    async def test_is_running_flag(self):
        mgr = StreamManager()
        assert mgr.is_running is False
        mgr._running = True
        assert mgr.is_running is True

    @pytest.mark.asyncio
    async def test_stop_clears_subscriptions(self):
        mgr = StreamManager()
        mock_price = MockPriceStream({}, mgr._handle_tick)
        await mock_price.connect()
        mgr._price_stream = mock_price
        mgr._running = True

        await mgr.subscribe(["RELIANCE", "TCS"])
        assert len(mgr.subscribed_symbols) == 2

        await mgr.stop()
        assert len(mgr.subscribed_symbols) == 0

    @pytest.mark.asyncio
    async def test_subscribed_symbols_is_copy(self):
        mgr = StreamManager()
        mock_price = MockPriceStream({}, mgr._handle_tick)
        await mock_price.connect()
        mgr._price_stream = mock_price
        mgr._running = True

        await mgr.subscribe(["RELIANCE"])
        syms = mgr.subscribed_symbols
        syms.add("HACK")
        assert "HACK" not in mgr.subscribed_symbols

    @pytest.mark.asyncio
    async def test_no_tick_without_callback(self):
        """No error when on_tick is None."""
        mgr = StreamManager()
        mgr._on_tick = None
        await mgr._handle_tick({"symbol": "TEST"})  # should not raise


# ===========================================================================
# Base Stream Tests
# ===========================================================================
class TestBaseStreams:
    @pytest.mark.asyncio
    async def test_price_stream_connected_flag(self):
        mock = MockPriceStream({}, lambda t: None)
        assert mock.is_connected is False
        await mock.connect()
        assert mock.is_connected is True
        await mock.disconnect()
        assert mock.is_connected is False

    @pytest.mark.asyncio
    async def test_order_stream_connected_flag(self):
        mock = MockOrderStream({}, lambda u: None)
        assert mock.is_connected is False
        await mock.connect()
        assert mock.is_connected is True


# ===========================================================================
# WS Bridge Tests
# ===========================================================================
class TestWSBridge:
    @pytest.mark.asyncio
    async def test_on_market_tick_bridge(self):
        from backend.api.websocket import on_market_tick, ws_manager
        # No connected clients, should not error
        await on_market_tick({"symbol": "RELIANCE", "ltp": 2500.0})

    @pytest.mark.asyncio
    async def test_on_order_update_bridge(self):
        from backend.api.websocket import on_order_update, ws_manager
        await on_order_update({"broker": "dhan", "status": "TRADED"})


# ===========================================================================
# Singleton test
# ===========================================================================
class TestSingleton:
    def test_get_stream_manager_singleton(self):
        from backend.data.stream_manager import get_stream_manager
        a = get_stream_manager()
        b = get_stream_manager()
        assert a is b
