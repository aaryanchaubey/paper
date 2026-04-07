"""
Backtest Module — strategy validation framework.

Public API:
    from backend.backtest import (
        generate_report,
        compute_metrics,
        check_approval,
        run_monte_carlo,
        BacktestReport,
    )
"""
from backend.backtest.models import (
    BacktestReport, TradeResult, MonteCarloResult,
    WalkForwardWindow, COST_MODEL,
)
from backend.backtest.cost_model import (
    compute_trade_costs, apply_slippage, estimate_round_trip_cost_pct,
)
from backend.backtest.metrics import compute_metrics
from backend.backtest.walk_forward import (
    generate_windows, compute_walk_forward_efficiency, classify_wfe,
)
from backend.backtest.monte_carlo import (
    run_monte_carlo, compute_max_drawdown_distribution,
)
from backend.backtest.overfitting_detector import (
    detect_overfitting, compute_parameter_sensitivity,
    compute_degrees_of_freedom_ratio, combined_overfitting_score,
)
from backend.backtest.approval_gate import (
    check_approval, get_approval_summary, APPROVAL_THRESHOLDS,
)
from backend.backtest.reporter import generate_report

__all__ = [
    "BacktestReport",
    "TradeResult",
    "MonteCarloResult",
    "WalkForwardWindow",
    "COST_MODEL",
    "compute_trade_costs",
    "apply_slippage",
    "estimate_round_trip_cost_pct",
    "compute_metrics",
    "generate_windows",
    "compute_walk_forward_efficiency",
    "classify_wfe",
    "run_monte_carlo",
    "compute_max_drawdown_distribution",
    "detect_overfitting",
    "compute_parameter_sensitivity",
    "compute_degrees_of_freedom_ratio",
    "combined_overfitting_score",
    "check_approval",
    "get_approval_summary",
    "APPROVAL_THRESHOLDS",
    "generate_report",
]
