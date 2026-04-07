"""
F&O Module — Futures & Options automation.

Public API:
    from backend.fo import (
        select_strategy,
        select_strike,
        compute_greeks,
        analyze_chain,
        FoRiskManager,
    )
"""
from backend.fo.strategy_selector import select_strategy, get_strategy_spec
from backend.fo.strike_selector import select_strike, get_atm_strike
from backend.fo.greeks_engine import compute_greeks, aggregate_portfolio_greeks
from backend.fo.options_chain import analyze_chain, compute_pcr, compute_max_pain
from backend.fo.iv_calculator import compute_iv_rank, compute_iv_percentile, iv_regime
from backend.fo.expiry_manager import (
    compute_dte,
    get_next_weekly_expiry,
    get_next_monthly_expiry,
)
from backend.fo.futures_manager import compute_futures_size, compute_basis
from backend.fo.fo_risk_manager import FoRiskManager

__all__ = [
    "select_strategy",
    "get_strategy_spec",
    "select_strike",
    "get_atm_strike",
    "compute_greeks",
    "aggregate_portfolio_greeks",
    "analyze_chain",
    "compute_pcr",
    "compute_max_pain",
    "compute_iv_rank",
    "compute_iv_percentile",
    "iv_regime",
    "compute_dte",
    "get_next_weekly_expiry",
    "get_next_monthly_expiry",
    "compute_futures_size",
    "compute_basis",
    "FoRiskManager",
]
