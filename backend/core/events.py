"""
Event Bus — publish/subscribe for trade lifecycle events.

Decouples business logic (order_manager, engine) from presentation (WebSocket, Telegram).
Subscribers register handlers; publishers fire events without knowing who listens.

Events:
- signal_generated: A strategy produced a signal
- signal_rejected: RiskManager rejected a signal
- trade_opened: A new trade was executed
- trade_closed: A trade was closed (SL/target/EOD)
- pnl_update: P&L snapshot updated
- market_status: Market state changed (pre-market/open/closed)

Usage:
    from backend.core.events import event_bus

    # Subscribe (at app startup)
    event_bus.subscribe("trade_opened", my_handler)

    # Publish (from order_manager, engine, etc.)
    await event_bus.publish("trade_opened", trade_data)
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)

Handler = Callable[[dict], Coroutine[Any, Any, None]]


class EventBus:
    """Async event bus with topic-based pub/sub."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, event: str, handler: Handler) -> None:
        """Register a handler for an event type."""
        self._subscribers[event].append(handler)
        logger.debug("EventBus: subscribed %s to '%s'", handler.__name__, event)

    def unsubscribe(self, event: str, handler: Handler) -> None:
        """Remove a handler."""
        handlers = self._subscribers.get(event, [])
        if handler in handlers:
            handlers.remove(handler)

    async def publish(self, event: str, data: dict) -> None:
        """
        Fire an event to all subscribers. Errors in handlers are logged but don't
        prevent other handlers from running.
        """
        handlers = self._subscribers.get(event, [])
        for handler in handlers:
            try:
                await handler(data)
            except Exception:
                logger.warning(
                    "EventBus: handler %s failed for event '%s'",
                    handler.__name__, event,
                    exc_info=True,
                )

    @property
    def subscriber_count(self) -> dict[str, int]:
        return {event: len(handlers) for event, handlers in self._subscribers.items()}


# Module-level singleton
event_bus = EventBus()


# ---------------------------------------------------------------------------
# Default subscribers — wire WebSocket + Telegram + signal cache
# Called once at app startup.
# ---------------------------------------------------------------------------

def setup_default_subscribers() -> None:
    """Register the default event handlers. Call once at startup."""

    async def _ws_broadcast(data: dict) -> None:
        """Forward event to all WebSocket clients."""
        from backend.api.websocket import ws_manager
        event = data.get("_event", "")
        payload = {k: v for k, v in data.items() if k != "_event"}
        await ws_manager.broadcast(event, payload)

    async def _telegram_trade_entry(data: dict) -> None:
        """Send Telegram alert on trade entry."""
        from backend.core.notifier import get_notifier
        notifier = await get_notifier()
        if notifier.enabled:
            await notifier.send_trade_entry(data)

    async def _telegram_trade_exit(data: dict) -> None:
        """Send Telegram alert on trade exit."""
        from backend.core.notifier import get_notifier
        notifier = await get_notifier()
        if notifier.enabled:
            await notifier.send_trade_exit(data)

    async def _record_signal(data: dict) -> None:
        """Cache signal for the /strategies/{name}/signals endpoint."""
        from backend.api.strategies import record_signal
        strategy_name = data.get("strategy", "")
        record_signal(strategy_name, data)

    async def _telegram_risk_alert(data: dict) -> None:
        """Send Telegram alert on risk rejection."""
        from backend.core.notifier import get_notifier
        notifier = await get_notifier()
        if notifier.enabled:
            await notifier.send_risk_alert(data)

    async def _auto_trade_review(data: dict) -> None:
        """Auto-generate LLM trade review and persist to DB on trade close."""
        trade_id = data.get("trade_id")
        if not trade_id:
            return
        try:
            from backend.analysis.ai_insights import get_trade_review
            review = await get_trade_review(trade_id)
            if review:
                # Persist review to Trade.llm_review column
                from backend.db.factory import get_session_factory
                from backend.db.models import Trade
                from sqlalchemy import select

                factory = get_session_factory()
                async with factory() as session:
                    result = await session.execute(
                        select(Trade).where(Trade.trade_id == trade_id)
                    )
                    trade = result.scalar_one_or_none()
                    if trade:
                        trade.llm_review = review.model_dump()
                        await session.commit()
                        logger.info("LLM review saved for trade %s: %s", trade_id, review.verdict)
        except Exception:
            logger.debug("Auto trade review failed for %s", trade_id, exc_info=True)

    # --- Phase 9: Order postback event subscribers ---
    async def _on_order_filled(data: dict) -> None:
        """Handle broker order fill notification → broadcast to UI."""
        logger.info("Order filled via postback: %s", data.get("broker_order_id"))
        from backend.api.websocket import ws_manager
        await ws_manager.broadcast("trade_executed", {
            "broker": data.get("broker"),
            "symbol": data.get("symbol"),
            "side": data.get("side"),
            "quantity": data.get("quantity"),
            "price": data.get("price"),
        })

    async def _on_order_rejected(data: dict) -> None:
        logger.warning("Order rejected via postback: %s", data.get("broker_order_id"))
        from backend.api.websocket import ws_manager
        await ws_manager.broadcast("order_rejected", data)

    async def _on_order_cancelled(data: dict) -> None:
        logger.info("Order cancelled via postback: %s", data.get("broker_order_id"))
        from backend.api.websocket import ws_manager
        await ws_manager.broadcast("order_cancelled", data)

    async def _on_risk_alert_broadcast(data: dict) -> None:
        from backend.api.websocket import ws_manager
        await ws_manager.broadcast("risk_alert", data)

    async def _on_circuit_breaker(data: dict) -> None:
        logger.critical("Circuit breaker triggered: %s", data)
        from backend.api.websocket import ws_manager
        await ws_manager.broadcast("circuit_breaker", data)

    # Wire subscriptions
    event_bus.subscribe("trade_opened", _ws_broadcast)
    event_bus.subscribe("trade_opened", _telegram_trade_entry)
    event_bus.subscribe("trade_closed", _ws_broadcast)
    event_bus.subscribe("trade_closed", _telegram_trade_exit)
    event_bus.subscribe("trade_closed", _auto_trade_review)
    event_bus.subscribe("signal_generated", _ws_broadcast)
    event_bus.subscribe("signal_generated", _record_signal)
    event_bus.subscribe("signal_rejected", _ws_broadcast)
    event_bus.subscribe("signal_rejected", _telegram_risk_alert)
    event_bus.subscribe("pnl_update", _ws_broadcast)
    event_bus.subscribe("market_status", _ws_broadcast)

    # Phase 9 — broker postback / order event subscriptions
    from backend.events import event_types
    event_bus.subscribe(event_types.ORDER_FILLED, _on_order_filled)
    event_bus.subscribe(event_types.ORDER_REJECTED, _on_order_rejected)
    event_bus.subscribe(event_types.ORDER_CANCELLED, _on_order_cancelled)
    event_bus.subscribe(event_types.RISK_ALERT, _on_risk_alert_broadcast)
    event_bus.subscribe(event_types.RISK_CIRCUIT_BREAKER, _on_circuit_breaker)

    logger.info("EventBus: %d default subscribers registered", sum(
        len(h) for h in event_bus._subscribers.values()
    ))
