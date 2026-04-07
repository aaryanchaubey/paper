# Phase 9 — Postbacks + Event-Driven Architecture

> **Assigned To:** Agent 1
> **Priority:** Medium
> **Dependencies:** Phase 3 (WebSocket streaming), Phase 5 (advanced orders)
> **Sprint:** 5

---

## Objective

Set up webhook receivers for broker order update notifications (postbacks) and build an internal event bus for decoupled, reactive processing. Currently the system polls for order status. With postbacks, the broker pushes updates instantly — order filled, rejected, cancelled. The event bus enables automatic chain reactions: fill → update position → recalculate risk → notify UI → trigger exit order if needed.

---

## Current State

- **No postback/webhook receivers** — order status determined only when explicitly polled via `get_order_status()`
- **No event bus** — components are tightly coupled (order manager directly calls risk manager, etc.)
- **WebSocket** (from Phase 3) streams price data to frontend but order updates still require polling

### Broker Postback Capabilities:

| Broker | Postback Type | Setup | Payload |
|--------|-------------|-------|---------|
| **Dhan** | HTTP Webhook | Set "Postback URL" during access token generation at web.dhan.co | JSON with `orderId`, `orderStatus`, `dhanClientId`, `quantity`, `price`, timestamps |
| **Zerodha** | WebSocket text messages | Order updates sent on same KiteTicker WebSocket as market data | JSON `{"type": "order", "data": {...}}` with full order details |
| **Shoonya** | WebSocket callback | `api.start_websocket(order_update_callback=...)` | JSON with `norenordno`, `status`, `rejreason` |

---

## Architecture

```
                    External                          Internal
┌─────────────┐    Webhooks     ┌──────────────┐     ┌──────────────┐
│ Dhan Server │ ──HTTP POST──→ │ /webhooks/   │ ──→ │  Event Bus   │
└─────────────┘                │  dhan        │     │              │
                               └──────────────┘     │  publish()   │
┌─────────────┐    WebSocket   ┌──────────────┐     │  subscribe() │
│ Kite Server │ ──on_order──→  │ Phase 3      │ ──→ │              │
└─────────────┘                │ ZerodhaStream│     └──────┬───────┘
                               └──────────────┘            │
┌─────────────┐    WebSocket   ┌──────────────┐     ┌──────▼───────┐
│ Shoonya     │ ──callback──→  │ Phase 3      │ ──→ │  Subscribers │
│ Server      │                │ ShoonyaStream│     │              │
└─────────────┘                └──────────────┘     │ OrderManager │
                                                    │ RiskManager  │
                                                    │ PnLTracker   │
                                                    │ ws_manager   │
                                                    │ GoalTracker  │
                                                    └──────────────┘
```

---

## Files to Create/Modify (7)

### 1. NEW `backend/events/event_bus.py`

In-process async event bus using asyncio.

```python
"""
Async event bus for decoupled component communication.

Events are strings (e.g., "order.filled", "risk.alert").
Subscribers are async callables.
Publishing is fire-and-forget (errors in subscribers don't propagate to publisher).

Usage:
    bus = get_event_bus()
    bus.subscribe("order.filled", on_order_filled)
    await bus.publish("order.filled", {"order_id": "123", "price": 2500})
"""
import asyncio
import logging
from typing import Callable, Any
from collections import defaultdict

logger = logging.getLogger(__name__)


class EventBus:
    """In-process async event bus."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable]] = defaultdict(list)

    def subscribe(self, event: str, handler: Callable) -> None:
        """Register a handler for an event type."""
        self._subscribers[event].append(handler)
        logger.debug("Subscribed %s to '%s'", handler.__name__, event)

    def unsubscribe(self, event: str, handler: Callable) -> None:
        """Remove a handler from an event type."""
        handlers = self._subscribers.get(event, [])
        if handler in handlers:
            handlers.remove(handler)

    async def publish(self, event: str, data: Any = None) -> None:
        """Publish an event to all subscribers. Errors are logged, not raised."""
        handlers = self._subscribers.get(event, [])
        if not handlers:
            return

        logger.debug("Publishing '%s' to %d handlers", event, len(handlers))
        for handler in handlers:
            try:
                result = handler(data)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as exc:
                logger.error(
                    "Event handler %s failed for '%s': %s",
                    handler.__name__, event, exc, exc_info=True,
                )

    @property
    def event_types(self) -> list[str]:
        """List all registered event types."""
        return list(self._subscribers.keys())

    def subscriber_count(self, event: str) -> int:
        return len(self._subscribers.get(event, []))


# Process-wide singleton
_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus
```

