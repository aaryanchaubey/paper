"""
Event type constants.

Naming convention: <domain>.<action>
These complement the existing events used in backend/core/events.py:
  trade_opened, trade_closed, signal_generated, signal_rejected,
  pnl_update, market_status
"""

# Order events (broker postback / WS)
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
