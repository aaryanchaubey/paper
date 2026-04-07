"""
Paper trading broker — full simulation with no external API dependency.

Features:
- Simulates order fills with 0.02% slippage
- Flat Rs.20 brokerage per trade
- Capital tracking, position management, trade log
- Thread-safe via asyncio (single-threaded event loop)
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from backend.brokers.base import (
    BaseBroker,
    BracketOrderParams,
    BrokerCapabilities,
    FundLimits,
    GTTOrder,
    Holding,
    MarginResult,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    Trade,
    TraderControlStatus,
    UserProfile,
)

logger = logging.getLogger(__name__)

SLIPPAGE_PCT = 0.0002  # 0.02%
BROKERAGE_PER_TRADE = 20.0  # Rs.20 flat


class PaperBroker(BaseBroker):
    """Simulated broker for risk-free paper trading."""

    def __init__(self, initial_capital: float = 10_000.0) -> None:
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.positions: dict[str, Position] = {}  # order_id -> Position
        self.orders: dict[str, Order] = {}  # order_id -> Order
        self.trade_log: list[dict] = []
        self.realized_pnl: float = 0.0
        self.total_brokerage: float = 0.0
        # Simulated LTP cache (symbol -> price); updated via set_price()
        self._prices: dict[str, float] = {}
        # Phase 5 state
        self._bracket_orders: dict[str, dict] = {}  # order_id -> bracket params
        self._gtt_orders: dict[str, GTTOrder] = {}  # gtt_id -> GTTOrder
        self._kill_switch_active: bool = False
        self._pnl_exit_config: dict | None = None  # {profit_target, loss_limit}

    # ------------------------------------------------------------------
    # Price simulation helpers
    # ------------------------------------------------------------------
    def set_price(self, symbol: str, price: float) -> None:
        """Inject a simulated market price for *symbol*."""
        self._prices[symbol] = price

    def _get_ltp(self, symbol: str) -> float:
        return self._prices.get(symbol, 0.0)

    def _apply_slippage(self, price: float, side: OrderSide) -> float:
        if side == OrderSide.BUY:
            return round(price * (1 + SLIPPAGE_PCT), 2)
        return round(price * (1 - SLIPPAGE_PCT), 2)

    # ------------------------------------------------------------------
    # BaseBroker implementation
    # ------------------------------------------------------------------
    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType = OrderType.MARKET,
        price: float | None = None,
        trigger_price: float | None = None,
    ) -> Order:
        order_id = f"PAPER-{uuid.uuid4().hex[:12].upper()}"
        ltp = price if price and order_type == OrderType.LIMIT else self._get_ltp(symbol)

        if ltp <= 0:
            return Order(
                order_id=order_id,
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                status=OrderStatus.REJECTED,
                message=f"No price available for {symbol}",
            )

        fill_price = self._apply_slippage(ltp, side)
        trade_value = fill_price * quantity

        # Capital check for BUY
        # Note: brokerage is tracked separately for reporting but NOT deducted
        # from capital here. The DB layer (OrderManager) records brokerage in
        # the Trade row and computes net_pnl = pnl - brokerage. This avoids
        # double-counting between broker capital and DB P&L.
        if side == OrderSide.BUY:
            if trade_value > self.capital:
                return Order(
                    order_id=order_id,
                    symbol=symbol,
                    side=side,
                    order_type=order_type,
                    quantity=quantity,
                    price=price,
                    status=OrderStatus.REJECTED,
                    message=f"Insufficient capital: need {trade_value:.2f}, have {self.capital:.2f}",
                )
            self.capital -= trade_value
            self.total_brokerage += BROKERAGE_PER_TRADE
            self.positions[order_id] = Position(
                symbol=symbol,
                side=OrderSide.BUY,
                quantity=quantity,
                entry_price=fill_price,
                current_price=fill_price,
                order_id=order_id,
            )
        else:
            # SELL — close the first matching open position
            self.total_brokerage += BROKERAGE_PER_TRADE
            closed_order_id = self._close_position(symbol, fill_price, quantity)
            if closed_order_id is None:
                # No open position, still record the sell
                self.capital += trade_value

        order = Order(
            order_id=order_id,
            broker_order_id=order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            filled_quantity=quantity,
            filled_price=fill_price,
            status=OrderStatus.FILLED,
            timestamp=datetime.now(timezone.utc),
        )
        self.orders[order_id] = order

        self.trade_log.append({
            "order_id": order_id,
            "symbol": symbol,
            "side": side.value,
            "quantity": quantity,
            "price": fill_price,
            "brokerage": BROKERAGE_PER_TRADE,
            "timestamp": order.timestamp.isoformat(),
        })

        logger.info(
            "Paper %s %d x %s @ %.2f (slip from %.2f) | capital=%.2f",
            side.value, quantity, symbol, fill_price, ltp, self.capital,
        )
        return order

    def _close_position(self, symbol: str, exit_price: float, quantity: int) -> Optional[str]:
        """Close the first matching BUY position for *symbol*. Returns order_id or None."""
        for oid, pos in list(self.positions.items()):
            if pos.symbol == symbol and pos.side == OrderSide.BUY:
                pnl = (exit_price - pos.entry_price) * pos.quantity
                self.realized_pnl += pnl
                self.capital += exit_price * pos.quantity
                del self.positions[oid]
                logger.info(
                    "Closed position %s: gross_pnl=%.2f",
                    symbol, pnl,
                )
                return oid
        return None

    async def cancel_order(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            return Order(
                order_id=order_id,
                symbol="UNKNOWN",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=0,
                status=OrderStatus.REJECTED,
                message=f"Order {order_id} not found",
            )
        if order.status == OrderStatus.FILLED:
            order.message = "Cannot cancel filled order"
            return order
        order.status = OrderStatus.CANCELLED
        return order

    async def get_order_status(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            return Order(
                order_id=order_id,
                symbol="UNKNOWN",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=0,
                status=OrderStatus.REJECTED,
                message=f"Order {order_id} not found",
            )
        return order

    async def get_positions(self) -> list[Position]:
        # Update current prices
        for pos in self.positions.values():
            ltp = self._get_ltp(pos.symbol)
            if ltp > 0:
                pos.current_price = ltp
                pos.pnl = round((ltp - pos.entry_price) * pos.quantity, 2)
                pos.pnl_pct = round(
                    ((ltp - pos.entry_price) / pos.entry_price) * 100, 2
                ) if pos.entry_price > 0 else 0.0
        return list(self.positions.values())

    async def get_pnl(self) -> dict:
        unrealized = sum(
            (self._get_ltp(p.symbol) - p.entry_price) * p.quantity
            for p in self.positions.values()
            if self._get_ltp(p.symbol) > 0
        )
        return {
            "total_pnl": round(self.realized_pnl + unrealized, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "unrealized_pnl": round(unrealized, 2),
            "capital": round(self.capital, 2),
            "initial_capital": self.initial_capital,
            "total_brokerage": round(self.total_brokerage, 2),
        }

    async def get_quote(self, symbol: str) -> dict:
        ltp = self._get_ltp(symbol)
        return {
            "symbol": symbol,
            "ltp": ltp,
            "open": ltp,
            "high": ltp,
            "low": ltp,
            "close": ltp,
            "volume": 0,
        }

    def get_capabilities(self) -> BrokerCapabilities:
        return BrokerCapabilities(
            name="paper",
            supports_live=False,
            supports_paper=True,
            supports_market_orders=True,
            supports_limit_orders=True,
            supports_sl_orders=False,
            supports_streaming=False,
            supports_gtt=True,
            supports_bracket_orders=True,
            supports_amo=True,
            supports_holdings=False,
            supports_edis=False,
            max_orders_per_second=100,
        )

    # ------------------------------------------------------------------
    # Phase 1 extensions
    # ------------------------------------------------------------------
    async def modify_order(
        self,
        order_id: str,
        quantity: int | None = None,
        price: float | None = None,
        trigger_price: float | None = None,
        order_type: OrderType | None = None,
    ) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            return Order(
                order_id=order_id, symbol="UNKNOWN", side=OrderSide.BUY,
                order_type=OrderType.MARKET, quantity=0,
                status=OrderStatus.REJECTED, message="Order not found",
            )
        if order.status == OrderStatus.FILLED:
            order.message = "Cannot modify filled order"
            return order
        if quantity is not None:
            order.quantity = quantity
        if price is not None:
            order.price = price
        if trigger_price is not None:
            order.trigger_price = trigger_price
        if order_type is not None:
            order.order_type = order_type
        return order

    async def get_order_book(self) -> list[Order]:
        return list(self.orders.values())

    async def get_trade_book(self) -> list[Trade]:
        return [
            Trade(
                trade_id=f"T-{t['order_id']}",
                order_id=t["order_id"],
                symbol=t["symbol"],
                side=OrderSide(t["side"]),
                quantity=t["quantity"],
                price=t["price"],
            )
            for t in self.trade_log
        ]

    async def get_holdings(self) -> list[Holding]:
        return []  # Paper broker has no demat holdings

    async def convert_position(
        self, symbol: str, side: OrderSide, quantity: int,
        from_product: str, to_product: str,
    ) -> dict:
        return {"status": "ok", "message": "Paper: product conversion simulated"}

    async def exit_all_positions(self) -> dict:
        closed = 0
        for oid, pos in list(self.positions.items()):
            ltp = self._get_ltp(pos.symbol)
            if ltp > 0:
                self._close_position(pos.symbol, ltp, pos.quantity)
                closed += 1
        return {"status": "ok", "positions_closed": closed}

    async def get_fund_limits(self) -> FundLimits:
        position_value = sum(
            p.current_price * p.quantity for p in self.positions.values()
        )
        return FundLimits(
            available_balance=round(self.capital, 2),
            total_balance=round(self.capital + position_value, 2),
            opening_balance=self.initial_capital,
        )

    async def calculate_margin(self, orders: list[dict]) -> MarginResult:
        total = sum(o.get("price", 0) * o.get("quantity", 0) for o in orders)
        return MarginResult(
            total_margin=round(total, 2),
            available_balance=round(self.capital, 2),
            sufficient=total <= self.capital,
        )

    async def get_profile(self) -> UserProfile:
        return UserProfile(
            user_id="PAPER",
            user_name="Paper Trader",
            broker="paper",
            exchanges=["NSE"],
            products=["MIS", "CNC"],
        )

    # ------------------------------------------------------------------
    # Phase 5 — Advanced orders (simulated)
    # ------------------------------------------------------------------
    async def place_bracket_order(self, params: BracketOrderParams) -> Order:
        if self._kill_switch_active:
            return Order(
                order_id=f"PAPER-BO-{uuid.uuid4().hex[:12].upper()}",
                symbol=params.symbol, side=params.side,
                order_type=params.order_type, quantity=params.quantity,
                status=OrderStatus.REJECTED, message="Kill switch is active",
            )
        # Place the entry leg as a normal order
        order = await self.place_order(
            symbol=params.symbol, side=params.side,
            quantity=params.quantity, order_type=params.order_type,
            price=params.entry_price,
        )
        if order.status == OrderStatus.FILLED:
            self._bracket_orders[order.order_id] = {
                "target_price": params.target_price,
                "stop_loss_price": params.stop_loss_price,
                "trailing_stop": params.trailing_stop,
            }
        return order

    async def modify_bracket_order(
        self,
        order_id: str,
        target_price: float | None = None,
        stop_loss_price: float | None = None,
        trailing_stop: float | None = None,
    ) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            return Order(
                order_id=order_id, symbol="UNKNOWN", side=OrderSide.BUY,
                order_type=OrderType.MARKET, quantity=0,
                status=OrderStatus.REJECTED, message="Order not found",
            )
        bo = self._bracket_orders.get(order_id)
        if bo is None:
            order.message = "Not a bracket order"
            return order
        if target_price is not None:
            bo["target_price"] = target_price
        if stop_loss_price is not None:
            bo["stop_loss_price"] = stop_loss_price
        if trailing_stop is not None:
            bo["trailing_stop"] = trailing_stop
        return order

    async def place_gtt(
        self,
        symbol: str,
        trigger_type: str,
        trigger_values: list[float],
        orders: list[dict],
    ) -> GTTOrder:
        gtt_id = f"PAPER-GTT-{uuid.uuid4().hex[:8].upper()}"
        gtt = GTTOrder(
            gtt_id=gtt_id,
            symbol=symbol,
            trigger_type=trigger_type,
            trigger_values=trigger_values,
            orders=orders,
            status="active",
        )
        self._gtt_orders[gtt_id] = gtt
        logger.info("Paper GTT created: %s for %s triggers=%s", gtt_id, symbol, trigger_values)
        return gtt

    async def get_gtt_list(self) -> list[GTTOrder]:
        return list(self._gtt_orders.values())

    async def cancel_gtt(self, gtt_id: str) -> dict:
        gtt = self._gtt_orders.get(gtt_id)
        if gtt is None:
            return {"status": "error", "message": f"GTT {gtt_id} not found"}
        gtt.status = "cancelled"
        return {"status": "ok", "gtt_id": gtt_id}

    async def place_amo(
        self, symbol: str, side: OrderSide, quantity: int,
        order_type: OrderType, price: float | None = None,
    ) -> Order:
        # Paper AMO is just a regular order with AMO tag
        order = await self.place_order(
            symbol=symbol, side=side, quantity=quantity,
            order_type=order_type, price=price,
        )
        order.message = "AMO: will execute at market open"
        return order

    async def get_kill_switch_status(self) -> TraderControlStatus:
        return TraderControlStatus(
            kill_switch_active=self._kill_switch_active,
            pnl_exit_configured=self._pnl_exit_config is not None,
            profit_target=self._pnl_exit_config.get("profit_target") if self._pnl_exit_config else None,
            loss_limit=self._pnl_exit_config.get("loss_limit") if self._pnl_exit_config else None,
        )

    async def activate_kill_switch(self) -> dict:
        self._kill_switch_active = True
        # Cancel all pending orders
        for order in self.orders.values():
            if order.status in (OrderStatus.PENDING, OrderStatus.OPEN):
                order.status = OrderStatus.CANCELLED
                order.message = "Cancelled by kill switch"
        # Close all positions
        result = await self.exit_all_positions()
        logger.info("Paper kill switch activated — positions closed: %s", result)
        return {"status": "ok", "kill_switch": True, **result}

    async def set_pnl_exit(self, profit_target: float, loss_limit: float) -> dict:
        self._pnl_exit_config = {
            "profit_target": profit_target,
            "loss_limit": loss_limit,
        }
        return {"status": "ok", "profit_target": profit_target, "loss_limit": loss_limit}

    async def clear_pnl_exit(self) -> dict:
        self._pnl_exit_config = None
        return {"status": "ok", "message": "P&L exit cleared"}
