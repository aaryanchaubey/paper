"""
Reporter — assemble BacktestReport from metrics, Monte Carlo, and walk-forward.

Combines all validation components into a single BacktestReport scorecard.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Optional

from backend.backtest.models import (
    BacktestReport, TradeResult, MonteCarloResult, WalkForwardWindow,
)
from backend.backtest.metrics import compute_metrics
from backend.backtest.monte_carlo import run_monte_carlo
from backend.backtest.walk_forward import compute_walk_forward_efficiency
from backend.backtest.overfitting_detector import (
    detect_overfitting, compute_parameter_sensitivity, combined_overfitting_score,
    compute_degrees_of_freedom_ratio,
)
from backend.backtest.approval_gate import check_approval

logger = logging.getLogger(__name__)


def generate_report(
    strategy_name: str,
    trades: list[TradeResult],
    initial_capital: float = 1_000_000,
    walk_forward_windows: list[WalkForwardWindow] | None = None,
    sharpe_grid: list[float] | None = None,
    num_params: int = 3,
    benchmark_return_pct: float = 0.0,
    mc_simulations: int = 10000,
    mc_trades: int = 252,
    mc_seed: Optional[int] = None,
) -> BacktestReport:
    """
    Generate a complete BacktestReport from trade data and validation results.

    Args:
        strategy_name:        strategy identifier
        trades:               list of TradeResult (chronologically ordered)
        initial_capital:      starting capital
        walk_forward_windows: WF windows with train/test Sharpe filled in
        sharpe_grid:          Sharpe values from parameter sensitivity test
        num_params:           number of strategy parameters
        benchmark_return_pct: benchmark return for alpha computation
        mc_simulations:       Monte Carlo simulation count
        mc_trades:            trades per MC simulation
        mc_seed:              random seed for MC reproducibility

    Returns:
        Fully populated BacktestReport with approval verdict.
    """
    # Step 1: Compute base metrics
    metrics = compute_metrics(trades, initial_capital)

    # Step 2: Monte Carlo
    trade_returns = [t.return_pct for t in trades]
    mc_result = run_monte_carlo(
        trade_returns,
        num_simulations=mc_simulations,
        num_trades=mc_trades,
        starting_capital=initial_capital,
        seed=mc_seed,
    )

    # Step 3: Walk-Forward Efficiency
    wf_windows = walk_forward_windows or []
    wfe = compute_walk_forward_efficiency(wf_windows)

    # Step 4: Parameter sensitivity
    if sharpe_grid and len(sharpe_grid) >= 2:
        param_sens, param_cv = compute_parameter_sensitivity(sharpe_grid)
    else:
        param_sens, param_cv = "unknown", 0.0

    # Step 5: Overfitting detection
    dof_risk, _ = compute_degrees_of_freedom_ratio(num_params, metrics["total_trades"])
    overfit_risk = combined_overfitting_score(wfe, param_sens, dof_risk)

    # Step 6: Alpha / Beta
    cagr = metrics["cagr_pct"]
    alpha = cagr - benchmark_return_pct

    # Step 7: Date range
    dated_trades = [t for t in trades if t.entry_date and t.exit_date]
    period_start = min((t.entry_date for t in dated_trades), default=None)
    period_end = max((t.exit_date for t in dated_trades), default=None)

    # Step 8: Build report
    report = BacktestReport(
        strategy_name=strategy_name,
        period_start=period_start,
        period_end=period_end,
        total_trades=metrics["total_trades"],
        win_count=metrics["win_count"],
        loss_count=metrics["loss_count"],
        win_rate=metrics["win_rate"],
        total_return_pct=metrics["total_return_pct"],
        cagr_pct=cagr,
        benchmark_return_pct=benchmark_return_pct,
        alpha=alpha,
        sharpe_ratio=metrics["sharpe_ratio"],
        sortino_ratio=metrics["sortino_ratio"],
        calmar_ratio=metrics["calmar_ratio"],
        max_drawdown_pct=metrics["max_drawdown_pct"],
        avg_drawdown_pct=metrics["avg_drawdown_pct"],
        max_drawdown_duration_days=metrics["max_drawdown_duration_days"],
        profit_factor=metrics["profit_factor"],
        expectancy=metrics["expectancy"],
        avg_winner_pct=metrics["avg_winner_pct"],
        avg_loser_pct=metrics["avg_loser_pct"],
        win_loss_ratio=metrics["win_loss_ratio"],
        max_consecutive_wins=metrics["max_consecutive_wins"],
        max_consecutive_losses=metrics["max_consecutive_losses"],
        monte_carlo=mc_result,
        parameter_sensitivity=overfit_risk,
        walk_forward_efficiency=wfe,
        walk_forward_windows=wf_windows,
        total_costs=metrics["total_costs"],
        trades=trades,
        equity_curve=metrics["equity_curve"],
    )

    # Step 9: Approval gate
    gate_metrics = {
        "total_trades": report.total_trades,
        "sharpe_ratio": report.sharpe_ratio,
        "sortino_ratio": report.sortino_ratio,
        "max_drawdown_pct": report.max_drawdown_pct,
        "profit_factor": report.profit_factor,
        "calmar_ratio": report.calmar_ratio,
        "walk_forward_efficiency": report.walk_forward_efficiency,
        "max_consecutive_losses": report.max_consecutive_losses,
        "alpha": report.alpha,
        "parameter_sensitivity": report.parameter_sensitivity,
    }

    approved, reasons = check_approval(gate_metrics)
    report.approved_for_live = approved
    report.rejection_reasons = reasons

    return report
