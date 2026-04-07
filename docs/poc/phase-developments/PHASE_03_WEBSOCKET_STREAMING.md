# Phase 3 — WebSocket / Real-time Streaming

> **Assigned To:** Agent 1
> **Priority:** Critical
> **Dependencies:** Phase 2 (broker data adapters must exist)
> **Sprint:** 2

---

## Objective

Connect to each broker's WebSocket API for live price ticks and order updates. Pipe real-time data into the existing internal `ConnectionManager` (`backend/api/websocket.py`) so the React frontend receives sub-second price updates instead of polling yfinance every 30 seconds.

---

## Current State

### `backend/api/websocket.py` (75 lines)
- `ConnectionManager` class — manages frontend WS connections
- `broadcast(event, data)` — sends JSON to all connected frontend clients
- Events: `pnl_update`, `trade_executed`, `position_update`, `signal_generated`, `risk_alert`, `market_status`
- **No broker WebSocket connections exist** — this is frontend-only broadcast

### Broker WebSocket APIs Available:

| Broker | WS URL | Instruments | Modes |
|--------|--------|-------------|-------|
| **Dhan** | `wss://api-feed.dhan.co?version=2&token=...&clientId=...&authType=2` | 5 connections × 5000 each | Ticker (LTP), Quote (full trade data), Full (market depth + OI) |
| **Dhan Orders** | `wss://api-order-update.dhan.co` | N/A | Real-time order status changes |
| **Zerodha** | `wss://ws.kite.trade?api_key=...&access_token=...` | 3000 per connection | `ltp` (8 bytes), `quote` (44 bytes), `full` (184 bytes) |
| **Shoonya** | `wss://api.shoonya.com/NorenWSTP/` | Via `api.start_websocket()` | tick data + order updates via callbacks |

---

## Architecture

```
┌──────────────────────────────────────────────────────┐
│                  StreamManager                        │
│   start() / stop() / subscribe() / unsubscribe()     │
└──────────┬───────────────────────┬───────────────────┘
           │                       │
    ┌──────▼──────┐         ┌──────▼──────┐
    │ Price Stream │         │ Order Stream │
    │ (market data)│         │ (fills/status)│
    └──────┬──────┘         └──────┬──────┘
           │                       │
    ┌──────▼──────┐         ┌──────▼──────┐
    │ Broker WS   │         │ Broker WS   │
    │ Connection  │         │ Connection  │
    └──────┬──────┘         └──────┬──────┘
           │                       │
           ▼                       ▼
    ┌──────────────┐        ┌──────────────┐
    │ ws_manager   │        │ order_manager │
    │ .broadcast() │        │ .on_fill()   │
    │ → frontend   │        │ → Trade DB   │
    └──────────────┘        └──────────────┘
```

---

## Files to Create/Modify (8)

### 1. NEW `backend/data/stream_manager.py`

Central orchestrator that manages broker WebSocket connections.

```python
"""
Unified streaming manager for real-time market data and order updates.

Usage:
    manager = StreamManager()
    await manager.start(broker_name="dhan", credentials={...})
    await manager.subscribe(["RELIANCE", "TCS", "INFY"])
    # Ticks flow to on_tick callback → ws_manager.broadcast → frontend
    await manager.stop()
"""
import logging
import asyncio
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class StreamManager:
    """Manages lifecycle of broker WebSocket connections."""

    def __init__(self) -> None:
        self._price_stream: Optional[BasePriceStream] = None
        self._order_stream: Optional[BaseOrderStream] = None
        self._running = False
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
        self._on_tick = on_tick
        self._on_order_update = on_order_update

        if broker_name == "dhan":
            from backend.data.streams.dhan_stream import DhanPriceStream, DhanOrderStream
            self._price_stream = DhanPriceStream(credentials, self._handle_tick)
            self._order_stream = DhanOrderStream(credentials, self._handle_order)
        elif broker_name == "zerodha":
            from backend.data.streams.zerodha_stream import ZerodhaPriceStream
            self._price_stream = ZerodhaPriceStream(credentials, self._handle_tick)
            # Zerodha sends order updates on same WS connection
        elif broker_name == "shoonya":
            from backend.data.streams.shoonya_stream import ShoonyaPriceStream
            self._price_stream = ShoonyaPriceStream(credentials, self._handle_tick)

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
        if self._order_stream:
            await self._order_stream.disconnect()
        self._running = False

    async def subscribe(self, symbols: list[str]) -> None:
        """Subscribe to price ticks for given symbols."""
        if self._price_stream:
            await self._price_stream.subscribe(symbols)
            self._subscribed_symbols.update(symbols)

    async def unsubscribe(self, symbols: list[str]) -> None:
        if self._price_stream:
            await self._price_stream.unsubscribe(symbols)
            self._subscribed_symbols -= set(symbols)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def subscribed_symbols(self) -> set[str]:
        return self._subscribed_symbols.copy()

    async def _handle_tick(self, tick: dict) -> None:
        """Process incoming price tick."""
        if self._on_tick:
            await self._on_tick(tick)

    async def _handle_order(self, update: dict) -> None:
        """Process incoming order status update."""
        if self._on_order_update:
            await self._on_order_update(update)
```

