"""
Dashboard REST API routes.

GET /api/dashboard/summary — P&L, positions, daily stats (paper + live)
GET /api/dashboard/paper   — Paper mode dashboard
GET /api/dashboard/live    — Live mode dashboard
GET /api/dashboard/daily-history — Daily P&L history for charts
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import case, cast, func, select, Date
from sqlalchemy.ext.asyncio import AsyncSession

from backend.brokers.factory import get_broker
from backend.db.factory import get_db
from backend.db.models import CapitalHistory, DailyPnL, Trade

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


async def _build_summary(mode: str, db: AsyncSession) -> dict:
    """Build P&L summary for a given mode."""
    today = date.today()
    # Use date range for cross-DB compatibility (avoids func.date() which is PostgreSQL-only)
    today_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    today_end = today_start + timedelta(days=1)

    # Today's trades — use case() instead of func.count().filter() for cross-DB compat
    result = await db.execute(
        select(
            func.count(Trade.id).label("trades_today"),
            func.sum(Trade.net_pnl).label("pnl"),
            func.sum(case((Trade.net_pnl > 0, 1), else_=0)).label("wins"),
            func.sum(case((Trade.net_pnl <= 0, 1), else_=0)).label("losses"),
        ).where(
            Trade.mode == mode,
            Trade.entry_time >= today_start,
            Trade.entry_time < today_end,
            Trade.status == "closed",
        )
    )
    row = result.one()
    pnl = float(row.pnl or 0)
    trades_today = row.trades_today or 0
    wins = row.wins or 0
    losses = row.losses or 0

    # Open positions count
    open_result = await db.execute(
        select(func.count(Trade.id)).where(
            Trade.mode == mode, Trade.status == "open"
        )
    )
    open_positions = open_result.scalar() or 0

    # Capital — try broker first, fallback to latest capital_history
    try:
        broker = get_broker(mode)
        pnl_data = await broker.get_pnl()
        capital = pnl_data.get("capital", 0)
    except Exception:
        cap_result = await db.execute(
            select(CapitalHistory.capital)
            .where(CapitalHistory.mode == mode)
            .order_by(CapitalHistory.date.desc())
            .limit(1)
        )
        capital = float(cap_result.scalar() or 10_000)

    pnl_pct = (pnl / capital) * 100 if capital > 0 else 0

    return {
        "pnl": round(pnl, 2),
        "pnl_pct": round(pnl_pct, 2),
        "capital": round(capital, 2),
        "trades_today": trades_today,
        "wins": wins,
        "losses": losses,
        "open_positions": open_positions,
    }


@router.get("/summary")
async def dashboard_summary(db: AsyncSession = Depends(get_db)) -> dict:
    paper = await _build_summary("paper", db)
    live = await _build_summary("live", db)
    return {"paper": paper, "live": live}


@router.get("/paper")
async def dashboard_paper(db: AsyncSession = Depends(get_db)) -> dict:
    return await _build_summary("paper", db)


@router.get("/live")
async def dashboard_live(db: AsyncSession = Depends(get_db)) -> dict:
    return await _build_summary("live", db)


@router.get("/daily-history")
async def daily_pnl_history(
    days: int = 30,
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    result = await db.execute(
        select(DailyPnL)
        .order_by(DailyPnL.date.desc())
        .limit(days)
    )
    rows = result.scalars().all()
    return [
        {
            "date": row.date.isoformat(),
            "paper_pnl_pct": float(row.paper_pnl_pct or 0),
            "live_pnl_pct": float(row.live_pnl_pct or 0),
            "paper_capital": float(row.paper_capital_eod or 0),
            "live_capital": float(row.live_capital_eod or 0),
        }
        for row in reversed(rows)
    ]
