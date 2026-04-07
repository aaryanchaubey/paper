"""
Metrics — compute performance metrics from a list of trade results.

CAGR, Sharpe, Sortino, Calmar, drawdowns, profit factor, expectancy,
win/loss streaks, holding periods. All from pure trade data — no DB.
"""
from __future__ import annotations

import logging
import math
from datetime import date

from backend.backtest.models import TradeResult

logger = logging.getLogger(__name__)

# Annualisation factor (trading days)
TRADING_DAYS_PER_YEAR = 252
RISK_FREE_RATE = 0.065  # India 10yr govt bond ~6.5%


def compute_metrics(
    trades: list[TradeResult],
    initial_capital: float = 1_000_000,
    risk_free_rate: float = RISK_FREE_RATE,
) -> dict:
    """
    Compute comprehensive performance metrics from trade results.

    Args:
        trades:          list of TradeResult objects (chronologically ordered)
        initial_capital: starting capital
        risk_free_rate:  annual risk-free rate

    Returns:
        dict with all performance metrics.
    """
    if not trades:
        return _empty_metrics()

    # ----- Basic counts -----
    total = len(trades)
    winners = [t for t in trades if t.is_winner]
    losers = [t for t in trades if not t.is_winner]
    win_count = len(winners)
    loss_count = len(losers)
    win_rate = win_count / total * 100 if total > 0 else 0

    # ----- Returns -----
    returns = [t.return_pct for t in trades]
    total_net_pnl = sum(t.net_pnl for t in trades)
    total_return_pct = total_net_pnl / initial_capital * 100

    # ----- Equity curve -----
    equity_curve = _build_equity_curve(trades, initial_capital)

    # ----- CAGR -----
    cagr = _compute_cagr(trades, initial_capital, total_net_pnl)

    # ----- Drawdowns -----
    max_dd_pct, avg_dd_pct, max_dd_duration = _compute_drawdowns(equity_curve)

    # ----- Sharpe -----
    sharpe = _compute_sharpe(returns, risk_free_rate)

    # ----- Sortino -----
    sortino = _compute_sortino(returns, risk_free_rate)

    # ----- Calmar -----
    calmar = cagr / abs(max_dd_pct) if max_dd_pct != 0 else 0.0

    # ----- Profit factor -----
    gross_wins = sum(t.net_pnl for t in winners)
    gross_losses = abs(sum(t.net_pnl for t in losers))
    profit_factor = gross_wins / gross_losses if gross_losses > 0 else (
        float("inf") if gross_wins > 0 else 0.0
    )

    # ----- Expectancy -----
    expectancy = total_net_pnl / total if total > 0 else 0

    # ----- Win/Loss averages -----
    avg_winner_pct = (
        sum(t.return_pct for t in winners) / win_count if win_count else 0
    )
    avg_loser_pct = (
        sum(t.return_pct for t in losers) / loss_count if loss_count else 0
    )
    win_loss_ratio = (
        abs(avg_winner_pct / avg_loser_pct) if avg_loser_pct != 0 else 0
    )

    # ----- Streaks -----
    max_consec_wins, max_consec_losses = _compute_streaks(trades)

    # ----- Costs -----
    total_costs = sum(t.total_cost for t in trades)

    return {
        "total_trades": total,
        "win_count": win_count,
        "loss_count": loss_count,
        "win_rate": round(win_rate, 2),
        "total_return_pct": round(total_return_pct, 4),
        "total_net_pnl": round(total_net_pnl, 2),
        "cagr_pct": round(cagr, 4),
        "sharpe_ratio": round(sharpe, 4),
        "sortino_ratio": round(sortino, 4),
        "calmar_ratio": round(calmar, 4),
        "max_drawdown_pct": round(max_dd_pct, 4),
        "avg_drawdown_pct": round(avg_dd_pct, 4),
        "max_drawdown_duration_days": max_dd_duration,
        "profit_factor": round(profit_factor, 4),
        "expectancy": round(expectancy, 2),
        "avg_winner_pct": round(avg_winner_pct, 4),
        "avg_loser_pct": round(avg_loser_pct, 4),
        "win_loss_ratio": round(win_loss_ratio, 4),
        "max_consecutive_wins": max_consec_wins,
        "max_consecutive_losses": max_consec_losses,
        "total_costs": round(total_costs, 2),
        "equity_curve": equity_curve,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _empty_metrics() -> dict:
    return {
        "total_trades": 0, "win_count": 0, "loss_count": 0, "win_rate": 0.0,
        "total_return_pct": 0.0, "total_net_pnl": 0.0, "cagr_pct": 0.0,
        "sharpe_ratio": 0.0, "sortino_ratio": 0.0, "calmar_ratio": 0.0,
        "max_drawdown_pct": 0.0, "avg_drawdown_pct": 0.0,
        "max_drawdown_duration_days": 0, "profit_factor": 0.0,
        "expectancy": 0.0, "avg_winner_pct": 0.0, "avg_loser_pct": 0.0,
        "win_loss_ratio": 0.0, "max_consecutive_wins": 0,
        "max_consecutive_losses": 0, "total_costs": 0.0, "equity_curve": [],
    }


def _build_equity_curve(
    trades: list[TradeResult],
    initial_capital: float,
) -> list[float]:
    """Build equity curve from sequential trades."""
    curve = [initial_capital]
    equity = initial_capital
    for t in trades:
        equity += t.net_pnl
        curve.append(round(equity, 2))
    return curve


def _compute_cagr(
    trades: list[TradeResult],
    initial_capital: float,
    total_pnl: float,
) -> float:
    """Compute Compound Annual Growth Rate."""
    final_capital = initial_capital + total_pnl
    if initial_capital <= 0 or final_capital <= 0:
        return 0.0

    # Estimate years from trade dates
    dated = [t for t in trades if t.entry_date and t.exit_date]
    if dated:
        first_date = min(t.entry_date for t in dated)
        last_date = max(t.exit_date for t in dated)
        days = max(1, (last_date - first_date).days)
        years = days / 365.0
    else:
        # Fallback: estimate from number of trades
        years = len(trades) / TRADING_DAYS_PER_YEAR
        years = max(years, 0.01)

    return (math.pow(final_capital / initial_capital, 1 / years) - 1) * 100


def _compute_drawdowns(equity_curve: list[float]) -> tuple[float, float, int]:
    """
    Compute max drawdown %, average drawdown %, and max drawdown duration.

    Returns:
        (max_dd_pct, avg_dd_pct, max_dd_duration_days)
    """
    if len(equity_curve) < 2:
        return 0.0, 0.0, 0

    peak = equity_curve[0]
    max_dd = 0.0
    drawdowns: list[float] = []
    dd_start = 0
    max_dd_dur = 0
    current_dur = 0

    for i, val in enumerate(equity_curve):
        if val > peak:
            peak = val
            current_dur = 0
        else:
            dd = (peak - val) / peak if peak > 0 else 0
            if dd > 0:
                drawdowns.append(dd)
                current_dur += 1
            if dd > max_dd:
                max_dd = dd
            if current_dur > max_dd_dur:
                max_dd_dur = current_dur

    avg_dd = sum(drawdowns) / len(drawdowns) if drawdowns else 0.0
    return max_dd, avg_dd, max_dd_dur


def _compute_sharpe(
    returns: list[float],
    risk_free_rate: float,
) -> float:
    """Annualised Sharpe ratio from per-trade returns."""
    if len(returns) < 2:
        return 0.0

    mean_r = sum(returns) / len(returns)
    # Annualise: assume returns are per-trade, estimate trades per year
    trades_per_year = min(len(returns), TRADING_DAYS_PER_YEAR)

    variance = sum((r - mean_r) ** 2 for r in returns) / (len(returns) - 1)
    std = variance ** 0.5
    if std == 0:
        return 0.0

    # Daily risk-free rate equivalent
    rf_per_trade = risk_free_rate / trades_per_year

    sharpe = (mean_r - rf_per_trade) / std * math.sqrt(trades_per_year)
    return sharpe


def _compute_sortino(
    returns: list[float],
    risk_free_rate: float,
) -> float:
    """Annualised Sortino ratio (uses only downside deviation)."""
    if len(returns) < 2:
        return 0.0

    mean_r = sum(returns) / len(returns)
    trades_per_year = min(len(returns), TRADING_DAYS_PER_YEAR)
    rf_per_trade = risk_free_rate / trades_per_year

    downside = [r for r in returns if r < rf_per_trade]
    if not downside:
        return float("inf") if mean_r > rf_per_trade else 0.0

    down_var = sum((r - rf_per_trade) ** 2 for r in downside) / len(downside)
    down_std = down_var ** 0.5
    if down_std == 0:
        return 0.0

    sortino = (mean_r - rf_per_trade) / down_std * math.sqrt(trades_per_year)
    return sortino


def _compute_streaks(trades: list[TradeResult]) -> tuple[int, int]:
    """Compute max consecutive wins and losses."""
    max_wins = 0
    max_losses = 0
    current_wins = 0
    current_losses = 0

    for t in trades:
        if t.is_winner:
            current_wins += 1
            current_losses = 0
        else:
            current_losses += 1
            current_wins = 0
        max_wins = max(max_wins, current_wins)
        max_losses = max(max_losses, current_losses)

    return max_wins, max_losses
