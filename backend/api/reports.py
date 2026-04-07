"""
Reports REST API (POC 10).

GET  /api/reports/daily          — Daily trading report
GET  /api/reports/weekly         — Weekly performance summary
GET  /api/reports/monthly        — Monthly P&L + charges + tax summary
GET  /api/reports/strategy/{name} — Strategy deep-dive report
GET  /api/reports/tax            — FY tax computation report
GET  /api/reports/portfolio      — Current portfolio health report
GET  /api/reports/export/csv     — Export trades as CSV
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from backend.security.auth import require_auth

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/daily")
async def daily_report(
    target_date: Optional[str] = Query(None, description="YYYY-MM-DD, defaults to today"),
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Generate end-of-day trading report."""
    from backend.reporting.generators import generate_daily_report
    d = date.fromisoformat(target_date) if target_date else date.today()
    report = await generate_daily_report(d, mode)
    return {"status": "ok", "report": report.to_dict()}


@router.get("/weekly")
async def weekly_report(
    week_end: Optional[str] = Query(None, description="YYYY-MM-DD (any day in the week)"),
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Generate weekly performance summary."""
    from backend.reporting.generators import generate_weekly_report
    d = date.fromisoformat(week_end) if week_end else date.today()
    report = await generate_weekly_report(d, mode)
    return {"status": "ok", "report": report.to_dict()}


@router.get("/monthly")
async def monthly_report(
    month: Optional[str] = Query(None, description="YYYY-MM, defaults to current month"),
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Generate monthly P&L + charges + tax summary."""
    from backend.reporting.generators import generate_monthly_report
    report = await generate_monthly_report(month, mode)
    return {"status": "ok", "report": report.to_dict()}


@router.get("/strategy/{name}")
async def strategy_report(
    name: str,
    days: int = Query(90, ge=1, le=365),
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Generate deep-dive report for a single strategy."""
    from backend.reporting.generators import generate_strategy_report
    report = await generate_strategy_report(name, days, mode)
    return {"status": "ok", "report": report.to_dict()}


@router.get("/tax")
async def tax_report(
    fy: Optional[str] = Query(None, description="Financial year e.g. '2024-25'"),
    mode: Optional[str] = Query(None, description="paper/live/None for all"),
    user: dict = Depends(require_auth),
) -> dict:
    """Generate FY tax computation report."""
    from backend.reporting.generators import generate_tax_report
    report = await generate_tax_report(fy, mode)
    return {"status": "ok", "report": report.to_dict()}


@router.get("/portfolio")
async def portfolio_report(
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Generate current portfolio health + allocation report."""
    from backend.reporting.generators import generate_portfolio_report
    report = await generate_portfolio_report(mode)
    return {"status": "ok", "report": report.to_dict()}


@router.get("/export/csv")
async def export_trades_csv(
    mode: Optional[str] = Query(None),
    days: int = Query(30, ge=1, le=365),
    user: dict = Depends(require_auth),
) -> StreamingResponse:
    """Export trade history as downloadable CSV file."""
    from backend.db.factory import get_session_factory
    from backend.db.models import Trade
    from sqlalchemy import select
    from datetime import datetime, timezone

    factory = get_session_factory()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    async with factory() as session:
        query = select(Trade).where(
            Trade.status == "closed",
            Trade.exit_time >= cutoff,
        )
        if mode:
            query = query.where(Trade.mode == mode)
        query = query.order_by(Trade.exit_time.desc())
        result = await session.execute(query)
        trades = list(result.scalars().all())

    # Build CSV
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Trade ID", "Mode", "Symbol", "Strategy", "Side", "Quantity",
        "Entry Price", "Exit Price", "P&L", "Net P&L", "P&L %",
        "Brokerage", "Entry Time", "Exit Time", "Exit Reason",
        "Signal Confidence",
    ])
    for t in trades:
        writer.writerow([
            t.trade_id, t.mode, t.symbol, t.strategy, t.side, t.quantity,
            float(t.entry_price or 0), float(t.exit_price or 0),
            float(t.pnl or 0), float(t.net_pnl or 0), float(t.pnl_pct or 0),
            float(t.brokerage or 0),
            t.entry_time.isoformat() if t.entry_time else "",
            t.exit_time.isoformat() if t.exit_time else "",
            t.exit_reason or "", t.signal_confidence or "",
        ])

    output.seek(0)
    filename = f"trades_{mode or 'all'}_{date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
