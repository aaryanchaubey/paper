"""
Advanced Analytics & Indian Charges/Tax REST API.

GET /api/analytics/performance       — Sharpe, Sortino, profit factor, drawdown, expectancy
GET /api/analytics/streaks           — Win/loss streaks, tilt detection
GET /api/analytics/time-analysis     — P&L by hour and day-of-week
GET /api/analytics/symbol-breakdown  — Per-symbol and per-sector P&L
GET /api/analytics/strategy-comparison — Side-by-side strategy metrics
GET /api/analytics/charges           — Indian brokerage/STT/GST breakdown
GET /api/analytics/tax-estimate      — FY tax estimation with turnover
"""
from __future__ import annotations

import math
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, extract
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.constants import IST
from backend.db.factory import get_db
from backend.db.models import CapitalHistory, DailyPnL, Trade

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analytics", tags=["analytics"])

# ---------------------------------------------------------------------------
# NSE Sector mapping for Indian stocks
# ---------------------------------------------------------------------------
SECTOR_MAP: dict[str, str] = {
    # Banking & Finance
    "HDFCBANK": "Banking", "ICICIBANK": "Banking", "SBIN": "Banking",
    "KOTAKBANK": "Banking", "AXISBANK": "Banking", "INDUSINDBK": "Banking",
    "BANKBARODA": "Banking", "CANBK": "Banking", "PNB": "Banking",
    "FEDERALBNK": "Banking", "AUBANK": "Banking", "BANDHANBNK": "Banking",
    "IDFCFIRSTB": "Banking", "BAJFINANCE": "Finance", "BAJAJFINSV": "Finance",
    "HDFCLIFE": "Finance", "SBILIFE": "Finance", "ICICIGI": "Finance",
    "ICICIPRULI": "Finance", "HDFCAMC": "Finance", "CHOLAFIN": "Finance",
    "MUTHOOTFIN": "Finance", "ABCAPITAL": "Finance",
    # IT
    "TCS": "IT", "INFY": "IT", "WIPRO": "IT", "HCLTECH": "IT",
    "TECHM": "IT", "LTIM": "IT", "MPHASIS": "IT", "COFORGE": "IT",
    "PERSISTENT": "IT", "TATAELXSI": "IT",
    # Pharma
    "SUNPHARMA": "Pharma", "DRREDDY": "Pharma", "DIVISLAB": "Pharma",
    "CIPLA": "Pharma", "APOLLOHOSP": "Pharma", "TORNTPHARM": "Pharma",
    "LUPIN": "Pharma", "BIOCON": "Pharma", "ALKEM": "Pharma", "AUROPHARMA": "Pharma",
    # Auto
    "TATAMOTORS": "Auto", "MARUTI": "Auto", "EICHERMOT": "Auto",
    "HEROMOTOCO": "Auto", "BAJAJ-AUTO": "Auto", "M&M": "Auto",
    # Metal
    "JSWSTEEL": "Metal", "HINDALCO": "Metal", "TATASTEEL": "Metal",
    "VEDL": "Metal", "NATIONALUM": "Metal",
    # FMCG
    "HINDUNILVR": "FMCG", "ITC": "FMCG", "BRITANNIA": "FMCG",
    "NESTLEIND": "FMCG", "TATACONSUM": "FMCG", "MARICO": "FMCG",
    "GODREJCP": "FMCG", "DABUR": "FMCG", "COLPAL": "FMCG",
    # Energy
    "RELIANCE": "Energy", "POWERGRID": "Energy", "NTPC": "Energy",
    "ONGC": "Energy", "COALINDIA": "Energy", "BPCL": "Energy",
    "GAIL": "Energy", "IOC": "Energy",
    # Others
    "LT": "Industrial", "TITAN": "Consumer", "ASIANPAINT": "Consumer",
    "ADANIENT": "Conglomerate", "ADANIPORTS": "Infrastructure",
}


