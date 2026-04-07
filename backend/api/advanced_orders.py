"""
Phase 5 — Advanced order REST endpoints.

Bracket orders, GTT, AMO, kill switch, and P&L exit controls.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.brokers.base import (
    BracketOrderParams,
    OrderSide,
    OrderType,
)
from backend.brokers.factory import get_broker

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/advanced-orders", tags=["advanced-orders"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class ModifyBracketRequest(BaseModel):
    order_id: str
    target_price: float | None = None
    stop_loss_price: float | None = None
    trailing_stop: float | None = None


class GTTRequest(BaseModel):
    symbol: str
    trigger_type: str = "single"
    trigger_values: list[float]
    orders: list[dict]


class AMORequest(BaseModel):
    symbol: str
    side: OrderSide
    quantity: int
    order_type: OrderType
    price: float | None = None


class PnlExitRequest(BaseModel):
    profit_target: float
    loss_limit: float


# ---------------------------------------------------------------------------
# Bracket orders
# ---------------------------------------------------------------------------
@router.post("/bracket")
async def place_bracket_order(params: BracketOrderParams):
    broker = get_broker()
    try:
        order = await broker.place_bracket_order(params)
        return order.model_dump()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@router.put("/bracket")
async def modify_bracket_order(req: ModifyBracketRequest):
    broker = get_broker()
    try:
        order = await broker.modify_bracket_order(
            order_id=req.order_id,
            target_price=req.target_price,
            stop_loss_price=req.stop_loss_price,
            trailing_stop=req.trailing_stop,
        )
        return order.model_dump()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


# ---------------------------------------------------------------------------
# GTT orders
# ---------------------------------------------------------------------------
@router.post("/gtt")
async def place_gtt(req: GTTRequest):
    broker = get_broker()
    try:
        gtt = await broker.place_gtt(
            symbol=req.symbol,
            trigger_type=req.trigger_type,
            trigger_values=req.trigger_values,
            orders=req.orders,
        )
        return gtt.model_dump()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@router.get("/gtt")
async def get_gtt_list():
    broker = get_broker()
    try:
        gtts = await broker.get_gtt_list()
        return [g.model_dump() for g in gtts]
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@router.delete("/gtt/{gtt_id}")
async def cancel_gtt(gtt_id: str):
    broker = get_broker()
    try:
        return await broker.cancel_gtt(gtt_id)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


# ---------------------------------------------------------------------------
# AMO
# ---------------------------------------------------------------------------
@router.post("/amo")
async def place_amo(req: AMORequest):
    broker = get_broker()
    try:
        order = await broker.place_amo(
            symbol=req.symbol, side=req.side,
            quantity=req.quantity, order_type=req.order_type,
            price=req.price,
        )
        return order.model_dump()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


# ---------------------------------------------------------------------------
# Kill switch
# ---------------------------------------------------------------------------
@router.get("/kill-switch")
async def get_kill_switch_status():
    broker = get_broker()
    status = await broker.get_kill_switch_status()
    return status.model_dump()


@router.post("/kill-switch/activate")
async def activate_kill_switch():
    broker = get_broker()
    try:
        return await broker.activate_kill_switch()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


# ---------------------------------------------------------------------------
# P&L exit
# ---------------------------------------------------------------------------
@router.post("/pnl-exit")
async def set_pnl_exit(req: PnlExitRequest):
    broker = get_broker()
    try:
        return await broker.set_pnl_exit(req.profit_target, req.loss_limit)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))


@router.delete("/pnl-exit")
async def clear_pnl_exit():
    broker = get_broker()
    try:
        return await broker.clear_pnl_exit()
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc))
