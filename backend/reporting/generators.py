"""
Report generators — pull data from all POCs and produce structured reports.

Each generator:
1. Queries the database for trades, P&L, capital history
2. Computes metrics using analytics functions
3. Fetches market context from intelligence/data layer
4. Returns a structured report model
"""
from __future__ import annotations

import logging
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.constants import IST
from backend.db.factory import get_session_factory
from backend.db.models import CapitalHistory, DailyPnL, Setting, Strategy, Trade
from backend.reporting.models import (
    DailyReport, WeeklyReport, MonthlyReport, StrategyReport,
    TaxReport, PortfolioReport, TradeEntry,
)

logger = logging.getLogger(__name__)


def _trade_to_entry(t: Trade) -> TradeEntry:
    """Convert a Trade ORM object to a TradeEntry dataclass."""
    entry_time = t.entry_time.isoformat() if t.entry_time else ""
    exit_time = t.exit_time.isoformat() if t.exit_time else ""
    holding = 0
    if t.entry_time and t.exit_time:
        holding = int((t.exit_time - t.entry_time).total_seconds() / 60)
    return TradeEntry(
        trade_id=t.trade_id,
        symbol=t.symbol or "",
        strategy=t.strategy or "",
        side=t.side or "",
        quantity=t.quantity or 0,
        entry_price=float(t.entry_price or 0),
        exit_price=float(t.exit_price or 0),
        pnl=float(t.pnl or 0),
        net_pnl=float(t.net_pnl or 0),
        pnl_pct=float(t.pnl_pct or 0),
        brokerage=float(t.brokerage or 0),
        entry_time=entry_time,
        exit_time=exit_time,
        exit_reason=t.exit_reason or "",
        holding_minutes=holding,
    )


# ---------------------------------------------------------------------------
# Daily Report
# ---------------------------------------------------------------------------
async def generate_daily_report(
    target_date: date | None = None,
    mode: str = "paper",
) -> DailyReport:
    """Generate end-of-day trading report."""
    day = target_date or date.today()
    factory = get_session_factory()

    async with factory() as session:
        # Fetch closed trades for the day
        day_start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        day_end = day_start + timedelta(days=1)

        result = await session.execute(
            select(Trade).where(
                Trade.mode == mode,
                Trade.status == "closed",
                Trade.exit_time >= day_start,
                Trade.exit_time < day_end,
            ).order_by(Trade.exit_time.asc())
        )
        trades = list(result.scalars().all())

        # Capital
        cap_result = await session.execute(
            select(CapitalHistory).where(
                CapitalHistory.mode == mode,
                CapitalHistory.date == day,
            )
        )
        cap = cap_result.scalar_one_or_none()

        prev_cap_result = await session.execute(
            select(CapitalHistory.capital).where(
                CapitalHistory.mode == mode,
                CapitalHistory.date < day,
            ).order_by(CapitalHistory.date.desc()).limit(1)
        )
        prev_cap = float(prev_cap_result.scalar_one_or_none() or 10000)

        # Daily P&L record
        dpnl_result = await session.execute(
            select(DailyPnL).where(DailyPnL.date == day)
        )
        dpnl = dpnl_result.scalar_one_or_none()

    entries = [_trade_to_entry(t) for t in trades]
    wins = [e for e in entries if e.net_pnl > 0]
    losses = [e for e in entries if e.net_pnl <= 0]
    gross = sum(e.pnl for e in entries)
    charges = sum(e.brokerage for e in entries)
    net = sum(e.net_pnl for e in entries)
    cap_end = float(cap.capital) if cap else prev_cap + net

    # By strategy
    by_strategy: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0, "wins": 0})
    for e in entries:
        by_strategy[e.strategy]["trades"] += 1
        by_strategy[e.strategy]["pnl"] += e.net_pnl
        if e.net_pnl > 0:
            by_strategy[e.strategy]["wins"] += 1

    # By hour
    by_hour: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0})
    for e in entries:
        if e.entry_time:
            try:
                h = datetime.fromisoformat(e.entry_time).astimezone(IST).strftime("%H:%M")
                bucket = f"{h[:2]}:{'00' if int(h[3:5]) < 30 else '30'}"
                by_hour[bucket]["trades"] += 1
                by_hour[bucket]["pnl"] += e.net_pnl
            except Exception:
                pass

    report = DailyReport(
        date=day.isoformat(),
        mode=mode,
        total_trades=len(entries),
        wins=len(wins),
        losses=len(losses),
        win_rate=round(len(wins) / len(entries) * 100, 1) if entries else 0,
        gross_pnl=round(gross, 2),
        total_charges=round(charges, 2),
        net_pnl=round(net, 2),
        net_pnl_pct=round(net / prev_cap * 100, 2) if prev_cap > 0 else 0,
        capital_start=round(prev_cap, 2),
        capital_end=round(cap_end, 2),
        best_trade=max(entries, key=lambda e: e.net_pnl) if entries else None,
        worst_trade=min(entries, key=lambda e: e.net_pnl) if entries else None,
        by_strategy=dict(by_strategy),
        by_hour=dict(by_hour),
        trades=entries,
        market_mood=dpnl.market_mood if dpnl else "",
        nifty_change_pct=0,
    )
    return report