---

### 2. NEW `backend/data/streams/base_stream.py`

```python
"""Base classes for broker WebSocket streams."""
from abc import ABC, abstractmethod
from typing import Callable

class BasePriceStream(ABC):
    """Interface for broker price tick WebSocket."""

    def __init__(self, credentials: dict, on_tick: Callable):
        self._credentials = credentials
        self._on_tick = on_tick

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def disconnect(self) -> None: ...

    @abstractmethod
    async def subscribe(self, symbols: list[str]) -> None: ...

    @abstractmethod
    async def unsubscribe(self, symbols: list[str]) -> None: ...


class BaseOrderStream(ABC):
    """Interface for broker order update WebSocket."""

    def __init__(self, credentials: dict, on_update: Callable):
        self._credentials = credentials
        self._on_update = on_update

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def disconnect(self) -> None: ...
```

---

### 3. NEW `backend/data/streams/dhan_stream.py`

**Dhan Market Feed WebSocket:**
- URL: `wss://api-feed.dhan.co?version=2&token={token}&clientId={clientId}&authType=2`
- Subscribe: Send JSON `{"RequestCode": 15, "InstrumentCount": N, "InstrumentList": [{"ExchangeSegment": "NSE_EQ", "SecurityId": "..."}]}`
- Disconnect: `{"RequestCode": 12}`
- Receives binary packets: Ticker (Code 2), Quote (Code 4), Full (Code 8)
- Ping/pong: server pings every 10s, auto-close after 40s without pong
- Max: 5 connections × 5000 instruments each

**Dhan Order Update WebSocket:**
- URL: `wss://api-order-update.dhan.co`
- Auth message: `{"LoginReq": {"MsgCode": 42, "ClientId": "...", "Token": "...", "UserType": "SELF"}}`
- Receives JSON order updates with `orderId`, `orderStatus`, `quantity`, `price`

**Implementation notes:**
- Use `websockets` library (async Python WebSocket client)
- Parse Dhan binary packets using `struct.unpack` — format is documented in Dhan docs
- Map `SecurityId` back to trading symbol using instrument master from Phase 2
- Normalize tick to: `{"symbol": "RELIANCE", "ltp": 2500.50, "volume": 12345, "oi": 0, "timestamp": "..."}`

---

### 4. NEW `backend/data/streams/zerodha_stream.py`

**Kite WebSocket:**
- URL: `wss://ws.kite.trade?api_key={key}&access_token={token}`
- Subscribe: `{"a": "subscribe", "v": [408065, 884737]}`
- Mode: `{"a": "mode", "v": ["full", [408065, 884737]]}`
- Modes: `ltp` (8 bytes), `quote` (44 bytes), `full` (184 bytes with depth)
- Max: 3000 instruments, 3 connections per API key
- Receives binary market data + JSON text messages for order postbacks

**Implementation notes:**
- Use `kiteconnect.KiteTicker` wrapper (handles binary parsing, reconnection)
- KiteTicker provides callbacks: `on_ticks`, `on_connect`, `on_close`, `on_error`, `on_order_update`
- `on_ticks` receives parsed dicts with `last_price`, `volume`, `oi`, `depth`, etc.
- Run KiteTicker in a separate thread via `asyncio.to_thread` since it uses its own event loop
- Map `instrument_token` to symbol using instrument cache from Phase 2

---

### 5. NEW `backend/data/streams/shoonya_stream.py`

**Shoonya WebSocket:**
- Connection: `api.start_websocket(order_update_callback, subscribe_callback, socket_open_callback)`
- Subscribe: `api.subscribe("NSE|26000#NSE|26009")` (exchange|token format)
- Callbacks: `on_order_update(msg)`, `subscribe_callback(msg)`
- Receives JSON tick data with fields: `lp` (LTP), `v` (volume), `oi`, `h`, `l`, `o`, `c`

