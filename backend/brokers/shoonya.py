"""
Shoonya / Finvasia broker adapter — free API.

Requires:
- Shoonya credentials in broker_credentials table (encrypted).
- NorenRestApiPy SDK (pip install NorenRestApiPy).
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

_SIDE_MAP = {OrderSide.BUY: "B", OrderSide.SELL: "S"}
_ORDER_TYPE_MAP = {
    OrderType.MARKET: "MKT",
    OrderType.LIMIT: "LMT",
    OrderType.SL: "SL-LMT",
    OrderType.SL_M: "SL-MKT",
}
_STATUS_MAP = {
    "COMPLETE": OrderStatus.FILLED,
    "OPEN": OrderStatus.OPEN,
    "PENDING": OrderStatus.PENDING,
    "CANCELLED": OrderStatus.CANCELLED,
    "REJECTED": OrderStatus.REJECTED,
}


class ShoonyaBroker(BaseBroker):
    """Live broker adapter for Shoonya / Finvasia."""

    def __init__(
        self,
        user_id: str,
        password: str,
        totp_secret: str,
        vendor_code: str,
        api_key: str,
        imei: str = "abc1234",
    ) -> None:
        self._user_id = user_id
        self._password = password
        self._totp_secret = totp_secret
        self._vendor_code = vendor_code
        self._api_key = api_key
        self._imei = imei
        self._api = None
        self._orders: dict[str, Order] = {}

    def _get_api(self):
        if self._api is not None:
            return self._api
        try:
            from NorenRestApiPy.NorenApi import NorenApi

            class ShoonyaApi(NorenApi):
                def __init__(self):
                    super().__init__(
                        host="https://api.shoonya.com/NorenWClientTP/",
                        websocket="wss://api.shoonya.com/NorenWSTP/",
                    )

            self._api = ShoonyaApi()
            import pyotp
            otp = pyotp.TOTP(self._totp_secret).now()
            ret = self._api.login(
                userid=self._user_id,
                password=self._password,
                twoFA=otp,
                vendor_code=self._vendor_code,
                api_secret=self._api_key,
                imei=self._imei,
            )
            if ret is None or ret.get("stat") != "Ok":
                raise ConnectionError(f"Shoonya login failed: {ret}")
            logger.info("Shoonya login successful for %s", self._user_id)
        except ImportError:
            raise ImportError(
                "NorenRestApiPy not installed. Run: pip install NorenRestApiPy"
            )
        return self._api

    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType = OrderType.MARKET,
        price: float | None = None,
        trigger_price: float | None = None,
    ) -> Order:
        order_id = f"SHOONYA-{uuid.uuid4().hex[:12].upper()}"
        try:
            api = self._get_api()
            ret = await asyncio.to_thread(
                api.place_order,
                buy_or_sell=_SIDE_MAP[side],
                product_type="I",  # Intraday
                exchange="NSE",
                tradingsymbol=symbol,
                quantity=quantity,
                discloseqty=0,
                price_type=_ORDER_TYPE_MAP[order_type],
                price=price or 0.0,
                trigger_price=trigger_price or 0.0,
                retention="DAY",
            )
            broker_oid = ret.get("norenordno", "") if ret else ""
            status = OrderStatus.PENDING if broker_oid else OrderStatus.REJECTED
            order = Order(
                order_id=order_id,
                broker_order_id=broker_oid,
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                trigger_price=trigger_price,
                status=status,
                timestamp=datetime.now(timezone.utc),
                message=ret.get("emsg") if ret and not broker_oid else None,
            )
        except Exception as exc:
            logger.error("Shoonya place_order failed: %s", exc)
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
            api = self._get_api()
            await asyncio.to_thread(api.cancel_order, orderno=order.broker_order_id)
            order.status = OrderStatus.CANCELLED
        except Exception as exc:
            logger.error("Shoonya cancel_order failed: %s", exc)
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
                api = self._get_api()
                hist = await asyncio.to_thread(api.single_order_history, orderno=order.broker_order_id)
                if hist and isinstance(hist, list):
                    latest = hist[-1]
                    raw = latest.get("status", "PENDING")
                    order.status = _STATUS_MAP.get(raw, OrderStatus.PENDING)
                    order.filled_quantity = int(latest.get("fillshares", 0))
                    order.filled_price = float(latest.get("flprc", 0))
            except Exception as exc:
                logger.error("Shoonya get_order_status failed: %s", exc)
        return order

    async def get_positions(self) -> list[Position]:
        positions: list[Position] = []
        try:
            api = self._get_api()
            ret = await asyncio.to_thread(api.get_positions)
            if ret and isinstance(ret, list):
                for item in ret:
                    qty = int(item.get("netqty", 0))
                    if qty == 0:
                        continue
                    entry = float(item.get("netavgprc", 0))
                    ltp = float(item.get("lp", 0))
                    pnl = (ltp - entry) * qty if qty > 0 else (entry - ltp) * abs(qty)
                    positions.append(Position(
                        symbol=item.get("tsym", ""),
                        side=OrderSide.BUY if qty > 0 else OrderSide.SELL,
                        quantity=abs(qty),
                        entry_price=entry,
                        current_price=ltp,
                        pnl=round(pnl, 2),
                        pnl_pct=round((pnl / (entry * abs(qty))) * 100, 2) if entry > 0 else 0.0,
                    ))
        except Exception as exc:
            logger.error("Shoonya get_positions failed: %s", exc)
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
            api = self._get_api()
            ret = await asyncio.to_thread(api.get_quotes, exchange="NSE", token=symbol)
            if ret:
                return {
                    "symbol": symbol,
                    "ltp": float(ret.get("lp", 0)),
                    "open": float(ret.get("o", 0)),
                    "high": float(ret.get("h", 0)),
                    "low": float(ret.get("l", 0)),
                    "close": float(ret.get("c", 0)),
                    "volume": int(ret.get("v", 0)),
                }
        except Exception as exc:
            logger.error("Shoonya get_quote failed: %s", exc)
        return {"symbol": symbol, "ltp": 0, "open": 0, "high": 0, "low": 0, "close": 0, "volume": 0}

    def get_capabilities(self) -> BrokerCapabilities:
        return BrokerCapabilities(
            name="shoonya",
            supports_live=True,
            supports_paper=False,
            supports_market_orders=True,
            supports_limit_orders=True,
            supports_sl_orders=True,
            supports_streaming=True,
            supports_gtt=False,
            supports_bracket_orders=True,
            supports_amo=False,
            supports_holdings=True,
            supports_edis=False,
            max_orders_per_second=5,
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
            api = self._get_api()
            kwargs: dict = {"orderno": order.broker_order_id}
            if quantity is not None:
                kwargs["newquantity"] = quantity
            if price is not None:
                kwargs["newprice"] = price
            if trigger_price is not None:
                kwargs["newtrigger_price"] = trigger_price
            if order_type is not None:
                kwargs["newprice_type"] = _ORDER_TYPE_MAP[order_type]
            await asyncio.to_thread(api.modify_order, **kwargs)
            if quantity is not None:
                order.quantity = quantity
            if price is not None:
                order.price = price
            if trigger_price is not None:
                order.trigger_price = trigger_price
            if order_type is not None:
                order.order_type = order_type
        except Exception as exc:
            logger.error("Shoonya modify_order failed: %s", exc)
            order.message = str(exc)
        return order

    async def get_order_book(self) -> list[Order]:
        try:
            api = self._get_api()
            data = await asyncio.to_thread(api.get_order_book)
            orders: list[Order] = []
            if data and isinstance(data, list):
                for item in data:
                    oid = item.get("norenordno", "")
                    side_raw = item.get("trantype", "B")
                    orders.append(Order(
                        order_id=oid,
                        broker_order_id=oid,
                        symbol=item.get("tsym", ""),
                        side=OrderSide.BUY if side_raw == "B" else OrderSide.SELL,
                        order_type=OrderType.MARKET,
                        quantity=int(item.get("qty", 0)),
                        price=float(item.get("prc", 0)),
                        filled_quantity=int(item.get("fillshares", 0)),
                        filled_price=float(item.get("flprc", 0)),
                        status=_STATUS_MAP.get(item.get("status", ""), OrderStatus.PENDING),
                    ))
            return orders
        except Exception as exc:
            logger.error("Shoonya get_order_book failed: %s", exc)
            return []

    async def get_trade_book(self) -> list[Trade]:
        try:
            api = self._get_api()
            data = await asyncio.to_thread(api.get_trade_book)
            trades: list[Trade] = []
            if data and isinstance(data, list):
                for item in data:
                    side_raw = item.get("trantype", "B")
                    trades.append(Trade(
                        trade_id=str(item.get("flid", "")),
                        order_id=item.get("norenordno", ""),
                        symbol=item.get("tsym", ""),
                        side=OrderSide.BUY if side_raw == "B" else OrderSide.SELL,
                        quantity=int(item.get("fillshares", item.get("qty", 0))),
                        price=float(item.get("flprc", 0)),
                        exchange=item.get("exch", "NSE"),
                    ))
            return trades
        except Exception as exc:
            logger.error("Shoonya get_trade_book failed: %s", exc)
            return []

    async def get_holdings(self) -> list[Holding]:
        try:
            api = self._get_api()
            data = await asyncio.to_thread(api.get_holdings)
            holdings: list[Holding] = []
            if data and isinstance(data, list):
                for item in data:
                    exch_tsym = item.get("exch_tsym", [])
                    symbol = exch_tsym[0].get("tsym", "") if exch_tsym else ""
                    qty = int(item.get("holdqty", 0)) + int(item.get("btstqty", 0))
                    avg = float(item.get("upldprc", 0))
                    holdings.append(Holding(
                        symbol=symbol,
                        isin=item.get("isin", ""),
                        quantity=qty,
                        avg_price=avg,
                    ))
            return holdings
        except Exception as exc:
            logger.error("Shoonya get_holdings failed: %s", exc)
            return []

    async def convert_position(
        self, symbol: str, side: OrderSide, quantity: int,
        from_product: str, to_product: str,
    ) -> dict:
        try:
            api = self._get_api()
            await asyncio.to_thread(
                api.position_product_conversion,
                exchange="NSE",
                tradingsymbol=symbol,
                quantity=quantity,
                new_product_type=to_product,
                previous_product_type=from_product,
                buy_or_sell=_SIDE_MAP[side],
                day_or_cf="DAY",
            )
            return {"status": "ok", "message": "Position converted"}
        except Exception as exc:
            logger.error("Shoonya convert_position failed: %s", exc)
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
            logger.error("Shoonya exit_all_positions failed: %s", exc)
            errors.append(str(exc))
        return {"status": "ok", "positions_closed": closed, "errors": errors}

    async def get_fund_limits(self) -> FundLimits:
        try:
            api = self._get_api()
            data = await asyncio.to_thread(api.get_limits)
            if data and isinstance(data, dict):
                return FundLimits(
                    available_balance=float(data.get("cash", 0)),
                    used_margin=float(data.get("marginused", 0)),
                    total_balance=float(data.get("cash", 0)) + float(data.get("marginused", 0)),
                    collateral=float(data.get("collateral", 0)),
                    opening_balance=float(data.get("brkcollamt", 0)),
                    payin=float(data.get("payin", 0)),
                    span_margin=float(data.get("span", 0)),
                    exposure_margin=float(data.get("expo", 0)),
                )
            return FundLimits()
        except Exception as exc:
            logger.error("Shoonya get_fund_limits failed: %s", exc)
            return FundLimits()

    async def calculate_margin(self, orders: list[dict]) -> MarginResult:
        try:
            api = self._get_api()
            formatted = []
            for o in orders:
                formatted.append({
                    "exchange": o.get("exchange", "NSE"),
                    "tradingsymbol": o.get("symbol", ""),
                    "quantity": str(o.get("quantity", 0)),
                    "price": str(o.get("price", 0)),
                    "product_type": o.get("product", "I"),
                    "transaction_type": "B" if o.get("side", "BUY") == "BUY" else "S",
                })
            resp = await asyncio.to_thread(api.span_calculator, formatted)
            if resp and isinstance(resp, dict):
                return MarginResult(
                    total_margin=float(resp.get("span_trade", 0)) + float(resp.get("expo_trade", 0)),
                    span_margin=float(resp.get("span_trade", 0)),
                    exposure_margin=float(resp.get("expo_trade", 0)),
                )
            return MarginResult()
        except Exception as exc:
            logger.error("Shoonya calculate_margin failed: %s", exc)
            return MarginResult()

    async def get_profile(self) -> UserProfile:
        return UserProfile(
            user_id=self._user_id,
            user_name=self._user_id,
            broker="shoonya",
            exchanges=["NSE", "BSE", "NFO", "MCX"],
            products=["C", "I", "M", "B", "H"],
        )

    # ------------------------------------------------------------------
    # Phase 5 — Advanced orders
    # ------------------------------------------------------------------
    async def place_bracket_order(self, params: BracketOrderParams) -> Order:
        order_id = f"SHOONYA-BO-{uuid.uuid4().hex[:12].upper()}"
        try:
            api = self._get_api()
            ret = await asyncio.to_thread(
                api.place_order,
                buy_or_sell=_SIDE_MAP[params.side],
                product_type="B",  # Bracket order
                exchange="NSE",
                tradingsymbol=params.symbol,
                quantity=params.quantity,
                discloseqty=0,
                price_type=_ORDER_TYPE_MAP[params.order_type],
                price=params.entry_price,
                trigger_price=params.stop_loss_price,
                retention="DAY",
                bookloss_price=params.stop_loss_price,
                bookprofit_price=params.target_price,
                trail_price=params.trailing_stop or 0.0,
            )
            broker_oid = ret.get("norenordno", "") if ret else ""
            order = Order(
                order_id=order_id, broker_order_id=broker_oid,
                symbol=params.symbol, side=params.side,
                order_type=params.order_type, quantity=params.quantity,
                price=params.entry_price,
                status=OrderStatus.PENDING if broker_oid else OrderStatus.REJECTED,
                message=ret.get("emsg") if ret and not broker_oid else None,
            )
        except Exception as exc:
            logger.error("Shoonya place_bracket_order failed: %s", exc)
            order = Order(
                order_id=order_id, symbol=params.symbol, side=params.side,
                order_type=params.order_type, quantity=params.quantity,
                status=OrderStatus.REJECTED, message=str(exc),
            )
        self._orders[order_id] = order
        return order
