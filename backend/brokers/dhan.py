"""
Dhan broker adapter — free API, first live broker to integrate.

Requires:
- DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in broker_credentials table (encrypted).
- dhanhq Python SDK (pip install dhanhq).

This adapter translates BaseBroker calls to Dhan's REST API via the official SDK.
All synchronous SDK calls are wrapped in asyncio.to_thread() to avoid blocking the event loop.
"""
from __future__ import annotations

import asyncio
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

# Dhan SDK mapping
_SIDE_MAP = {OrderSide.BUY: "BUY", OrderSide.SELL: "SELL"}
_ORDER_TYPE_MAP = {
    OrderType.MARKET: "MARKET",
    OrderType.LIMIT: "LIMIT",
    OrderType.SL: "SL",
    OrderType.SL_M: "SL-M",
}
_STATUS_MAP = {
    "TRADED": OrderStatus.FILLED,
    "PENDING": OrderStatus.PENDING,
    "CANCELLED": OrderStatus.CANCELLED,
    "REJECTED": OrderStatus.REJECTED,
    "TRANSIT": OrderStatus.PENDING,
}


class DhanBroker(BaseBroker):
    """Live broker adapter for Dhan (https://dhan.co)."""

    def __init__(self, client_id: str, access_token: str) -> None:
        self._client_id = client_id
        self._access_token = access_token
        self._client = None  # lazy-init
        self._orders: dict[str, Order] = {}

    def _get_client(self):
        if self._client is None:
            try:
                from dhanhq import dhanhq
                self._client = dhanhq(self._client_id, self._access_token)
            except ImportError:
                raise ImportError(
                    "dhanhq package not installed. Run: pip install dhanhq"
                )
        return self._client

    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType = OrderType.MARKET,
        price: float | None = None,
        trigger_price: float | None = None,
    ) -> Order:
        order_id = f"DHAN-{uuid.uuid4().hex[:12].upper()}"
        try:
            client = self._get_client()
            response = await asyncio.to_thread(
                client.place_order,
                security_id=symbol,
                exchange_segment=client.NSE,
                transaction_type=_SIDE_MAP[side],
                quantity=quantity,
                order_type=_ORDER_TYPE_MAP[order_type],
                product_type=client.INTRA,
                price=price or 0,
                trigger_price=trigger_price or 0,
            )
            broker_order_id = response.get("data", {}).get("orderId", "")
            status = (
                OrderStatus.FILLED
                if response.get("status") == "success"
                else OrderStatus.PENDING
            )
            order = Order(
                order_id=order_id,
                broker_order_id=str(broker_order_id),
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                trigger_price=trigger_price,
                filled_quantity=quantity if status == OrderStatus.FILLED else 0,
                filled_price=price,
                status=status,
                timestamp=datetime.now(timezone.utc),
            )
        except Exception as exc:
            logger.error("Dhan place_order failed: %s", exc)
            order = Order(
                order_id=order_id,
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                status=OrderStatus.REJECTED,
                message=str(exc),
            )
        self._orders[order_id] = order
        return order

    async def cancel_order(self, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None or not order.broker_order_id:
            return Order(
                order_id=order_id,
                symbol="UNKNOWN",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=0,
                status=OrderStatus.REJECTED,
                message="Order not found",
            )
        try:
            client = self._get_client()
            await asyncio.to_thread(client.cancel_order, order.broker_order_id)
            order.status = OrderStatus.CANCELLED
        except Exception as exc:
            logger.error("Dhan cancel_order failed: %s", exc)
            order.message = str(exc)
        return order

    async def get_order_status(self, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None:
            return Order(
                order_id=order_id,
                symbol="UNKNOWN",
                side=OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=0,
                status=OrderStatus.REJECTED,
                message="Order not found",
            )
        if order.broker_order_id:
            try:
                client = self._get_client()
                resp = await asyncio.to_thread(client.get_order_by_id, order.broker_order_id)
                data = resp.get("data", {})
                raw_status = data.get("orderStatus", "PENDING")
                order.status = _STATUS_MAP.get(raw_status, OrderStatus.PENDING)
                order.filled_quantity = data.get("filledQty", 0)
                order.filled_price = data.get("price", order.price)
            except Exception as exc:
                logger.error("Dhan get_order_status failed: %s", exc)
        return order

    async def get_positions(self) -> list[Position]:
        positions: list[Position] = []
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.get_positions)
            for item in resp.get("data", []):
                pos = Position(
                    symbol=str(item.get("securityId", "")),
                    side=OrderSide.BUY if item.get("positionType") == "LONG" else OrderSide.SELL,
                    quantity=abs(item.get("netQty", 0)),
                    entry_price=item.get("costPrice", 0),
                    current_price=item.get("lastPrice", 0),
                    pnl=item.get("realizedProfit", 0) + item.get("unrealizedProfit", 0),
                )
                if pos.entry_price > 0:
                    pos.pnl_pct = round(
                        ((pos.current_price - pos.entry_price) / pos.entry_price) * 100, 2
                    )
                positions.append(pos)
        except Exception as exc:
            logger.error("Dhan get_positions failed: %s", exc)
        return positions

    async def get_pnl(self) -> dict:
        positions = await self.get_positions()
        total = sum(p.pnl for p in positions)
        return {
            "total_pnl": round(total, 2),
            "realized_pnl": 0.0,
            "unrealized_pnl": round(total, 2),
        }

    async def get_quote(self, symbol: str) -> dict:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(
                client.get_market_quote,
                security_id=symbol,
                exchange_segment=client.NSE,
            )
            data = resp.get("data", {})
            return {
                "symbol": symbol,
                "ltp": data.get("lastPrice", 0),
                "open": data.get("openPrice", 0),
                "high": data.get("highPrice", 0),
                "low": data.get("lowPrice", 0),
                "close": data.get("closePrice", 0),
                "volume": data.get("volume", 0),
            }
        except Exception as exc:
            logger.error("Dhan get_quote failed: %s", exc)
            return {"symbol": symbol, "ltp": 0, "open": 0, "high": 0, "low": 0, "close": 0, "volume": 0}

    def get_capabilities(self) -> BrokerCapabilities:
        return BrokerCapabilities(
            name="dhan",
            supports_live=True,
            supports_paper=False,
            supports_market_orders=True,
            supports_limit_orders=True,
            supports_sl_orders=True,
            supports_streaming=True,
            supports_gtt=False,
            supports_bracket_orders=True,
            supports_amo=True,
            supports_holdings=True,
            supports_edis=True,
            max_orders_per_second=10,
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
        order = self._orders.get(order_id)
        if order is None or not order.broker_order_id:
            return Order(
                order_id=order_id, symbol="UNKNOWN", side=OrderSide.BUY,
                order_type=OrderType.MARKET, quantity=0,
                status=OrderStatus.REJECTED, message="Order not found",
            )
        try:
            client = self._get_client()
            kwargs: dict = {"order_id": order.broker_order_id}
            if quantity is not None:
                kwargs["quantity"] = quantity
            if price is not None:
                kwargs["price"] = price
            if trigger_price is not None:
                kwargs["trigger_price"] = trigger_price
            if order_type is not None:
                kwargs["order_type"] = _ORDER_TYPE_MAP[order_type]
            await asyncio.to_thread(client.modify_order, **kwargs)
            if quantity is not None:
                order.quantity = quantity
            if price is not None:
                order.price = price
            if trigger_price is not None:
                order.trigger_price = trigger_price
            if order_type is not None:
                order.order_type = order_type
        except Exception as exc:
            logger.error("Dhan modify_order failed: %s", exc)
            order.message = str(exc)
        return order

    async def get_order_book(self) -> list[Order]:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.get_order_list)
            orders: list[Order] = []
            for item in resp.get("data", []):
                oid = str(item.get("orderId", ""))
                orders.append(Order(
                    order_id=oid,
                    broker_order_id=oid,
                    symbol=str(item.get("securityId", "")),
                    side=OrderSide.BUY if item.get("transactionType") == "BUY" else OrderSide.SELL,
                    order_type=OrderType.MARKET,
                    quantity=item.get("quantity", 0),
                    price=item.get("price", 0),
                    filled_quantity=item.get("filledQty", 0),
                    filled_price=item.get("price", 0),
                    status=_STATUS_MAP.get(item.get("orderStatus", ""), OrderStatus.PENDING),
                ))
            return orders
        except Exception as exc:
            logger.error("Dhan get_order_book failed: %s", exc)
            return []

    async def get_trade_book(self) -> list[Trade]:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.get_trade_list)
            trades: list[Trade] = []
            for item in resp.get("data", []):
                trades.append(Trade(
                    trade_id=str(item.get("tradingId", "")),
                    order_id=str(item.get("orderId", "")),
                    symbol=str(item.get("securityId", "")),
                    side=OrderSide.BUY if item.get("transactionType") == "BUY" else OrderSide.SELL,
                    quantity=item.get("tradedQuantity", 0),
                    price=item.get("tradedPrice", 0),
                ))
            return trades
        except Exception as exc:
            logger.error("Dhan get_trade_book failed: %s", exc)
            return []

    async def get_holdings(self) -> list[Holding]:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.get_holdings)
            holdings: list[Holding] = []
            for item in resp.get("data", []):
                qty = item.get("totalQty", 0)
                avg = item.get("avgCostPrice", 0)
                ltp = item.get("lastPrice", avg)
                pnl = (ltp - avg) * qty if qty > 0 else 0
                holdings.append(Holding(
                    symbol=item.get("tradingSymbol", str(item.get("securityId", ""))),
                    isin=item.get("isin", ""),
                    quantity=qty,
                    avg_price=avg,
                    current_price=ltp,
                    pnl=round(pnl, 2),
                    pnl_pct=round((pnl / (avg * qty)) * 100, 2) if avg > 0 and qty > 0 else 0,
                    t1_quantity=item.get("t1Qty", 0),
                    collateral_quantity=item.get("collateralQty", 0),
                ))
            return holdings
        except Exception as exc:
            logger.error("Dhan get_holdings failed: %s", exc)
            return []

    async def convert_position(
        self, symbol: str, side: OrderSide, quantity: int,
        from_product: str, to_product: str,
    ) -> dict:
        try:
            client = self._get_client()
            await asyncio.to_thread(
                client.convert_position,
                security_id=symbol,
                exchange_segment=client.NSE,
                position_type=_SIDE_MAP[side],
                convert_qty=quantity,
                old_product_type=from_product,
                new_product_type=to_product,
            )
            return {"status": "ok", "message": "Position converted"}
        except Exception as exc:
            logger.error("Dhan convert_position failed: %s", exc)
            return {"status": "error", "message": str(exc)}

    async def exit_all_positions(self) -> dict:
        closed = 0
        errors: list[str] = []
        try:
            positions = await self.get_positions()
            for pos in positions:
                if pos.quantity == 0:
                    continue
                exit_side = OrderSide.SELL if pos.side == OrderSide.BUY else OrderSide.BUY
                try:
                    await self.place_order(
                        symbol=pos.symbol, side=exit_side,
                        quantity=pos.quantity, order_type=OrderType.MARKET,
                    )
                    closed += 1
                except Exception as exc:
                    errors.append(f"{pos.symbol}: {exc}")
        except Exception as exc:
            logger.error("Dhan exit_all_positions failed: %s", exc)
            errors.append(str(exc))
        return {"status": "ok", "positions_closed": closed, "errors": errors}

    async def get_fund_limits(self) -> FundLimits:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.get_fund_limits)
            data = resp.get("data", {})
            return FundLimits(
                available_balance=float(data.get("availabelBalance", 0)),
                used_margin=float(data.get("utilizedAmount", 0)),
                total_balance=float(data.get("sodLimit", 0)),
                collateral=float(data.get("collateralAmount", 0)),
                opening_balance=float(data.get("sodLimit", 0)),
                payin=float(data.get("payinAmount", 0)),
            )
        except Exception as exc:
            logger.error("Dhan get_fund_limits failed: %s", exc)
            return FundLimits()

    async def calculate_margin(self, orders: list[dict]) -> MarginResult:
        try:
            client = self._get_client()
            formatted = []
            for o in orders:
                formatted.append({
                    "security_id": o.get("symbol", ""),
                    "exchange_segment": "NSE_EQ",
                    "transaction_type": o.get("side", "BUY"),
                    "quantity": o.get("quantity", 0),
                    "price": o.get("price", 0),
                    "product_type": o.get("product", "INTRA"),
                    "order_type": o.get("order_type", "MARKET"),
                })
            resp = await asyncio.to_thread(client.margin_calculator, *formatted)
            data = resp.get("data", {}) if isinstance(resp, dict) else {}
            return MarginResult(
                total_margin=float(data.get("totalMargin", 0)),
                span_margin=float(data.get("spanMargin", 0)),
                exposure_margin=float(data.get("exposureMargin", 0)),
                available_balance=float(data.get("availableBalance", 0)),
                sufficient=data.get("sufficient", True),
            )
        except Exception as exc:
            logger.error("Dhan calculate_margin failed: %s", exc)
            return MarginResult()

    async def get_profile(self) -> UserProfile:
        return UserProfile(
            user_id=self._client_id,
            user_name=self._client_id,
            broker="dhan",
            exchanges=["NSE", "BSE", "MCX"],
            products=["CNC", "INTRA", "MARGIN", "MTF"],
        )

    # ------------------------------------------------------------------
    # Phase 5 — Advanced orders
    # ------------------------------------------------------------------
    async def place_bracket_order(self, params: BracketOrderParams) -> Order:
        order_id = f"DHAN-BO-{uuid.uuid4().hex[:12].upper()}"
        try:
            client = self._get_client()
            response = await asyncio.to_thread(
                client.place_order,
                security_id=params.symbol,
                exchange_segment=client.NSE,
                transaction_type=_SIDE_MAP[params.side],
                quantity=params.quantity,
                order_type=_ORDER_TYPE_MAP[params.order_type],
                product_type="BO",
                price=params.entry_price,
                trigger_price=params.stop_loss_price,
                bo_profit_value=abs(params.target_price - params.entry_price),
                bo_stop_loss_Value=abs(params.entry_price - params.stop_loss_price),
            )
            broker_oid = response.get("data", {}).get("orderId", "")
            order = Order(
                order_id=order_id, broker_order_id=str(broker_oid),
                symbol=params.symbol, side=params.side,
                order_type=params.order_type, quantity=params.quantity,
                price=params.entry_price,
                status=OrderStatus.PENDING if broker_oid else OrderStatus.REJECTED,
            )
        except Exception as exc:
            logger.error("Dhan place_bracket_order failed: %s", exc)
            order = Order(
                order_id=order_id, symbol=params.symbol, side=params.side,
                order_type=params.order_type, quantity=params.quantity,
                status=OrderStatus.REJECTED, message=str(exc),
            )
        self._orders[order_id] = order
        return order

    async def place_amo(
        self, symbol: str, side: OrderSide, quantity: int,
        order_type: OrderType, price: float | None = None,
    ) -> Order:
        order_id = f"DHAN-AMO-{uuid.uuid4().hex[:12].upper()}"
        try:
            client = self._get_client()
            response = await asyncio.to_thread(
                client.place_order,
                security_id=symbol,
                exchange_segment=client.NSE,
                transaction_type=_SIDE_MAP[side],
                quantity=quantity,
                order_type=_ORDER_TYPE_MAP[order_type],
                product_type=client.CNC,
                price=price or 0,
                after_market_order=True,
            )
            broker_oid = response.get("data", {}).get("orderId", "")
            order = Order(
                order_id=order_id, broker_order_id=str(broker_oid),
                symbol=symbol, side=side, order_type=order_type,
                quantity=quantity, price=price,
                status=OrderStatus.PENDING if broker_oid else OrderStatus.REJECTED,
            )
        except Exception as exc:
            logger.error("Dhan place_amo failed: %s", exc)
            order = Order(
                order_id=order_id, symbol=symbol, side=side,
                order_type=order_type, quantity=quantity,
                status=OrderStatus.REJECTED, message=str(exc),
            )
        self._orders[order_id] = order
        return order

    async def get_kill_switch_status(self) -> TraderControlStatus:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.get_kill_switch_status)
            data = resp.get("data", {}) if isinstance(resp, dict) else {}
            return TraderControlStatus(
                kill_switch_active=data.get("killSwitchStatus", "") == "ACTIVATE",
            )
        except Exception as exc:
            logger.error("Dhan get_kill_switch_status failed: %s", exc)
            return TraderControlStatus()

    async def activate_kill_switch(self) -> dict:
        try:
            client = self._get_client()
            resp = await asyncio.to_thread(client.set_kill_switch, "ACTIVATE")
            return {"status": "ok", "data": resp}
        except Exception as exc:
            logger.error("Dhan activate_kill_switch failed: %s", exc)
            return {"status": "error", "message": str(exc)}