def _get_sector(symbol: str) -> str:
    return SECTOR_MAP.get(symbol.upper(), "Other")


# ---------------------------------------------------------------------------
# Helper: load closed trades with filters
# ---------------------------------------------------------------------------
async def _load_trades(
    db: AsyncSession,
    mode: Optional[str] = None,
    strategy: Optional[str] = None,
    days: Optional[int] = None,
) -> list[Trade]:
    query = select(Trade).where(Trade.status == "closed")
    if mode:
        query = query.where(Trade.mode == mode)
    if strategy:
        query = query.where(func.lower(Trade.strategy) == strategy.lower())
    if days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.where(Trade.exit_time >= cutoff)
    query = query.order_by(Trade.exit_time.asc())
    result = await db.execute(query)
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# 1. Performance Metrics
# ---------------------------------------------------------------------------
@router.get("/performance")
async def performance_metrics(
    mode: Optional[str] = Query(None),
    strategy: Optional[str] = Query(None),
    days: int = Query(90, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
) -> dict:
    trades = await _load_trades(db, mode, strategy, days)
    if not trades:
        return {"total_trades": 0, "message": "No closed trades found"}

    pnls = [float(t.net_pnl or 0) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]

    total = len(pnls)
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = (win_count / total) * 100 if total > 0 else 0

    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    net_pnl = sum(pnls)

    avg_win = (gross_profit / win_count) if win_count > 0 else 0
    avg_loss = (gross_loss / loss_count) if loss_count > 0 else 0
    risk_reward = (avg_win / avg_loss) if avg_loss > 0 else 0
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else float("inf") if gross_profit > 0 else 0
    expectancy = (win_rate / 100 * avg_win) - ((1 - win_rate / 100) * avg_loss)

    # Daily returns for Sharpe/Sortino
    daily_returns = _compute_daily_returns(trades)
    sharpe = _sharpe_ratio(daily_returns)
    sortino = _sortino_ratio(daily_returns)

    # Drawdown
    max_dd_pct, max_dd_duration = _max_drawdown(pnls)

    # Calmar = CAGR / max_drawdown
    if days > 0 and max_dd_pct > 0:
        annualized_return = (net_pnl / max(abs(sum(pnls)), 1)) * (252 / min(days, 252))
        calmar = annualized_return / (max_dd_pct / 100) if max_dd_pct > 0 else 0
    else:
        calmar = 0

    recovery_factor = (net_pnl / (max_dd_pct / 100 * abs(net_pnl))) if max_dd_pct > 0 and net_pnl != 0 else 0

    return {
        "total_trades": total,
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate": round(win_rate, 2),
        "gross_profit": round(gross_profit, 2),
        "gross_loss": round(gross_loss, 2),
        "net_pnl": round(net_pnl, 2),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "risk_reward_ratio": round(risk_reward, 2),
        "profit_factor": round(profit_factor, 2) if profit_factor != float("inf") else None,
        "expectancy": round(expectancy, 2),
        "sharpe_ratio": round(sharpe, 2),
        "sortino_ratio": round(sortino, 2),
        "calmar_ratio": round(calmar, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "max_drawdown_duration_days": max_dd_duration,
        "recovery_factor": round(recovery_factor, 2),
    }


def _compute_daily_returns(trades: list[Trade]) -> list[float]:
    """Group trades by exit date and compute daily net returns."""
    by_date: dict[str, float] = defaultdict(float)
    for t in trades:
        if t.exit_time:
            d = t.exit_time.strftime("%Y-%m-%d")
            by_date[d] += float(t.net_pnl or 0)
    return list(by_date.values())


def _sharpe_ratio(daily_returns: list[float], risk_free_annual: float = 0.07) -> float:
    """Annualized Sharpe ratio. Risk-free = India 10Y bond yield ~7%."""
    if len(daily_returns) < 2:
        return 0.0
    rf_daily = (1 + risk_free_annual) ** (1 / 252) - 1
    excess = [r - rf_daily for r in daily_returns]
    mean = sum(excess) / len(excess)
    variance = sum((r - mean) ** 2 for r in excess) / (len(excess) - 1)
    std = math.sqrt(variance) if variance > 0 else 0
    if std == 0:
        return 0.0
    return (mean / std) * math.sqrt(252)


def _sortino_ratio(daily_returns: list[float], risk_free_annual: float = 0.07) -> float:
    """Annualized Sortino ratio (downside deviation only)."""
    if len(daily_returns) < 2:
        return 0.0
    rf_daily = (1 + risk_free_annual) ** (1 / 252) - 1
    excess = [r - rf_daily for r in daily_returns]
    mean = sum(excess) / len(excess)
    downside = [min(r, 0) ** 2 for r in excess]
    downside_dev = math.sqrt(sum(downside) / len(downside)) if downside else 0
    if downside_dev == 0:
        return 0.0
    return (mean / downside_dev) * math.sqrt(252)


def _max_drawdown(pnls: list[float]) -> tuple[float, int]:
    """Compute max drawdown % and duration in trades from cumulative P&L series."""
    if not pnls:
        return 0.0, 0
    cumulative = []
    running = 0
    for p in pnls:
        running += p
        cumulative.append(running)

    peak = cumulative[0]
    max_dd = 0.0
    max_dd_duration = 0
    current_dd_start = 0

    for i, val in enumerate(cumulative):
        if val > peak:
            peak = val
            current_dd_start = i
        dd = ((peak - val) / abs(peak)) * 100 if peak != 0 else 0
        if dd > max_dd:
            max_dd = dd
            max_dd_duration = i - current_dd_start

    return max_dd, max_dd_duration


# ---------------------------------------------------------------------------
# 2. Streaks
# ---------------------------------------------------------------------------
@router.get("/streaks")
async def streak_analysis(
    mode: Optional[str] = Query(None),
    strategy: Optional[str] = Query(None),
    days: int = Query(90, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
) -> dict:
    trades = await _load_trades(db, mode, strategy, days)
    if not trades:
        return {"total_trades": 0}

    outcomes = ["W" if float(t.net_pnl or 0) > 0 else "L" for t in trades]

    # Current streak
    current_type = outcomes[-1] if outcomes else ""
    current_len = 0
    for o in reversed(outcomes):
        if o == current_type:
            current_len += 1
        else:
            break

    # Longest streaks
    max_win = max_loss = 0
    cur_win = cur_loss = 0
    for o in outcomes:
        if o == "W":
            cur_win += 1
            cur_loss = 0
            max_win = max(max_win, cur_win)
        else:
            cur_loss += 1
            cur_win = 0
            max_loss = max(max_loss, cur_loss)

    # Tilt detection: 3+ consecutive losses AND next trade has larger qty
    tilt_detected = False
    for i in range(3, len(trades)):
        if all(float(trades[i - j].net_pnl or 0) <= 0 for j in range(1, 4)):
            if trades[i].quantity > trades[i - 1].quantity:
                tilt_detected = True
                break

    # Per-strategy streaks
    strategy_streaks: dict[str, dict] = {}
    by_strat: dict[str, list] = defaultdict(list)
    for t in trades:
        by_strat[t.strategy or "unknown"].append("W" if float(t.net_pnl or 0) > 0 else "L")

    for sname, results in by_strat.items():
        sw = sl = cw = cl = 0
        for r in results:
            if r == "W":
                cw += 1
                cl = 0
                sw = max(sw, cw)
            else:
                cl += 1
                cw = 0
                sl = max(sl, cl)
        strategy_streaks[sname.lower()] = {
            "longest_win": sw,
            "longest_loss": sl,
            "current": results[-1] if results else "",
            "current_length": sum(1 for _ in []),  # placeholder
        }
        # compute current length for strategy
        ct = results[-1] if results else ""
        cl2 = 0
        for r in reversed(results):
            if r == ct:
                cl2 += 1
            else:
                break
        strategy_streaks[sname.lower()]["current_length"] = cl2

    return {
        "total_trades": len(trades),
        "current_streak": current_type,
        "current_streak_length": current_len,
        "longest_win_streak": max_win,
        "longest_loss_streak": max_loss,
        "tilt_detected": tilt_detected,
        "strategy_streaks": strategy_streaks,
    }


# ---------------------------------------------------------------------------
# 3. Time-of-day analysis
# ---------------------------------------------------------------------------
@router.get("/time-analysis")
async def time_analysis(
    mode: Optional[str] = Query(None),
    strategy: Optional[str] = Query(None),
    days: int = Query(90, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
) -> dict:
    trades = await _load_trades(db, mode, strategy, days)
    if not trades:
        return {"total_trades": 0}

    # Hourly buckets (IST)
    hourly: dict[str, dict] = {}
    for h in range(9, 16):
        for m in (0, 30):
            if h == 9 and m == 0:
                continue  # market not open yet at 9:00
            if h == 15 and m == 30:
                continue
            label = f"{h:02d}:{m:02d}"
            hourly[label] = {"pnl": 0, "trades": 0, "wins": 0}

    # Day-of-week
    dow_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    daily: dict[str, dict] = {d: {"pnl": 0, "trades": 0, "wins": 0} for d in dow_names}

    for t in trades:
        if not t.entry_time:
            continue
        # Convert to IST
        entry_ist = t.entry_time.astimezone(IST) if t.entry_time.tzinfo else t.entry_time
        hour = entry_ist.hour
        minute = 0 if entry_ist.minute < 30 else 30
        label = f"{hour:02d}:{minute:02d}"
        pnl = float(t.net_pnl or 0)

        if label in hourly:
            hourly[label]["pnl"] += pnl
            hourly[label]["trades"] += 1
            if pnl > 0:
                hourly[label]["wins"] += 1

        weekday = entry_ist.weekday()
        if weekday < 5:
            dow = dow_names[weekday]
            daily[dow]["pnl"] += pnl
            daily[dow]["trades"] += 1
            if pnl > 0:
                daily[dow]["wins"] += 1

    # Best/worst
    hourly_list = [{"hour": k, **v, "avg_pnl": round(v["pnl"] / v["trades"], 2) if v["trades"] > 0 else 0} for k, v in hourly.items()]
    best_hour = max(hourly_list, key=lambda x: x["pnl"]) if hourly_list else None
    worst_hour = min(hourly_list, key=lambda x: x["pnl"]) if hourly_list else None

    daily_list = [{"day": k, **v, "avg_pnl": round(v["pnl"] / v["trades"], 2) if v["trades"] > 0 else 0} for k, v in daily.items()]
    best_day = max(daily_list, key=lambda x: x["pnl"]) if daily_list else None
    worst_day = min(daily_list, key=lambda x: x["pnl"]) if daily_list else None

    return {
        "total_trades": len(trades),
        "hourly": hourly_list,
        "daily": daily_list,
        "best_hour": best_hour["hour"] if best_hour else None,
        "worst_hour": worst_hour["hour"] if worst_hour else None,
        "best_day": best_day["day"] if best_day else None,
        "worst_day": worst_day["day"] if worst_day else None,
    }


# ---------------------------------------------------------------------------
# 4. Symbol breakdown
# ---------------------------------------------------------------------------
@router.get("/symbol-breakdown")
async def symbol_breakdown(
    mode: Optional[str] = Query(None),
    strategy: Optional[str] = Query(None),
    days: int = Query(90, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
) -> dict:
    trades = await _load_trades(db, mode, strategy, days)
    if not trades:
        return {"total_trades": 0}

    by_symbol: dict[str, dict] = defaultdict(lambda: {"pnl": 0, "trades": 0, "wins": 0, "losses": 0})
    for t in trades:
        s = t.symbol or "UNKNOWN"
        pnl = float(t.net_pnl or 0)
        by_symbol[s]["pnl"] += pnl
        by_symbol[s]["trades"] += 1
        if pnl > 0:
            by_symbol[s]["wins"] += 1
        else:
            by_symbol[s]["losses"] += 1

    symbols = []
    for sym, data in sorted(by_symbol.items(), key=lambda x: x[1]["pnl"], reverse=True):
        wr = (data["wins"] / data["trades"] * 100) if data["trades"] > 0 else 0
        symbols.append({
            "symbol": sym,
            "sector": _get_sector(sym),
            "pnl": round(data["pnl"], 2),
            "trades": data["trades"],
            "wins": data["wins"],
            "losses": data["losses"],
            "win_rate": round(wr, 1),
        })

    # Sector aggregation
    by_sector: dict[str, dict] = defaultdict(lambda: {"pnl": 0, "trades": 0, "wins": 0})
    for s in symbols:
        sec = s["sector"]
        by_sector[sec]["pnl"] += s["pnl"]
        by_sector[sec]["trades"] += s["trades"]
        by_sector[sec]["wins"] += s["wins"]

    sectors = [
        {
            "sector": sec,
            "pnl": round(data["pnl"], 2),
            "trades": data["trades"],
            "win_rate": round((data["wins"] / data["trades"] * 100), 1) if data["trades"] > 0 else 0,
        }
        for sec, data in sorted(by_sector.items(), key=lambda x: x[1]["pnl"], reverse=True)
    ]

    best = symbols[0] if symbols else None
    worst = symbols[-1] if symbols else None

    return {
        "total_trades": len(trades),
        "symbols": symbols,
        "sectors": sectors,
        "best_symbol": best["symbol"] if best else None,
        "worst_symbol": worst["symbol"] if worst else None,
    }


# ---------------------------------------------------------------------------
# 5. Strategy comparison
# ---------------------------------------------------------------------------
@router.get("/strategy-comparison")
async def strategy_comparison(
    mode: Optional[str] = Query(None),
    days: int = Query(90, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
) -> dict:
    trades = await _load_trades(db, mode, days=days)
    if not trades:
        return {"strategies": []}

    by_strat: dict[str, list[Trade]] = defaultdict(list)
    for t in trades:
        by_strat[t.strategy or "unknown"].append(t)

    results = []
    daily_returns_map: dict[str, dict[str, float]] = {}

    for sname, strades in by_strat.items():
        pnls = [float(t.net_pnl or 0) for t in strades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        dr = _compute_daily_returns(strades)
        daily_returns_map[sname] = {}
        for t in strades:
            if t.exit_time:
                d = t.exit_time.strftime("%Y-%m-%d")
                daily_returns_map[sname][d] = daily_returns_map[sname].get(d, 0) + float(t.net_pnl or 0)

        gp = sum(wins)
        gl = abs(sum(losses))
        max_dd, _ = _max_drawdown(pnls)

        results.append({
            "strategy": sname.lower(),
            "total_trades": len(pnls),
            "win_rate": round((len(wins) / len(pnls) * 100), 2) if pnls else 0,
            "net_pnl": round(sum(pnls), 2),
            "avg_pnl": round(sum(pnls) / len(pnls), 2) if pnls else 0,
            "profit_factor": round(gp / gl, 2) if gl > 0 else None,
            "sharpe_ratio": round(_sharpe_ratio(dr), 2),
            "max_drawdown_pct": round(max_dd, 2),
            "avg_win": round(gp / len(wins), 2) if wins else 0,
            "avg_loss": round(gl / len(losses), 2) if losses else 0,
        })

    # Correlation matrix (pairwise daily return correlation)
    strat_names = list(daily_returns_map.keys())
    all_dates = sorted(set(d for dr in daily_returns_map.values() for d in dr))
    correlation: dict[str, dict[str, float]] = {}

    if len(strat_names) >= 2 and len(all_dates) >= 5:
        for s1 in strat_names:
            correlation[s1.lower()] = {}
            for s2 in strat_names:
                r1 = [daily_returns_map[s1].get(d, 0) for d in all_dates]
                r2 = [daily_returns_map[s2].get(d, 0) for d in all_dates]
                correlation[s1.lower()][s2.lower()] = round(_pearson(r1, r2), 2)

    return {
        "strategies": results,
        "correlation": correlation,
    }


def _pearson(x: list[float], y: list[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    mx, my = sum(x) / n, sum(y) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    if sx == 0 or sy == 0:
        return 0.0
    return cov / (sx * sy)


# ---------------------------------------------------------------------------
# 6. Indian Brokerage/Charges Breakdown
# ---------------------------------------------------------------------------
# Rates as of 2024 — equity intraday segment
STT_RATE = 0.00025          # 0.025% sell-side
EXCHANGE_NSE_RATE = 0.0000325   # 0.00325%
GST_RATE = 0.18             # 18% on (brokerage + exchange charges)
SEBI_FEE_PER_CRORE = 10.0   # Rs.10 per crore turnover
STAMP_DUTY_RATE = 0.00003   # 0.003% buy-side
BROKERAGE_FLAT = 20.0        # Rs.20 flat or 0.03% whichever is lower
BROKERAGE_PCT = 0.0003       # 0.03%


def _compute_charges(turnover: float, num_trades: int, sell_turnover: float, buy_turnover: float) -> dict:
    """Compute Indian equity intraday charges."""
    brokerage = min(BROKERAGE_FLAT * num_trades, turnover * BROKERAGE_PCT)
    stt = sell_turnover * STT_RATE
    exchange = turnover * EXCHANGE_NSE_RATE
    gst = (brokerage + exchange) * GST_RATE
    sebi = (turnover / 10_000_000) * SEBI_FEE_PER_CRORE
    stamp = buy_turnover * STAMP_DUTY_RATE
    total = brokerage + stt + exchange + gst + sebi + stamp

    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_charges": round(exchange, 2),
        "gst": round(gst, 2),
        "sebi_fee": round(sebi, 2),
        "stamp_duty": round(stamp, 2),
        "total_charges": round(total, 2),
    }


@router.get("/charges")
async def charges_breakdown(
    mode: Optional[str] = Query(None),
    period: str = Query("month", pattern="^(day|week|month|year|all)$"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cutoff_map = {"day": 1, "week": 7, "month": 30, "year": 365, "all": 36500}
    days = cutoff_map.get(period, 30)

    trades = await _load_trades(db, mode, days=days)
    if not trades:
        return {"total_trades": 0, "charges": {}}

    total_turnover = 0.0
    sell_turnover = 0.0
    buy_turnover = 0.0
    num_orders = 0

    for t in trades:
        entry = float(t.entry_price or 0)
        exit_p = float(t.exit_price or 0)
        qty = t.quantity or 0

        buy_val = entry * qty
        sell_val = exit_p * qty
        total_turnover += buy_val + sell_val
        buy_turnover += buy_val
        sell_turnover += sell_val
        num_orders += 2  # entry + exit

    charges = _compute_charges(total_turnover, num_orders, sell_turnover, buy_turnover)
    gross_pnl = sum(float(t.pnl or 0) for t in trades)
    net_after_charges = gross_pnl - charges["total_charges"]

    return {
        "period": period,
        "total_trades": len(trades),
        "total_turnover": round(total_turnover, 2),
        "gross_pnl": round(gross_pnl, 2),
        "net_after_charges": round(net_after_charges, 2),
        "charges": charges,
        "charges_as_pct_of_turnover": round((charges["total_charges"] / total_turnover * 100), 4) if total_turnover > 0 else 0,
        "charges_as_pct_of_profit": round((charges["total_charges"] / gross_pnl * 100), 2) if gross_pnl > 0 else None,
    }


# ---------------------------------------------------------------------------
# 7. Tax Estimation (India FY)
# ---------------------------------------------------------------------------
@router.get("/tax-estimate")
async def tax_estimate(
    fy: Optional[str] = Query(None, description="Financial year e.g. '2024-25'. Defaults to current FY."),
    db: AsyncSession = Depends(get_db),
) -> dict:
    # Determine FY date range (April 1 to March 31)
    today = date.today()
    if fy:
        try:
            start_year = int(fy.split("-")[0])
        except (ValueError, IndexError):
            start_year = today.year if today.month >= 4 else today.year - 1
    else:
        start_year = today.year if today.month >= 4 else today.year - 1

    fy_start = datetime(start_year, 4, 1, tzinfo=timezone.utc)
    fy_end = datetime(start_year + 1, 3, 31, 23, 59, 59, tzinfo=timezone.utc)
    fy_label = f"{start_year}-{(start_year + 1) % 100:02d}"

    # Load all closed trades in FY
    query = select(Trade).where(
        Trade.status == "closed",
        Trade.exit_time >= fy_start,
        Trade.exit_time <= fy_end,
    ).order_by(Trade.exit_time.asc())
    result = await db.execute(query)
    trades = list(result.scalars().all())

    if not trades:
        return {"fy": fy_label, "total_trades": 0}

    # Turnover calculation (as per IT Act for equity intraday)
    # Turnover = sum of absolute(profit/loss) per trade
    intraday_turnover = sum(abs(float(t.pnl or 0)) for t in trades)
    intraday_pnl = sum(float(t.net_pnl or 0) for t in trades)

    # Turnover threshold for tax audit
    turnover_crore = intraday_turnover / 10_000_000
    profit_pct_of_turnover = (intraday_pnl / intraday_turnover * 100) if intraday_turnover > 0 else 0

    # Tax audit required if:
    # - Turnover > 10 Cr (unconditional audit)
    # - Turnover > 2 Cr AND profit < 6% of turnover
    audit_required = False
    audit_reason = ""
    if turnover_crore > 10:
        audit_required = True
        audit_reason = f"Turnover Rs.{turnover_crore:.2f} Cr exceeds Rs.10 Cr threshold"
    elif turnover_crore > 2 and profit_pct_of_turnover < 6:
        audit_required = True
        audit_reason = (
            f"Turnover Rs.{turnover_crore:.2f} Cr > Rs.2 Cr "
            f"and profit {profit_pct_of_turnover:.1f}% < 6% of turnover"
        )

    # STCG estimate (speculative income for intraday, taxed at slab rate)
    # Simplified: assume 30% slab for estimation
    estimated_tax_30_pct = max(intraday_pnl * 0.30, 0)

    # Advance tax dates
    advance_tax_schedule = [
        {"date": f"{start_year}-06-15", "pct": 15, "cumulative": 15},
        {"date": f"{start_year}-09-15", "pct": 30, "cumulative": 45},
        {"date": f"{start_year}-12-15", "pct": 30, "cumulative": 75},
        {"date": f"{start_year + 1}-03-15", "pct": 25, "cumulative": 100},
    ]

    return {
        "fy": fy_label,
        "total_trades": len(trades),
        "intraday_pnl": round(intraday_pnl, 2),
        "intraday_turnover": round(intraday_turnover, 2),
        "turnover_crore": round(turnover_crore, 2),
        "profit_pct_of_turnover": round(profit_pct_of_turnover, 2),
        "classification": "Speculative Business Income (Section 43(5))",
        "tax_audit_required": audit_required,
        "tax_audit_reason": audit_reason,
        "estimated_tax_at_30pct": round(estimated_tax_30_pct, 2),
        "advance_tax_schedule": advance_tax_schedule,
        "note": "This is an estimate. Consult a CA for actual tax computation.",
    }