# ---------------------------------------------------------------------------
# Weekly Report
# ---------------------------------------------------------------------------
async def generate_weekly_report(
    week_end: date | None = None,
    mode: str = "paper",
) -> WeeklyReport:
    """Generate weekly performance summary."""
    end = week_end or date.today()
    # Find Monday of the week
    start = end - timedelta(days=end.weekday())

    daily_reports: list[DailyReport] = []
    d = start
    while d <= end:
        if d.weekday() < 5:  # weekdays only
            dr = await generate_daily_report(d, mode)
            if dr.total_trades > 0 or d <= date.today():
                daily_reports.append(dr)
        d += timedelta(days=1)

    total_trades = sum(dr.total_trades for dr in daily_reports)
    total_wins = sum(dr.wins for dr in daily_reports)
    net_pnl = sum(dr.net_pnl for dr in daily_reports)
    cap_start = daily_reports[0].capital_start if daily_reports else 10000
    cap_end = daily_reports[-1].capital_end if daily_reports else cap_start

    by_strategy: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0})
    for dr in daily_reports:
        for strat, data in dr.by_strategy.items():
            by_strategy[strat]["trades"] += data["trades"]
            by_strategy[strat]["pnl"] += data["pnl"]

    by_day = [{"date": dr.date, "pnl": dr.net_pnl, "trades": dr.total_trades} for dr in daily_reports]
    best = max(daily_reports, key=lambda d: d.net_pnl) if daily_reports else None
    worst = min(daily_reports, key=lambda d: d.net_pnl) if daily_reports else None

    return WeeklyReport(
        week_start=start.isoformat(),
        week_end=end.isoformat(),
        mode=mode,
        trading_days=len([dr for dr in daily_reports if dr.total_trades > 0]),
        total_trades=total_trades,
        wins=total_wins,
        win_rate=round(total_wins / total_trades * 100, 1) if total_trades > 0 else 0,
        net_pnl=round(net_pnl, 2),
        net_pnl_pct=round(net_pnl / cap_start * 100, 2) if cap_start > 0 else 0,
        capital_start=round(cap_start, 2),
        capital_end=round(cap_end, 2),
        best_day=best.date if best else "",
        best_day_pnl=round(best.net_pnl, 2) if best else 0,
        worst_day=worst.date if worst else "",
        worst_day_pnl=round(worst.net_pnl, 2) if worst else 0,
        by_strategy=dict(by_strategy),
        by_day=by_day,
        daily_reports=daily_reports,
    )


