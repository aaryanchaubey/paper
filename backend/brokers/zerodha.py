"""
Zerodha Kite Connect broker adapter — Rs.2000/month API subscription.

Requires:
- kiteconnect SDK (pip install kiteconnect).
- api_key and access_token in broker_credentials table (encrypted).
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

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

_SIDE_MAP = {
    OrderSide.BUY: "BUY",
    OrderSide.SELL: "SELL",
}
_ORDER_TYPE_MAP = {
    OrderType.MARKET: "MARKET",
    OrderType.LIMIT: "LIMIT",
    OrderType.SL: "SL",
    OrderType.SL_M: "SL-M",
}
_STATUS_MAP = {
    "COMPLETE": OrderStatus.FILLED,
    "OPEN": OrderStatus.OPEN,
    "PENDING": OrderStatus.PENDING,
    "CANCELLED": OrderStatus.CANCELLED,
    "REJECTED": OrderStatus.REJECTED,
    "TRIGGER PENDING": OrderStatus.PENDING,
}


class ZerodhaBroker(BaseBroker):
    """Live broker adapter for Zerodha Kite Connect."""

    def __init__(self, api_key: str, access_token: str) -> None:
        self._api_key = api_key
        self._access_token = access_token
        self._kite = None
        self._orders: dict[str, Order] = {}

    def _get_kite(self):
        if self._kite is not None:
            return self._kite
        try:
            from kiteconnect import KiteConnect
            self._kite = KiteConnect(api_key=self._api_key)
            self._kite.set_access_token(self._access_token)
        except ImportError:
            raise ImportError(
                "kiteconnect not installed. Run: pip install kiteconnect"
            )
        return self._kite

    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType = OrderType.MARKET,
        price: float | None = None,
        trigger_price: float | None = None,
    ) -> Order:
        order_id = f"KITE-{uuid.uuid4().hex[:12].upper()}"
        try:
            kite = self._get_kite()
            kwargs: dict = {
                "tradingsymbol": symbol,
                "exchange": kite.EXCHANGE_NSE,
                "transaction_type": _SIDE_MAP[side],
                "quantity": quantity,
                "order_type": _ORDER_TYPE_MAP[order_type],
                "product": kite.PRODUCT_MIS,  # Intraday
                "variety": kite.VARIETY_REGULAR,
            }
            if price is not None:
                kwargs["price"] = price
            if trigger_price is not None:
                kwargs["trigger_price"] = trigger_price

            broker_oid = await asyncio.to_thread(kite.place_order, **kwargs)
            order = Order(
                order_id=order_id,
                broker_order_id=str(broker_oid),
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                trigger_price=trigger_price,
                status=OrderStatus.PENDING,
                timestamp=datetime.now(timezone.utc),
            )
        except Exception as exc:
            logger.error("Zerodha place_order failed: %s", exc)
            order = Order(
                order_id=order_id,
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                status=OrderStatus.REJECTED,
                message=str(exc),
            )
        self._orders[order_id] = order
        return order

    async def cancel_order(self, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None or not order.broker_order_id:
            return Order(
                order_id=order_id, symbol="UNKNOWN", side=OrderSide.BUY,
                order_type=OrderType.MARKET, quantity=0,
                status=OrderStatus.REJECTED, message="Order not found",
            )
        try:
            kite = self._get_kite()
            await asyncio.to_thread(
                kite.cancel_order,
                variety=kite.VARIETY_REGULAR,
                order_id=order.broker_order_id,
            )
            order.status = OrderStatus.CANCELLED
        except Exception as exc:
            logger.error("Zerodha cancel_order failed: %s", exc)
            order.message = str(exc)
        return order

    async def get_order_status(self, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None:
            return Order(
                order_id=order_id, symbol="UNKNOWN", side=OrderSide.BUY,
                order_type=OrderType.MARKET, quantity=0,
                status=OrderStatus.REJECTED, message="Order not found",
            )
        if order.broker_order_id:
            try:
                kite = self._get_kite()
                history = await asyncio.to_thread(kite.order_history, order.broker_order_id)
                if history:
                    latest = history[-1]
                    raw = latest.get("status", "PENDING")
                    order.status = _STATUS_MAP.get(raw, OrderStatus.PENDING)
                    order.filled_quantity = latest.get("filled_quantity", 0)
                    order.filled_price = latest.get("average_price", order.price)
            except Exception as exc:
                logger.error("Zerodha get_order_status failed: %s", exc)
        return order

    async def get_positions(self) -> list[Position]:
        positions: list[Position] = []
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.positions)
            for item in data.get("day", []):
                qty = item.get("quantity", 0)
                if qty == 0:
                    continue
                entry = item.get("average_price", 0)
                ltp = item.get("last_price", 0)
                pnl = item.get("pnl", 0)
                positions.append(Position(
                    symbol=item.get("tradingsymbol", ""),
                    side=OrderSide.BUY if qty > 0 else OrderSide.SELL,
                    quantity=abs(qty),
                    entry_price=entry,
                    current_price=ltp,
                    pnl=round(pnl, 2),
                    pnl_pct=round((pnl / (entry * abs(qty))) * 100, 2) if entry > 0 and qty != 0 else 0.0,
                ))
        except Exception as exc:
            logger.error("Zerodha get_positions failed: %s", exc)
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
            kite = self._get_kite()
            instruments = [f"NSE:{symbol}"]
            data = await asyncio.to_thread(kite.quote, instruments)
            q = data.get(instruments[0], {})
            ohlc = q.get("ohlc", {})
            return {
                "symbol": symbol,
                "ltp": q.get("last_price", 0),
                "open": ohlc.get("open", 0),
                "high": ohlc.get("high", 0),
                "low": ohlc.get("low", 0),
                "close": ohlc.get("close", 0),
                "volume": q.get("volume", 0),
            }
        except Exception as exc:
            logger.error("Zerodha get_quote failed: %s", exc)
            return {"symbol": symbol, "ltp": 0, "open": 0, "high": 0, "low": 0, "close": 0, "volume": 0}

    def get_capabilities(self) -> BrokerCapabilities:
        return BrokerCapabilities(
            name="zerodha",
            supports_live=True,
            supports_paper=False,
            supports_market_orders=True,
            supports_limit_orders=True,
            supports_sl_orders=True,
            supports_streaming=True,
            supports_gtt=True,
            supports_bracket_orders=False,
            supports_amo=True,
            supports_holdings=True,
            supports_edis=False,
            max_orders_per_second=3,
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
            kite = self._get_kite()
            kwargs: dict = {}
            if quantity is not None:
                kwargs["quantity"] = quantity
            if price is not None:
                kwargs["price"] = price
            if trigger_price is not None:
                kwargs["trigger_price"] = trigger_price
            if order_type is not None:
                kwargs["order_type"] = _ORDER_TYPE_MAP[order_type]
            await asyncio.to_thread(
                kite.modify_order,
                variety=kite.VARIETY_REGULAR,
                order_id=order.broker_order_id,
                **kwargs,
            )
            if quantity is not None:
                order.quantity = quantity
            if price is not None:
                order.price = price
            if trigger_price is not None:
                order.trigger_price = trigger_price
            if order_type is not None:
                order.order_type = order_type
        except Exception as exc:
            logger.error("Zerodha modify_order failed: %s", exc)
            order.message = str(exc)
        return order

    async def get_order_book(self) -> list[Order]:
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.orders)
            orders: list[Order] = []
            for item in data or []:
                oid = str(item.get("order_id", ""))
                orders.append(Order(
                    order_id=oid,
                    broker_order_id=oid,
                    symbol=item.get("tradingsymbol", ""),
                    side=OrderSide.BUY if item.get("transaction_type") == "BUY" else OrderSide.SELL,
                    order_type=OrderType.MARKET,
                    quantity=item.get("quantity", 0),
                    price=item.get("price", 0),
                    filled_quantity=item.get("filled_quantity", 0),
                    filled_price=item.get("average_price", 0),
                    status=_STATUS_MAP.get(item.get("status", ""), OrderStatus.PENDING),
                ))
            return orders
        except Exception as exc:
            logger.error("Zerodha get_order_book failed: %s", exc)
            return []

    async def get_trade_book(self) -> list[Trade]:
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.trades)
            trades: list[Trade] = []
            for item in data or []:
                trades.append(Trade(
                    trade_id=str(item.get("trade_id", "")),
                    order_id=str(item.get("order_id", "")),
                    symbol=item.get("tradingsymbol", ""),
                    side=OrderSide.BUY if item.get("transaction_type") == "BUY" else OrderSide.SELL,
                    quantity=item.get("filled_quantity", item.get("quantity", 0)),
                    price=item.get("average_price", 0),
                    exchange=item.get("exchange", "NSE"),
                ))
            return trades
        except Exception as exc:
            logger.error("Zerodha get_trade_book failed: %s", exc)
            return []

    async def get_holdings(self) -> list[Holding]:
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.holdings)
            holdings: list[Holding] = []
            for item in data or []:
                qty = item.get("quantity", 0)
                avg = item.get("average_price", 0)
                ltp = item.get("last_price", avg)
                pnl = item.get("pnl", (ltp - avg) * qty)
                holdings.append(Holding(
                    symbol=item.get("tradingsymbol", ""),
                    isin=item.get("isin", ""),
                    quantity=qty,
                    avg_price=avg,
                    current_price=ltp,
                    pnl=round(pnl, 2),
                    pnl_pct=round((pnl / (avg * qty)) * 100, 2) if avg > 0 and qty > 0 else 0,
                    t1_quantity=item.get("t1_quantity", 0),
                    collateral_quantity=item.get("collateral_quantity", 0),
                ))
            return holdings
        except Exception as exc:
            logger.error("Zerodha get_holdings failed: %s", exc)
            return []

    async def convert_position(
        self, symbol: str, side: OrderSide, quantity: int,
        from_product: str, to_product: str,
    ) -> dict:
        try:
            kite = self._get_kite()
            await asyncio.to_thread(
                kite.position_conversion,
                exchange="NSE",
                tradingsymbol=symbol,
                transaction_type=_SIDE_MAP[side],
                position_type="day",
                quantity=quantity,
                old_product=from_product,
                new_product=to_product,
            )
            return {"status": "ok", "message": "Position converted"}
        except Exception as exc:
            logger.error("Zerodha convert_position failed: %s", exc)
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
            logger.error("Zerodha exit_all_positions failed: %s", exc)
            errors.append(str(exc))
        return {"status": "ok", "positions_closed": closed, "errors": errors}

    async def get_fund_limits(self) -> FundLimits:
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.margins)
            equity = data.get("equity", {})
            available = equity.get("available", {})
            utilised = equity.get("utilised", {})
            return FundLimits(
                available_balance=float(available.get("live_balance", 0)),
                used_margin=float(utilised.get("debits", 0)),
                total_balance=float(available.get("opening_balance", 0)),
                collateral=float(available.get("collateral", 0)),
                opening_balance=float(available.get("opening_balance", 0)),
                payin=float(available.get("intraday_payin", 0)),
                span_margin=float(utilised.get("span", 0)),
                exposure_margin=float(utilised.get("exposure", 0)),
            )
        except Exception as exc:
            logger.error("Zerodha get_fund_limits failed: %s", exc)
            return FundLimits()

    async def calculate_margin(self, orders: list[dict]) -> MarginResult:
        try:
            kite = self._get_kite()
            formatted = []
            for o in orders:
                formatted.append({
                    "exchange": o.get("exchange", "NSE"),
                    "tradingsymbol": o.get("symbol", ""),
                    "transaction_type": o.get("side", "BUY"),
                    "variety": "regular",
                    "product": o.get("product", "MIS"),
                    "order_type": o.get("order_type", "MARKET"),
                    "quantity": o.get("quantity", 0),
                    "price": o.get("price", 0),
                })
            resp = await asyncio.to_thread(kite.order_margins, formatted)
            if resp and isinstance(resp, list) and len(resp) > 0:
                item = resp[0]
                return MarginResult(
                    total_margin=float(item.get("total", 0)),
                    span_margin=float(item.get("span", 0)),
                    exposure_margin=float(item.get("exposure", 0)),
                    available_balance=0,
                    sufficient=True,
                )
            return MarginResult()
        except Exception as exc:
            logger.error("Zerodha calculate_margin failed: %s", exc)
            return MarginResult()

    async def get_profile(self) -> UserProfile:
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.profile)
            return UserProfile(
                user_id=data.get("user_id", ""),
                user_name=data.get("user_name", ""),
                email=data.get("email", ""),
                broker="zerodha",
                exchanges=data.get("exchanges", []),
                products=data.get("products", []),
            )
        except Exception as exc:
            logger.error("Zerodha get_profile failed: %s", exc)
            return UserProfile(broker="zerodha")

    # ------------------------------------------------------------------
    # Phase 5 — Advanced orders
    # ------------------------------------------------------------------
    async def place_gtt(
        self,
        symbol: str,
        trigger_type: str,
        trigger_values: list[float],
        orders: list[dict],
    ) -> GTTOrder:
        try:
            kite = self._get_kite()
            kite_trigger_type = (
                kite.GTT_TYPE_OCO if trigger_type == "two-leg" else kite.GTT_TYPE_SINGLE
            )
            formatted_orders = []
            for o in orders:
                formatted_orders.append({
                    "exchange": o.get("exchange", "NSE"),
                    "tradingsymbol": o.get("symbol", symbol),
                    "transaction_type": o.get("side", "BUY"),
                    "quantity": o.get("quantity", 0),
                    "order_type": o.get("order_type", "LIMIT"),
                    "product": o.get("product", "CNC"),
                    "price": o.get("price", 0),
                })
            resp = await asyncio.to_thread(
                kite.place_gtt,
                trigger_type=kite_trigger_type,
                tradingsymbol=symbol,
                exchange="NSE",
                trigger_values=trigger_values,
                last_price=trigger_values[0] if trigger_values else 0,
                orders=formatted_orders,
            )
            gtt_id = str(resp.get("trigger_id", "")) if isinstance(resp, dict) else str(resp)
            return GTTOrder(
                gtt_id=gtt_id,
                symbol=symbol,
                trigger_type=trigger_type,
                trigger_values=trigger_values,
                orders=orders,
                status="active",
            )
        except Exception as exc:
            logger.error("Zerodha place_gtt failed: %s", exc)
            return GTTOrder(symbol=symbol, status="rejected")

    async def get_gtt_list(self) -> list[GTTOrder]:
        try:
            kite = self._get_kite()
            data = await asyncio.to_thread(kite.get_gtts)
            result: list[GTTOrder] = []
            for item in data or []:
                result.append(GTTOrder(
                    gtt_id=str(item.get("id", "")),
                    symbol=item.get("condition", {}).get("tradingsymbol", ""),
                    trigger_type="two-leg" if item.get("type") == "two-leg" else "single",
                    trigger_values=item.get("condition", {}).get("trigger_values", []),
                    orders=item.get("orders", []),
                    status=item.get("status", "active"),
                    created_at=item.get("created_at"),
                ))
            return result
        except Exception as exc:
            logger.error("Zerodha get_gtt_list failed: %s", exc)
            return []

    async def cancel_gtt(self, gtt_id: str) -> dict:
        try:
            kite = self._get_kite()
            await asyncio.to_thread(kite.delete_gtt, int(gtt_id))
            return {"status": "ok", "gtt_id": gtt_id}
        except Exception as exc:
            logger.error("Zerodha cancel_gtt failed: %s", exc)
            return {"status": "error", "message": str(exc)}

    async def place_amo(
        self, symbol: str, side: OrderSide, quantity: int,
        order_type: OrderType, price: float | None = None,
    ) -> Order:
        order_id = f"KITE-AMO-{uuid.uuid4().hex[:12].upper()}"
        try:
            kite = self._get_kite()
            kwargs: dict = {
                "tradingsymbol": symbol,
                "exchange": kite.EXCHANGE_NSE,
                "transaction_type": _SIDE_MAP[side],
                "quantity": quantity,
                "order_type": _ORDER_TYPE_MAP[order_type],
                "product": kite.PRODUCT_CNC,
                "variety": kite.VARIETY_AMO,
            }
            if price is not None:
                kwargs["price"] = price
            broker_oid = await asyncio.to_thread(kite.place_order, **kwargs)
            order = Order(
                order_id=order_id, broker_order_id=str(broker_oid),
                symbol=symbol, side=side, order_type=order_type,
                quantity=quantity, price=price,
                status=OrderStatus.PENDING,
            )
        except Exception as exc:
            logger.error("Zerodha place_amo failed: %s", exc)
            order = Order(
                order_id=order_id, symbol=symbol, side=side,
                order_type=order_type, quantity=quantity,
                status=OrderStatus.REJECTED, message=str(exc),
            )
        self._orders[order_id] = order
        return order
