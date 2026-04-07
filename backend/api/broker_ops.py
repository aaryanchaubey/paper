"""
Broker operations REST API — Phase 1 extensions.

Exposes order modification, order/trade book, holdings, position conversion,
exit-all, fund limits, margin calculation, and user profile endpoints.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.brokers import get_broker
from backend.brokers.base import OrderSide, OrderType
from backend.security.auth import require_auth

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/broker", tags=["broker-operations"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class ModifyOrderRequest(BaseModel):
    order_id: str
    quantity: int | None = None
    price: float | None = None
    trigger_price: float | None = None
    order_type: str | None = None


class ConvertPositionRequest(BaseModel):
    symbol: str
    side: str  # BUY or SELL
    quantity: int
    from_product: str
    to_product: str


class MarginCalcRequest(BaseModel):
    orders: list[dict]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.put("/order/modify")
async def modify_order(req: ModifyOrderRequest):
    """Modify a pending/open order."""
    broker = get_broker()
    ot = OrderType(req.order_type) if req.order_type else None
    order = await broker.modify_order(
        order_id=req.order_id,
        quantity=req.quantity,
        price=req.price,
        trigger_price=req.trigger_price,
        order_type=ot,
    )
    return order.model_dump()


@router.get("/orders")
async def get_order_book():
    """Return all orders for the current trading day."""
    broker = get_broker()
    orders = await broker.get_order_book()
    return [o.model_dump() for o in orders]


@router.get("/trades")
async def get_trade_book():
    """Return all executed trades for the current trading day."""
    broker = get_broker()
    trades = await broker.get_trade_book()
    return [t.model_dump() for t in trades]


@router.get("/holdings")
async def get_holdings():
    """Return delivery/CNC holdings from demat."""
    broker = get_broker()
    holdings = await broker.get_holdings()
    return [h.model_dump() for h in holdings]


@router.post("/position/convert")
async def convert_position(req: ConvertPositionRequest):
    """Convert position between product types (e.g. INTRADAY <-> CNC)."""
    broker = get_broker()
    side = OrderSide(req.side)
    result = await broker.convert_position(
        symbol=req.symbol,
        side=side,
        quantity=req.quantity,
        from_product=req.from_product,
        to_product=req.to_product,
    )
    return result


@router.post("/exit-all")
async def exit_all_positions():
    """Close all open positions and cancel pending orders."""
    broker = get_broker()
    result = await broker.exit_all_positions()
    return result


@router.get("/funds")
async def get_fund_limits():
    """Return trading account balance and margin details."""
    broker = get_broker()
    funds = await broker.get_fund_limits()
    return funds.model_dump()


@router.post("/margin-calculate")
async def calculate_margin(req: MarginCalcRequest):
    """Calculate margin requirement for one or more orders."""
    broker = get_broker()
    result = await broker.calculate_margin(req.orders)
    return result.model_dump()


@router.get("/profile")
async def get_profile():
    """Return broker account profile information."""
    broker = get_broker()
    profile = await broker.get_profile()
    return profile.model_dump()