# ---------------------------------------------------------------------------
# Monthly Report
# ---------------------------------------------------------------------------
async def generate_monthly_report(
    month: str | None = None,
    mode: str = "paper",
) -> MonthlyReport:
    """Generate monthly trading + financial summary."""
    if month:
        year, mon = int(month.split("-")[0]), int(month.split("-")[1])
    else:
        today = date.today()
        year, mon = today.year, today.month

    month_start = date(year, mon, 1)
    if mon == 12:
        month_end = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        month_end = date(year, mon + 1, 1) - timedelta(days=1)

    factory = get_session_factory()

    async with factory() as session:
        # All closed trades in month
        start_dt = datetime(month_start.year, month_start.month, month_start.day, tzinfo=timezone.utc)
        end_dt = datetime(month_end.year, month_end.month, month_end.day, 23, 59, 59, tzinfo=timezone.utc)

        result = await session.execute(
            select(Trade).where(
                Trade.mode == mode,
                Trade.status == "closed",
                Trade.exit_time >= start_dt,
                Trade.exit_time <= end_dt,
            ).order_by(Trade.exit_time.asc())
        )
        trades = list(result.scalars().all())

        # Capital
        cap_start_result = await session.execute(
            select(CapitalHistory.capital).where(
                CapitalHistory.mode == mode,
                CapitalHistory.date < month_start,
            ).order_by(CapitalHistory.date.desc()).limit(1)
        )
        cap_start = float(cap_start_result.scalar_one_or_none() or 10000)

        cap_end_result = await session.execute(
            select(CapitalHistory).where(
                CapitalHistory.mode == mode,
                CapitalHistory.date >= month_start,
                CapitalHistory.date <= month_end,
            ).order_by(CapitalHistory.date.desc()).limit(1)
        )
        cap_end_row = cap_end_result.scalar_one_or_none()
        peak_result = await session.execute(
            select(func.max(CapitalHistory.capital)).where(
                CapitalHistory.mode == mode,
            )
        )
        peak = float(peak_result.scalar_one_or_none() or cap_start)

    entries = [_trade_to_entry(t) for t in trades]
    wins = [e for e in entries if e.net_pnl > 0]
    gross = sum(e.pnl for e in entries)
    charges = sum(e.brokerage for e in entries)
    net = sum(e.net_pnl for e in entries)
    cap_end = float(cap_end_row.capital) if cap_end_row else cap_start + net

    # Charges breakdown (using centralized calculator)
    from backend.core.charges import get_calculator
    calc = get_calculator()
    total_turnover = sum((e.entry_price + e.exit_price) * e.quantity for e in entries)
    buy_turnover = sum(e.entry_price * e.quantity for e in entries)
    sell_turnover = sum(e.exit_price * e.quantity for e in entries)

    detailed_charges = calc.full_charges(
        qty=1, entry_price=buy_turnover, exit_price=sell_turnover
    ) if entries else None

    # Strategy breakdown
    by_strategy: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0, "wins": 0})
    for e in entries:
        by_strategy[e.strategy]["trades"] += 1
        by_strategy[e.strategy]["pnl"] += e.net_pnl
        if e.net_pnl > 0:
            by_strategy[e.strategy]["wins"] += 1

    # Sharpe
    daily_pnls: dict[str, float] = defaultdict(float)
    for e in entries:
        if e.exit_time:
            d = e.exit_time[:10]
            daily_pnls[d] += e.net_pnl
    daily_returns = list(daily_pnls.values())
    sharpe = 0
    if len(daily_returns) >= 5:
        mean = sum(daily_returns) / len(daily_returns)
        var = sum((r - mean) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
        std = math.sqrt(var) if var > 0 else 0
        sharpe = round((mean / std) * math.sqrt(252), 2) if std > 0 else 0

    # Profit factor
    total_wins_amt = sum(e.net_pnl for e in entries if e.net_pnl > 0)
    total_loss_amt = abs(sum(e.net_pnl for e in entries if e.net_pnl <= 0))
    pf = round(total_wins_amt / total_loss_amt, 2) if total_loss_amt > 0 else 0

    dd_pct = float(cap_end_row.drawdown_pct) if cap_end_row and cap_end_row.drawdown_pct else 0

    # Weekly P&L
    weekly: dict[int, float] = defaultdict(float)
    for e in entries:
        if e.exit_time:
            try:
                dt = datetime.fromisoformat(e.exit_time.replace("Z", "+00:00"))
                wk = dt.isocalendar()[1]
                weekly[wk] += e.net_pnl
            except Exception:
                pass
    weekly_pnl = [{"week": w, "pnl": round(p, 2)} for w, p in sorted(weekly.items())]

    return MonthlyReport(
        month=f"{year}-{mon:02d}",
        mode=mode,
        trading_days=len(daily_pnls),
        total_trades=len(entries),
        wins=len(wins),
        win_rate=round(len(wins) / len(entries) * 100, 1) if entries else 0,
        gross_pnl=round(gross, 2),
        total_charges=round(charges, 2),
        net_pnl=round(net, 2),
        net_pnl_pct=round(net / cap_start * 100, 2) if cap_start > 0 else 0,
        capital_start=round(cap_start, 2),
        capital_end=round(cap_end, 2),
        peak_capital=round(peak, 2),
        max_drawdown_pct=round(dd_pct, 2),
        sharpe_ratio=sharpe,
        profit_factor=pf,
        charges_brokerage=float(detailed_charges.brokerage) if detailed_charges else charges,
        charges_stt=float(detailed_charges.stt) if detailed_charges else 0,
        charges_gst=float(detailed_charges.gst) if detailed_charges else 0,
        charges_exchange=float(detailed_charges.exchange_charges) if detailed_charges else 0,
        charges_stamp=float(detailed_charges.stamp_duty) if detailed_charges else 0,
        charges_sebi=float(detailed_charges.sebi_fee) if detailed_charges else 0,
        turnover=round(total_turnover, 2),
        turnover_crore=round(total_turnover / 10_000_000, 2),
        by_strategy=dict(by_strategy),
        weekly_pnl=weekly_pnl,
    )


# ---------------------------------------------------------------------------
# Strategy Report
# ---------------------------------------------------------------------------
async def generate_strategy_report(
    strategy_name: str,
    days: int = 90,
    mode: str = "paper",
) -> StrategyReport:
    """Generate deep-dive report for a single strategy."""
    factory = get_session_factory()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    async with factory() as session:
        result = await session.execute(
            select(Trade).where(
                Trade.mode == mode,
                Trade.status == "closed",
                func.lower(Trade.strategy) == strategy_name.lower(),
                Trade.exit_time >= cutoff,
            ).order_by(Trade.exit_time.asc())
        )
        trades = list(result.scalars().all())

    entries = [_trade_to_entry(t) for t in trades]
    wins = [e for e in entries if e.net_pnl > 0]
    losses = [e for e in entries if e.net_pnl <= 0]
    gross = sum(e.pnl for e in entries)
    net = sum(e.net_pnl for e in entries)

    avg_win = sum(e.net_pnl for e in wins) / len(wins) if wins else 0
    avg_loss = abs(sum(e.net_pnl for e in losses) / len(losses)) if losses else 0
    rr = round(avg_win / avg_loss, 2) if avg_loss > 0 else 0
    gp = sum(e.net_pnl for e in wins)
    gl = abs(sum(e.net_pnl for e in losses))
    pf = round(gp / gl, 2) if gl > 0 else 0

    # Streaks
    max_cw = max_cl = cw = cl = 0
    for e in entries:
        if e.net_pnl > 0:
            cw += 1; cl = 0; max_cw = max(max_cw, cw)
        else:
            cl += 1; cw = 0; max_cl = max(max_cl, cl)

    # By symbol
    by_sym: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0})
    for e in entries:
        by_sym[e.symbol]["trades"] += 1
        by_sym[e.symbol]["pnl"] += e.net_pnl

    # By hour
    by_hour: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0})
    for e in entries:
        if e.entry_time:
            try:
                h = datetime.fromisoformat(e.entry_time).astimezone(IST).hour
                by_hour[f"{h:02d}:00"]["trades"] += 1
                by_hour[f"{h:02d}:00"]["pnl"] += e.net_pnl
            except Exception:
                pass

    best_sym = max(by_sym.items(), key=lambda x: x[1]["pnl"])[0] if by_sym else ""
    worst_sym = min(by_sym.items(), key=lambda x: x[1]["pnl"])[0] if by_sym else ""
    best_hr = max(by_hour.items(), key=lambda x: x[1]["pnl"])[0] if by_hour else ""
    worst_hr = min(by_hour.items(), key=lambda x: x[1]["pnl"])[0] if by_hour else ""

    avg_hold = sum(e.holding_minutes for e in entries) / len(entries) if entries else 0

    # Equity curve
    running = 0
    eq = []
    for e in entries:
        running += e.net_pnl
        eq.append({"date": e.exit_time[:10] if e.exit_time else "", "equity": round(running, 2)})

    # Max drawdown
    peak_eq = 0
    max_dd = 0
    for pt in eq:
        if pt["equity"] > peak_eq:
            peak_eq = pt["equity"]
        dd = (peak_eq - pt["equity"]) / peak_eq * 100 if peak_eq > 0 else 0
        max_dd = max(max_dd, dd)

    # Sharpe
    daily_rets: dict[str, float] = defaultdict(float)
    for e in entries:
        if e.exit_time:
            daily_rets[e.exit_time[:10]] += e.net_pnl
    dr_list = list(daily_rets.values())
    sharpe = 0
    if len(dr_list) >= 5:
        m = sum(dr_list) / len(dr_list)
        v = sum((r - m) ** 2 for r in dr_list) / (len(dr_list) - 1)
        s = math.sqrt(v) if v > 0 else 0
        sharpe = round((m / s) * math.sqrt(252), 2) if s > 0 else 0

    return StrategyReport(
        strategy_name=strategy_name,
        period=f"Last {days} days",
        mode=mode,
        total_trades=len(entries),
        wins=len(wins),
        losses=len(losses),
        win_rate=round(len(wins) / len(entries) * 100, 1) if entries else 0,
        gross_pnl=round(gross, 2),
        net_pnl=round(net, 2),
        avg_win=round(avg_win, 2),
        avg_loss=round(avg_loss, 2),
        risk_reward=rr,
        profit_factor=pf,
        sharpe_ratio=sharpe,
        max_drawdown_pct=round(max_dd, 2),
        max_consecutive_wins=max_cw,
        max_consecutive_losses=max_cl,
        avg_holding_minutes=round(avg_hold, 1),
        best_symbol=best_sym,
        worst_symbol=worst_sym,
        best_hour=best_hr,
        worst_hour=worst_hr,
        by_symbol={k: {"trades": v["trades"], "pnl": round(v["pnl"], 2)} for k, v in by_sym.items()},
        by_hour={k: {"trades": v["trades"], "pnl": round(v["pnl"], 2)} for k, v in by_hour.items()},
        equity_curve=eq,
    )