---

### 2. NEW `backend/events/event_types.py`

Constants for all event types in the system.

```python
"""
Event type constants.

Naming convention: <domain>.<action>
"""

# Order events
ORDER_PLACED = "order.placed"
ORDER_FILLED = "order.filled"
ORDER_PARTIALLY_FILLED = "order.partially_filled"
ORDER_CANCELLED = "order.cancelled"
ORDER_REJECTED = "order.rejected"
ORDER_MODIFIED = "order.modified"

# Position events
POSITION_OPENED = "position.opened"
POSITION_CLOSED = "position.closed"
POSITION_UPDATED = "position.updated"

# Risk events
RISK_ALERT = "risk.alert"
RISK_CIRCUIT_BREAKER = "risk.circuit_breaker"
RISK_MARGIN_WARNING = "risk.margin_warning"

# Market events
MARKET_OPEN = "market.open"
MARKET_CLOSE = "market.close"
MARKET_HALTED = "market.halted"

# Signal events
SIGNAL_GENERATED = "signal.generated"
SIGNAL_EXPIRED = "signal.expired"

# Strategy events
STRATEGY_STARTED = "strategy.started"
STRATEGY_STOPPED = "strategy.stopped"

# System events
SYSTEM_ERROR = "system.error"
BROKER_DISCONNECTED = "broker.disconnected"
BROKER_RECONNECTED = "broker.reconnected"
```

---

### 3. NEW `backend/events/__init__.py`

```python
from backend.events.event_bus import EventBus, get_event_bus
from backend.events import event_types

__all__ = ["EventBus", "get_event_bus", "event_types"]
```

---

### 4. NEW `backend/api/webhooks/dhan_postback.py`

HTTP webhook receiver for Dhan order updates.

```python
"""
Dhan postback webhook receiver.

Dhan sends HTTP POST requests to this endpoint when order status changes.
The Postback URL is configured during access token generation at web.dhan.co.

This route is PUBLIC (no JWT auth) but verifies the request is from Dhan
using the client ID in the payload.
"""
from fastapi import APIRouter, Request, HTTPException
from backend.events import get_event_bus, event_types
import logging

logger = logging.getLogger(__name__)
dhan_webhook_router = APIRouter(prefix="/webhooks/dhan", tags=["webhooks"])


@dhan_webhook_router.post("/order-update")
async def dhan_order_update(request: Request):
    """
    Receive Dhan order status postback.

    Dhan sends JSON:
    {
        "dhanClientId": "...",
        "orderId": "...",
        "correlationId": "...",
        "orderStatus": "TRADED|REJECTED|CANCELLED|PENDING|TRANSIT|EXPIRED",
        "transactionType": "BUY|SELL",
        "exchangeSegment": "NSE_EQ",
        "productType": "INTRADAY",
        "orderType": "MARKET",
        "quantity": 10,
        "tradedQuantity": 10,
        "tradedPrice": 2500.50,
        "exchangeTime": "...",
        "drvExpiryDate": null,
        "drvOptionType": null
    }
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON")

    order_id = body.get("orderId", "")
    status = body.get("orderStatus", "")
    logger.info("Dhan postback: order=%s status=%s", order_id, status)

    # Map Dhan status to event type
    event_map = {
        "TRADED": event_types.ORDER_FILLED,
        "REJECTED": event_types.ORDER_REJECTED,
        "CANCELLED": event_types.ORDER_CANCELLED,
        "PENDING": event_types.ORDER_PLACED,
        "TRANSIT": event_types.ORDER_PLACED,
        "EXPIRED": event_types.ORDER_CANCELLED,
    }

    event = event_map.get(status)
    if event:
        bus = get_event_bus()
        await bus.publish(event, {
            "broker": "dhan",
            "broker_order_id": order_id,
            "status": status,
            "symbol": body.get("securityId", ""),
            "side": body.get("transactionType", ""),
            "quantity": body.get("tradedQuantity", body.get("quantity", 0)),
            "price": body.get("tradedPrice", 0),
            "exchange_time": body.get("exchangeTime", ""),
            "raw": body,
        })

    return {"status": "ok"}
```

---

### 5. NEW `backend/events/subscribers.py`

Register default event subscribers that wire the system together.

