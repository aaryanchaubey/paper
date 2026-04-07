"""
Monte Carlo Simulation — bootstrap resampling of trade returns.

Randomly resamples historical trade returns (with replacement) to simulate
possible future equity curves. Answers: "What's the worst we could
realistically experience?"
"""
from __future__ import annotations

import logging
import random
from typing import Optional

from backend.backtest.models import MonteCarloResult

logger = logging.getLogger(__name__)


def run_monte_carlo(
    trade_returns: list[float],
    num_simulations: int = 10000,
    num_trades: int = 252,
    starting_capital: float = 10000.0,
    seed: Optional[int] = None,
) -> MonteCarloResult:
    """
    Bootstrap Monte Carlo simulation.

    Randomly samples from historical trade returns (with replacement)
    to build simulated equity curves.

    Args:
        trade_returns:    list of per-trade return fractions
                          (e.g., [0.02, -0.01, 0.015, ...])
        num_simulations:  number of simulation runs
        num_trades:       trades per simulation (e.g., 252 for ~1 year)
        starting_capital: initial capital for each simulation
        seed:             random seed for reproducibility

    Returns:
        MonteCarloResult with VaR, median, probability of loss.
    """
    if not trade_returns:
        return MonteCarloResult(
            starting_capital=starting_capital,
            median_return=starting_capital,
            var_95=starting_capital,
            var_99=starting_capital,
            probability_loss=0.0,
            best_case=starting_capital,
            worst_case=starting_capital,
        )

    if seed is not None:
        random.seed(seed)

    final_equities: list[float] = []

    for _ in range(num_simulations):
        equity = starting_capital
        for _ in range(num_trades):
            r = random.choice(trade_returns)
            equity *= (1 + r)
        final_equities.append(equity)

    final_equities.sort()
    n = len(final_equities)

    def percentile(pct: float) -> float:
        idx = int(pct / 100 * n)
        idx = max(0, min(n - 1, idx))
        return final_equities[idx]

    loss_count = sum(1 for e in final_equities if e < starting_capital)

    return MonteCarloResult(
        num_simulations=num_simulations,
        num_trades_per_sim=num_trades,
        median_return=round(percentile(50), 2),
        var_95=round(percentile(5), 2),
        var_99=round(percentile(1), 2),
        probability_loss=round(loss_count / n, 4),
        best_case=round(percentile(95), 2),
        worst_case=round(percentile(1), 2),
        starting_capital=starting_capital,
    )


def compute_max_drawdown_distribution(
    trade_returns: list[float],
    num_simulations: int = 5000,
    num_trades: int = 252,
    seed: Optional[int] = None,
) -> dict:
    """
    Simulate distribution of max drawdowns.

    Returns:
        dict with median, 95th percentile, and worst-case max drawdown.
    """
    if not trade_returns:
        return {"median_dd": 0.0, "dd_95": 0.0, "worst_dd": 0.0}

    if seed is not None:
        random.seed(seed)

    max_drawdowns: list[float] = []

    for _ in range(num_simulations):
        equity = 1.0
        peak = 1.0
        max_dd = 0.0

        for _ in range(num_trades):
            r = random.choice(trade_returns)
            equity *= (1 + r)
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak if peak > 0 else 0
            if dd > max_dd:
                max_dd = dd

        max_drawdowns.append(max_dd)

    max_drawdowns.sort()
    n = len(max_drawdowns)

    def percentile(pct: float) -> float:
        idx = max(0, min(n - 1, int(pct / 100 * n)))
        return max_drawdowns[idx]

    return {
        "median_dd": round(percentile(50), 4),
        "dd_95": round(percentile(95), 4),
        "worst_dd": round(percentile(99), 4),
    }