**Implementation notes:**
- Shoonya SDK manages its own WebSocket internally
- Run `api.start_websocket()` in a thread
- Callbacks are invoked from the SDK's thread — use `asyncio.run_coroutine_threadsafe` to bridge to async

---

### 6. NEW `backend/data/streams/__init__.py`

```python
"""Broker WebSocket stream implementations."""
```

---

### 7. EDIT `backend/api/websocket.py`

**Wire StreamManager output into frontend broadcast.**

Add after `ws_manager = ConnectionManager()`:

```python
from backend.data.stream_manager import StreamManager

stream_manager = StreamManager()


async def on_market_tick(tick: dict) -> None:
    """Bridge: broker WS tick → frontend WS broadcast."""
    await ws_manager.broadcast("price_update", tick)


async def on_order_update(update: dict) -> None:
    """Bridge: broker order WS → frontend WS broadcast."""
    await ws_manager.broadcast("order_update", update)
```

Add API endpoints for stream control:
```python
# POST /ws/stream/start — start broker streaming
# POST /ws/stream/stop — stop streaming
# POST /ws/stream/subscribe — subscribe symbols
# POST /ws/stream/unsubscribe — unsubscribe symbols
# GET  /ws/stream/status — return is_running, subscribed_symbols count
```

---

### 8. EDIT `backend/core/scheduler.py`

**Start/stop streaming aligned with market hours:**
- Pre-market (09:00 IST): Start stream, subscribe to watchlist + strategy symbols
- Market close (15:30 IST): Stop streaming
- Subscribe/unsubscribe dynamically when strategies are enabled/disabled

Add to scheduled jobs:
```python
async def _start_market_stream(self):
    """Start broker streaming at market open."""
    # Only if live broker is configured
    brokers = get_active_brokers()
    if brokers.get("live"):
        broker = brokers["live"]
        name = broker.get_capabilities().name
        creds = {...}  # from broker_credentials table
        await stream_manager.start(name, creds, on_tick=on_market_tick, on_order_update=on_order_update)
        # Subscribe to active strategy symbols
        symbols = self._get_active_symbols()
        await stream_manager.subscribe(symbols)

async def _stop_market_stream(self):
    """Stop broker streaming at market close."""
    await stream_manager.stop()
```

---

## Tick Data Schema (Normalized)

All broker ticks are normalized to this format before broadcasting:

```python
{
    "symbol": "RELIANCE",          # Trading symbol
    "ltp": 2500.50,                # Last traded price
    "open": 2490.00,               # Day open
    "high": 2510.00,               # Day high
    "low": 2485.00,                # Day low
    "close": 2492.00,              # Previous close
    "volume": 1234567,             # Day volume
    "oi": 0,                       # Open interest (F&O)
    "bid": 2500.45,                # Best bid
    "ask": 2500.55,                # Best ask
    "timestamp": "2026-02-25T10:30:00+05:30",
    "source": "dhan"               # Broker name
}
```

---

## Tests to Write

### File: `tests/test_stream_manager.py`

```
test_start_creates_price_stream
test_stop_disconnects_all
test_subscribe_adds_symbols
test_unsubscribe_removes_symbols
test_tick_callback_invoked
test_order_callback_invoked
test_is_running_flag
```

### File: `tests/test_dhan_stream.py` (mock websocket)
### File: `tests/test_zerodha_stream.py` (mock KiteTicker)
### File: `tests/test_shoonya_stream.py` (mock SDK websocket)

---

## Verification Checklist

- [ ] `StreamManager` can start/stop/subscribe/unsubscribe
- [ ] `DhanPriceStream` connects to `wss://api-feed.dhan.co` and parses binary packets
- [ ] `DhanOrderStream` connects to `wss://api-order-update.dhan.co`
- [ ] `ZerodhaPriceStream` wraps `KiteTicker` with proper thread bridging
- [ ] `ShoonyaPriceStream` uses `api.start_websocket()` with callback bridging
- [ ] Ticks normalized to standard schema before broadcast
- [ ] `ws_manager.broadcast("price_update", tick)` called on each tick
- [ ] `ws_manager.broadcast("order_update", update)` called on order changes
- [ ] Scheduler starts stream at 09:00 IST, stops at 15:30 IST
- [ ] `pytest tests/ -q` passes with 0 failures