# ---------------------------------------------------------------------------
# Tax Report
# ---------------------------------------------------------------------------
async def generate_tax_report(
    fy: str | None = None,
    mode: str | None = None,
) -> TaxReport:
    """Generate FY tax computation report."""
    today = date.today()
    if fy:
        start_year = int(fy.split("-")[0])
    else:
        start_year = today.year if today.month >= 4 else today.year - 1

    fy_label = f"{start_year}-{(start_year + 1) % 100:02d}"
    fy_start = datetime(start_year, 4, 1, tzinfo=timezone.utc)
    fy_end = datetime(start_year + 1, 3, 31, 23, 59, 59, tzinfo=timezone.utc)

    factory = get_session_factory()
    async with factory() as session:
        query = select(Trade).where(
            Trade.status == "closed",
            Trade.exit_time >= fy_start,
            Trade.exit_time <= fy_end,
        )
        if mode:
            query = query.where(Trade.mode == mode)
        result = await session.execute(query.order_by(Trade.exit_time.asc()))
        trades = list(result.scalars().all())

    entries = [_trade_to_entry(t) for t in trades]

    # Classify trades
    intraday = [e for e in entries if e.holding_minutes < 480]  # <8 hours = intraday
    delivery = [e for e in entries if e.holding_minutes >= 480]

    intraday_pnl = sum(e.net_pnl for e in intraday)
    delivery_pnl = sum(e.net_pnl for e in delivery)
    intraday_turnover = sum(abs(e.pnl) for e in intraday)
    total_pnl = sum(e.net_pnl for e in entries)
    total_charges = sum(e.brokerage for e in entries)
    total_turnover = intraday_turnover
    turnover_crore = total_turnover / 10_000_000

    profit_pct = (total_pnl / total_turnover * 100) if total_turnover > 0 else 0

    audit_required = False
    audit_reason = ""
    if turnover_crore > 10:
        audit_required = True
        audit_reason = f"Turnover Rs.{turnover_crore:.2f} Cr exceeds Rs.10 Cr"
    elif turnover_crore > 2 and profit_pct < 6:
        audit_required = True
        audit_reason = f"Turnover Rs.{turnover_crore:.2f} Cr > Rs.2 Cr and profit {profit_pct:.1f}% < 6%"

    estimated_tax = max(total_pnl * 0.30, 0)

    # Monthly breakdown
    monthly: dict[str, float] = defaultdict(float)
    for e in entries:
        if e.exit_time:
            monthly[e.exit_time[:7]] += e.net_pnl

    advance_schedule = [
        {"date": f"{start_year}-06-15", "pct": 15, "cumulative": 15},
        {"date": f"{start_year}-09-15", "pct": 30, "cumulative": 45},
        {"date": f"{start_year}-12-15", "pct": 30, "cumulative": 75},
        {"date": f"{start_year + 1}-03-15", "pct": 25, "cumulative": 100},
    ]

    return TaxReport(
        fy=fy_label,
        mode=mode or "all",
        intraday_trades=len(intraday),
        intraday_pnl=round(intraday_pnl, 2),
        intraday_turnover=round(intraday_turnover, 2),
        delivery_trades=len(delivery),
        delivery_pnl=round(delivery_pnl, 2),
        total_turnover=round(total_turnover, 2),
        total_turnover_crore=round(turnover_crore, 2),
        total_pnl=round(total_pnl, 2),
        total_charges=round(total_charges, 2),
        net_income=round(total_pnl - total_charges, 2),
        classification="Speculative Business Income (Section 43(5))" if intraday else "Non-speculative",
        profit_pct_of_turnover=round(profit_pct, 2),
        tax_audit_required=audit_required,
        tax_audit_reason=audit_reason,
        estimated_tax=round(estimated_tax, 2),
        advance_tax_schedule=advance_schedule,
        monthly_pnl=[{"month": m, "pnl": round(p, 2)} for m, p in sorted(monthly.items())],
    )


