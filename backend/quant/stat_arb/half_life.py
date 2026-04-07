"""
Half-Life Calculator — Ornstein-Uhlenbeck mean-reversion speed.

Half-life tells how many days a spread takes to revert halfway to mean.
Only trade pairs with half-life < 15 days (fast reversion).
"""
from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


def compute_half_life(spread: list[float]) -> float:
    """
    Estimate mean-reversion half-life from spread series using OLS on
    the OU process: Δspread(t) = θ × spread(t-1) + ε

    Half-life = -ln(2) / θ

    Args:
        spread: time series of spread values (oldest first)

    Returns:
        Half-life in trading days. Returns float('inf') if not mean-reverting.
    """
    if len(spread) < 10:
        return float("inf")

    # y = Δspread, x = lagged spread
    y = [spread[i] - spread[i - 1] for i in range(1, len(spread))]
    x = spread[:-1]

    n = len(y)
    if n < 2:
        return float("inf")

    # Simple OLS: θ = Σ(x_i × y_i) / Σ(x_i²)
    sum_xy = sum(xi * yi for xi, yi in zip(x, y))
    sum_xx = sum(xi * xi for xi in x)

    if sum_xx == 0:
        return float("inf")

    theta = sum_xy / sum_xx

    # θ must be negative for mean-reversion
    if theta >= 0:
        return float("inf")

    half_life = -math.log(2) / theta
    return round(half_life, 2)


def is_fast_reverting(spread: list[float], max_half_life: float = 15.0) -> bool:
    """Check if spread reverts fast enough for profitable trading."""
    hl = compute_half_life(spread)
    return hl < max_half_life
