"""
Order Manager — orchestrates the full order lifecycle.

Responsibilities:
- Execute approved signals via the broker
- Store trades in the database
- Monitor open positions for exit conditions
- Coordinate with WebSocket for real-time updates

Brokerage accounting:
- Paper broker does NOT deduct brokerage from capital — it only tracks trade value.
- Brokerage is recorded in the Trade DB row (Rs.20 entry + Rs.20 exit = Rs.40 total).
- net_pnl = gross_pnl - total_brokerage. This is the single source of truth.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.brokers.base import BaseBroker, OrderSide, OrderType
from backend.core.charges import get_calculator
from backend.core.events import event_bus
from backend.core.risk_manager import RiskManager, RiskResult
from backend.db.models import Trade
from backend.strategies.base import Signal

logger = logging.getLogger(__name__)


class OrderManager:
    """Manages the full trade lifecycle from signal to close."""

    def __init__(
        self,
        broker: BaseBroker,
        risk_manager: RiskManager,
        mode: str = "paper",
    ) -> None:
        self.broker = broker
        self.risk_manager = risk_manager
        self.mode = mode

    async def execute_signal(
        self, signal: Signal, db: AsyncSession
    ) -> Optional[dict]:
        """
        Execute a validated signal: risk check -> place order -> store trade.

        Returns trade dict on success, None on rejection.
        """
        # Validate through risk manager
        result: RiskResult = self.risk_manager.validate_signal(signal)
        if not result.approved:
            logger.info(
                "Signal rejected [%s %s]: %s",
                signal.action, signal.symbol, result.reason,
            )
            return None

        quantity = result.quantity
        side = OrderSide.BUY if signal.action == "BUY" else OrderSide.SELL

        # Place order via broker
        order = await self.broker.place_order(
            symbol=signal.symbol,
            side=side,
            quantity=quantity,
            order_type=OrderType.MARKET,
            price=signal.price,
        )

        if order.status.value in ("REJECTED", "CANCELLED"):
            logger.warning(
                "Order rejected by broker [%s %s]: %s",
                signal.action, signal.symbol, order.message,
            )
            return None

        # Store trade in DB
        trade_id = f"{self.mode.upper()}-{uuid.uuid4().hex[:12].upper()}"
        trade = Trade(
            trade_id=trade_id,
            mode=self.mode,
            symbol=signal.symbol,
            strategy=signal.strategy,
            side=signal.action,
            quantity=quantity,
            entry_price=Decimal(str(order.filled_price or signal.price)),
            stop_loss=Decimal(str(signal.stop_loss)) if signal.stop_loss else None,
            target=Decimal(str(signal.target)) if signal.target else None,
            entry_time=datetime.now(timezone.utc),
            status="open",
            signal_confidence=signal.confidence,
            broker_order_id=order.broker_order_id or order.order_id,
            brokerage=get_calculator().entry_brokerage(),
        )
        db.add(trade)
        await db.flush()

        logger.info(
            "Trade executed: %s %s %d x %s @ %.2f [%s]",
            self.mode, signal.action, quantity, signal.symbol,
            float(trade.entry_price), trade_id,
        )

        trade_result = {
            "trade_id": trade_id,
            "mode": self.mode,
            "symbol": signal.symbol,
            "side": signal.action,
            "quantity": quantity,
            "price": float(trade.entry_price),
            "stop_loss": float(trade.stop_loss) if trade.stop_loss else None,
            "target": float(trade.target) if trade.target else None,
            "strategy": signal.strategy,
            "confidence": signal.confidence,
        }

        # Publish trade_opened event (WS broadcast + Telegram via event bus)
        await event_bus.publish("trade_opened", {
            "_event": "trade_executed",
            **trade_result,
        })

        return trade_result

    async def close_trade(
        self,
        trade_id: str,
        exit_price: float,
        exit_reason: str,
        db: AsyncSession,
    ) -> Optional[dict]:
        """
        Close an open trade: place exit order, update DB record.

        Returns updated trade dict or None if trade not found.
        """
        result = await db.execute(
            select(Trade).where(Trade.trade_id == trade_id, Trade.status == "open")
        )
        trade = result.scalar_one_or_none()
        if trade is None:
            logger.warning("Trade %s not found or already closed", trade_id)
            return None

        # Place exit order
        exit_side = OrderSide.SELL if trade.side == "BUY" else OrderSide.BUY
        order = await self.broker.place_order(
            symbol=trade.symbol,
            side=exit_side,
            quantity=trade.quantity,
            order_type=OrderType.MARKET,
            price=exit_price,
        )

        actual_exit = order.filled_price or exit_price

        # Calculate P&L
        entry = float(trade.entry_price)
        if trade.side == "BUY":
            pnl = (actual_exit - entry) * trade.quantity
        else:
            pnl = (entry - actual_exit) * trade.quantity

        # Brokerage: entry leg (already stored) + exit leg
        calc = get_calculator()
        brokerage = float(trade.brokerage or 0) + float(calc.exit_brokerage())
        net_pnl = pnl - brokerage
        # Use net_pnl for percentage so the number displayed matches the P&L figure
        trade_value = entry * trade.quantity
        pnl_pct = (net_pnl / trade_value) * 100 if trade_value > 0 else 0

        # Update trade record
        trade.exit_price = Decimal(str(actual_exit))
        trade.exit_time = datetime.now(timezone.utc)
        trade.status = "closed"
        trade.pnl = Decimal(str(round(pnl, 2)))
        trade.pnl_pct = round(pnl_pct, 2)
        trade.brokerage = Decimal(str(round(brokerage, 2)))
        trade.net_pnl = Decimal(str(round(net_pnl, 2)))
        trade.exit_reason = exit_reason
        await db.flush()

        # Update risk manager
        self.risk_manager.update_pnl(net_pnl)

        logger.info(
            "Trade closed: %s %s pnl=%.2f net=%.2f reason=%s",
            trade_id, trade.symbol, pnl, net_pnl, exit_reason,
        )

        result_dict = {
            "trade_id": trade_id,
            "symbol": trade.symbol,
            "side": trade.side,
            "quantity": trade.quantity,
            "entry_price": entry,
            "exit_price": actual_exit,
            "pnl": round(pnl, 2),
            "net_pnl": round(net_pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            "exit_reason": exit_reason,
            "mode": self.mode,
        }

        # Publish trade_closed event (WS + Telegram via event bus)
        await event_bus.publish("trade_closed", {
            "_event": "position_update",
            "symbol": trade.symbol,
            "mode": self.mode,
            "current_price": actual_exit,
            "entry_price": entry,
            "pnl": round(net_pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            **result_dict,
        })

        return result_dict

    async def get_open_trades(self, db: AsyncSession) -> list[Trade]:
        """Fetch all open trades for the current mode."""
        result = await db.execute(
            select(Trade).where(Trade.mode == self.mode, Trade.status == "open")
        )
        return list(result.scalars().all())