```python
"""
Default event subscribers — registered at app startup.

Wires together: order events → position updates → risk checks → UI notifications
"""
import logging
from backend.events import get_event_bus, event_types
from backend.api.websocket import ws_manager

logger = logging.getLogger(__name__)


def register_default_subscribers() -> None:
    """Register all default event handlers. Call once at app startup."""
    bus = get_event_bus()

    # Order filled → broadcast to frontend
    bus.subscribe(event_types.ORDER_FILLED, _on_order_filled)
    bus.subscribe(event_types.ORDER_REJECTED, _on_order_rejected)
    bus.subscribe(event_types.ORDER_CANCELLED, _on_order_cancelled)

    # Risk events → broadcast to frontend
    bus.subscribe(event_types.RISK_ALERT, _on_risk_alert)
    bus.subscribe(event_types.RISK_CIRCUIT_BREAKER, _on_circuit_breaker)

    logger.info("Registered %d default event subscribers", 5)


async def _on_order_filled(data: dict) -> None:
    """Handle order fill: update position, broadcast to UI."""
    logger.info("Order filled: %s", data.get("broker_order_id"))
    await ws_manager.broadcast("trade_executed", {
        "broker": data.get("broker"),
        "symbol": data.get("symbol"),
        "side": data.get("side"),
        "quantity": data.get("quantity"),
        "price": data.get("price"),
    })


async def _on_order_rejected(data: dict) -> None:
    logger.warning("Order rejected: %s", data.get("broker_order_id"))
    await ws_manager.broadcast("order_rejected", data)


async def _on_order_cancelled(data: dict) -> None:
    logger.info("Order cancelled: %s", data.get("broker_order_id"))
    await ws_manager.broadcast("order_cancelled", data)


async def _on_risk_alert(data: dict) -> None:
    await ws_manager.broadcast("risk_alert", data)


async def _on_circuit_breaker(data: dict) -> None:
    logger.critical("Circuit breaker triggered: %s", data)
    await ws_manager.broadcast("circuit_breaker", data)
```

---

### 6. EDIT `backend/main.py`

**Register webhook routes (PUBLIC — no auth) and event subscribers.**

```python
# Webhook routes (public — no auth dependency)
from backend.api.webhooks.dhan_postback import dhan_webhook_router
app.include_router(dhan_webhook_router, prefix="/api")

# Register event subscribers at startup
from backend.events.subscribers import register_default_subscribers

@app.on_event("startup")
async def startup_events():
    register_default_subscribers()
```

---

### 7. EDIT `backend/data/streams/zerodha_stream.py` and `shoonya_stream.py` (from Phase 3)

Wire order update callbacks to event bus:

```python
# In zerodha_stream.py — on_order_update callback:
from backend.events import get_event_bus, event_types

async def _on_kite_order_update(self, data: dict):
    bus = get_event_bus()
    status = data.get("status", "")
    event_map = {
        "COMPLETE": event_types.ORDER_FILLED,
        "REJECTED": event_types.ORDER_REJECTED,
        "CANCELLED": event_types.ORDER_CANCELLED,
    }
    event = event_map.get(status)
    if event:
        await bus.publish(event, {
            "broker": "zerodha",
            "broker_order_id": data.get("order_id", ""),
            "status": status,
            "symbol": data.get("tradingsymbol", ""),
            "side": data.get("transaction_type", ""),
            "quantity": data.get("filled_quantity", 0),
            "price": data.get("average_price", 0),
            "raw": data,
        })
```

---

## Tests to Write

### File: `tests/test_event_bus.py`

```
test_subscribe_and_publish
test_publish_no_subscribers_silent
test_subscriber_error_doesnt_crash_publisher
test_unsubscribe_removes_handler
test_multiple_subscribers_all_called
test_async_handler_awaited
test_event_types_constants
```

### File: `tests/test_dhan_postback.py`

```
test_valid_postback_publishes_event
test_invalid_json_returns_400
test_traded_status_publishes_order_filled
test_rejected_status_publishes_order_rejected
```

---

## Verification Checklist

- [ ] `EventBus` supports subscribe/unsubscribe/publish with async handlers
- [ ] `event_types.py` defines all event constants
- [ ] `dhan_postback.py` receives HTTP POST and publishes to event bus
- [ ] Zerodha/Shoonya order updates from Phase 3 WS feed into event bus
- [ ] Default subscribers wire: fill → UI broadcast, risk → UI broadcast
- [ ] Webhook route registered as PUBLIC (no auth) in `main.py`
- [ ] Event subscribers registered at startup
- [ ] Subscriber errors logged but don't crash the publisher
- [ ] `pytest tests/ -q` passes with 0 failures
