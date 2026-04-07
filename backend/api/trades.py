"""
Trades REST API routes.

GET  /api/trades         — trade history (filterable)
GET  /api/trades/{id}    — single trade detail
GET  /api/trades/paper   — paper trades only
GET  /api/trades/live    — live trades only
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.factory import get_db
from backend.db.models import Trade

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/trades", tags=["trades"])

# Map internal status to frontend-compatible status.
# Frontend expects: OPEN | CLOSED | SL_HIT | TARGET_HIT | CANCELLED
_STATUS_MAP = {
    "open": "OPEN",
    "closed": "CLOSED",
    "pending": "OPEN",
    "cancelled": "CANCELLED",
}

_EXIT_REASON_STATUS = {
    "stop_loss": "SL_HIT",
    "target": "TARGET_HIT",
}


def _map_status(trade: Trade) -> str:
    """Derive the frontend-compatible status string."""
    if trade.status == "closed" and trade.exit_reason in _EXIT_REASON_STATUS:
        return _EXIT_REASON_STATUS[trade.exit_reason]
    return _STATUS_MAP.get(trade.status, trade.status.upper())


def _trade_to_dict(t: Trade) -> dict:
    return {
        "id": t.trade_id,
        "mode": t.mode,
        "symbol": t.symbol,
        # Frontend expects lowercase strategy names: 'orb', 'vwap', 'momentum'
        "strategy": t.strategy.lower() if t.strategy else None,
        "side": t.side,
        "quantity": t.quantity,
        "entry_price": float(t.entry_price) if t.entry_price else None,
        "exit_price": float(t.exit_price) if t.exit_price else None,
        "current_price": float(t.exit_price or t.entry_price or 0),
        "pnl": float(t.pnl) if t.pnl else None,
        "pnl_pct": t.pnl_pct,
        "net_pnl": float(t.net_pnl) if t.net_pnl else None,
        "brokerage": float(t.brokerage) if t.brokerage else None,
        "status": _map_status(t),
        "signal_confidence": t.signal_confidence,
        "signal_reason": t.exit_reason,  # frontend expects signal_reason
        "stop_loss": float(t.stop_loss) if t.stop_loss else None,
        "target": float(t.target) if t.target else None,
        "entry_time": t.entry_time.isoformat() if t.entry_time else None,
        "exit_time": t.exit_time.isoformat() if t.exit_time else None,
        "exit_reason": t.exit_reason,
        "llm_review": t.llm_review,
    }


@router.get("")
async def list_trades(
    mode: Optional[str] = Query(None),
    strategy: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    symbol: Optional[str] = Query(None),
    # M2: date range filters (frontend sends 'from' and 'to')
    date_from: Optional[str] = Query(None, alias="from"),
    date_to: Optional[str] = Query(None, alias="to"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> dict:
    query = select(Trade)
    count_query = select(func.count(Trade.id))

    if mode:
        query = query.where(Trade.mode == mode)
        count_query = count_query.where(Trade.mode == mode)
    if strategy:
        # Frontend sends lowercase, DB stores mixed case — case-insensitive match
        query = query.where(func.lower(Trade.strategy) == strategy.lower())
        count_query = count_query.where(func.lower(Trade.strategy) == strategy.lower())
    if status:
        # Map frontend status back to internal status for filtering
        internal = status.lower()
        if status in ("SL_HIT", "TARGET_HIT"):
            internal = "closed"
        query = query.where(Trade.status == internal)
        count_query = count_query.where(Trade.status == internal)
    if symbol:
        query = query.where(Trade.symbol.ilike(f"%{symbol}%"))
        count_query = count_query.where(Trade.symbol.ilike(f"%{symbol}%"))
    if date_from:
        try:
            dt = datetime.fromisoformat(date_from)
            query = query.where(Trade.entry_time >= dt)
            count_query = count_query.where(Trade.entry_time >= dt)
        except ValueError:
            pass
    if date_to:
        try:
            dt = datetime.fromisoformat(date_to)
            query = query.where(Trade.entry_time <= dt)
            count_query = count_query.where(Trade.entry_time <= dt)
        except ValueError:
            pass

    total = (await db.execute(count_query)).scalar() or 0
    offset = (page - 1) * limit
    query = query.order_by(Trade.entry_time.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    trades = result.scalars().all()

    return {
        "items": [_trade_to_dict(t) for t in trades],
        "total": total,
        "page": page,
        "pages": (total + limit - 1) // limit if limit > 0 else 1,
    }


@router.get("/paper")
async def paper_trades(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await list_trades(mode="paper", page=page, limit=limit, db=db)


@router.get("/live")
async def live_trades(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await list_trades(mode="live", page=page, limit=limit, db=db)


@router.get("/{trade_id}")
async def get_trade(
    trade_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(
        select(Trade).where(Trade.trade_id == trade_id)
    )
    trade = result.scalar_one_or_none()
    if trade is None:
        raise HTTPException(status_code=404, detail=f"Trade {trade_id} not found")
    return _trade_to_dict(trade)