# ---------------------------------------------------------------------------
# Portfolio Report
# ---------------------------------------------------------------------------
async def generate_portfolio_report(mode: str = "paper") -> PortfolioReport:
    """Generate current portfolio health report."""
    from backend.brokers.factory import get_broker

    today = date.today()

    # Broker state
    try:
        broker = get_broker(mode)
        pnl_data = await broker.get_pnl()
        positions = await broker.get_positions()
        total_capital = pnl_data.get("capital", 10000)
        unrealized = pnl_data.get("unrealized_pnl", 0)
    except Exception:
        total_capital = 10000
        positions = []
        unrealized = 0

    # Capital allocator state
    try:
        from backend.core.capital_allocator import (
            CapitalAllocator, build_market_context,
            build_strategy_performances, get_current_drawdown,
        )
        ctx = await build_market_context()
        strat_perfs = await build_strategy_performances(mode)
        dd = await get_current_drawdown(mode)
        allocator = CapitalAllocator(total_capital=total_capital, mode=mode)
        plan = await allocator.compute_allocation(
            strategies=strat_perfs, market_context=ctx,
            current_drawdown_pct=dd, open_position_count=len(positions),
        )
        regime = plan.regime
        regime_conf = plan.regime_confidence
        allocs = {k: {"capital": v.allocated_capital, "weight": v.weight} for k, v in plan.strategy_allocations.items()}
    except Exception:
        regime = "unknown"
        regime_conf = 0
        dd = 0
        allocs = {}

    # Sector exposure from positions
    from backend.api.analytics import _get_sector
    sector_exp: dict[str, float] = defaultdict(float)
    top_holdings = []
    for p in positions:
        sector_exp[_get_sector(p.symbol)] += abs(p.pnl)
        top_holdings.append({
            "symbol": p.symbol, "side": p.side.value,
            "quantity": p.quantity, "pnl": p.pnl,
        })

    # Today's realized P&L
    factory = get_session_factory()
    async with factory() as session:
        day_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
        result = await session.execute(
            select(func.sum(Trade.net_pnl)).where(
                Trade.mode == mode, Trade.status == "closed",
                Trade.exit_time >= day_start,
            )
        )
        realized_today = float(result.scalar_one_or_none() or 0)

    return PortfolioReport(
        date=today.isoformat(),
        mode=mode,
        total_capital=round(total_capital, 2),
        allocated_capital=round(sum(v.get("capital", 0) for v in allocs.values()), 2),
        cash_reserve=round(total_capital - sum(v.get("capital", 0) for v in allocs.values()), 2),
        open_positions=len(positions),
        unrealized_pnl=round(unrealized, 2),
        realized_pnl_today=round(realized_today, 2),
        portfolio_heat_pct=round(sum(abs(p.pnl_pct) for p in positions), 2),
        regime=regime,
        regime_confidence=round(regime_conf, 2),
        drawdown_pct=round(dd, 2),
        strategy_allocations=allocs,
        sector_exposure=dict(sector_exp),
        top_holdings=top_holdings[:10],
    )
