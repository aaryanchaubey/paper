"""
Portfolio Management REST API (Phase 8).

GET  /api/portfolio/holdings       — Delivery/CNC holdings
GET  /api/portfolio/funds          — Account balance + margin
POST /api/portfolio/margin-check   — Check margin for proposed orders
GET  /api/portfolio/holdings-value — Total holdings value + P&L
POST /api/portfolio/edis/initiate  — Initiate EDIS authorization
GET  /api/portfolio/edis/status    — Check EDIS status
POST /api/portfolio/exit-all       — Emergency: close all positions + cancel orders
"""
from __future__ import annotations

import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.security.auth import require_auth

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/portfolio", tags=["portfolio"])


@router.get("/holdings")
async def get_holdings(
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Get delivery/CNC holdings from demat."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        holdings = await broker.get_holdings()
        return {
            "status": "ok",
            "holdings": [h.model_dump() for h in holdings],
            "count": len(holdings),
            "total_value": round(sum(h.current_price * h.quantity for h in holdings), 2),
            "total_pnl": round(sum(h.pnl for h in holdings), 2),
        }
    except Exception as exc:
        logger.error("Holdings fetch failed: %s", exc)
        raise HTTPException(502, f"Holdings fetch failed: {exc}")


@router.get("/funds")
async def get_funds(
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Get account balance and margin details."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        funds = await broker.get_fund_limits()
        return {"status": "ok", "funds": funds.model_dump()}
    except Exception as exc:
        logger.error("Funds fetch failed: %s", exc)
        raise HTTPException(502, f"Funds fetch failed: {exc}")


class MarginCheckRequest(BaseModel):
    orders: list[dict]  # [{symbol, side, quantity, price, order_type}]


@router.post("/margin-check")
async def margin_check(
    body: MarginCheckRequest,
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Check margin requirement for proposed orders."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        result = await broker.calculate_margin(body.orders)
        return {"status": "ok", "margin": result.model_dump()}
    except Exception as exc:
        raise HTTPException(502, f"Margin check failed: {exc}")


@router.get("/holdings-value")
async def holdings_value(
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Get total holdings value with P&L breakdown."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        holdings = await broker.get_holdings()
        total_invested = sum(h.avg_price * h.quantity for h in holdings)
        total_current = sum(h.current_price * h.quantity for h in holdings)
        total_pnl = total_current - total_invested
        return {
            "status": "ok",
            "total_invested": round(total_invested, 2),
            "total_current": round(total_current, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round((total_pnl / total_invested * 100), 2) if total_invested > 0 else 0,
            "holdings_count": len(holdings),
        }
    except Exception as exc:
        raise HTTPException(502, f"Holdings value failed: {exc}")


class EdisRequest(BaseModel):
    isin: str
    quantity: int


@router.post("/edis/initiate")
async def initiate_edis(
    body: EdisRequest,
    mode: str = Query("live"),
    user: dict = Depends(require_auth),
) -> dict:
    """Initiate EDIS authorization for selling delivery holdings."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        if hasattr(broker, 'initiate_edis'):
            result = await broker.initiate_edis(body.isin, body.quantity)
            return {"status": "ok", **result}
        return {"status": "not_supported", "message": "EDIS not supported by this broker"}
    except Exception as exc:
        raise HTTPException(502, f"EDIS initiation failed: {exc}")


@router.get("/edis/status")
async def edis_status(
    isin: str = Query(None, description="ISIN to check, or None for all"),
    mode: str = Query("live"),
    user: dict = Depends(require_auth),
) -> dict:
    """Check EDIS authorization status."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        if hasattr(broker, 'check_edis_status'):
            result = await broker.check_edis_status(isin)
            return {"status": "ok", "edis": result}
        return {"status": "not_supported", "message": "EDIS not supported"}
    except Exception as exc:
        raise HTTPException(502, f"EDIS status check failed: {exc}")


@router.post("/exit-all")
async def exit_all(
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Emergency: close all positions and cancel all pending orders."""
    from backend.brokers.factory import get_broker
    try:
        broker = get_broker(mode)
        result = await broker.exit_all_positions()
        logger.warning("EXIT ALL triggered for mode=%s: %s", mode, result)
        return {"status": "ok", **result}
    except Exception as exc:
        raise HTTPException(502, f"Exit all failed: {exc}")
