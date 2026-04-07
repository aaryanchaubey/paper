"""
Cointegration — simplified pair-finding for statistical arbitrage.

Uses correlation + spread stationarity heuristics to find mean-reverting
pairs without requiring statsmodels. For production, use Engle-Granger.
"""
from __future__ import annotations

import logging
import math

from backend.quant.stat_arb.half_life import compute_half_life

logger = logging.getLogger(__name__)


def compute_correlation(prices_a: list[float], prices_b: list[float]) -> float:
    """
    Pearson correlation between two price series.

    Returns:
        Correlation coefficient (-1 to 1). Returns 0 if insufficient data.
    """
    n = min(len(prices_a), len(prices_b))
    if n < 10:
        return 0.0

    a = prices_a[-n:]
    b = prices_b[-n:]

    mean_a = sum(a) / n
    mean_b = sum(b) / n

    cov = sum((a[i] - mean_a) * (b[i] - mean_b) for i in range(n)) / (n - 1)
    var_a = sum((v - mean_a) ** 2 for v in a) / (n - 1)
    var_b = sum((v - mean_b) ** 2 for v in b) / (n - 1)

    denom = math.sqrt(var_a * var_b)
    if denom == 0:
        return 0.0

    return round(cov / denom, 6)


def compute_hedge_ratio(prices_a: list[float], prices_b: list[float]) -> float:
    """
    Simple OLS hedge ratio: β = Σ(a × b) / Σ(a²), mean-centered.

    spread = prices_b - β × prices_a

    Returns:
        Hedge ratio. Returns 1.0 if computation fails.
    """
    n = min(len(prices_a), len(prices_b))
    if n < 10:
        return 1.0

    a = prices_a[-n:]
    b = prices_b[-n:]

    mean_a = sum(a) / n
    mean_b = sum(b) / n

    sum_ab = sum((a[i] - mean_a) * (b[i] - mean_b) for i in range(n))
    sum_aa = sum((a[i] - mean_a) ** 2 for i in range(n))

    if sum_aa == 0:
        return 1.0

    return round(sum_ab / sum_aa, 6)


def compute_spread(
    prices_a: list[float],
    prices_b: list[float],
    hedge_ratio: float,
) -> list[float]:
    """
    Compute price spread: spread = b - hedge_ratio × a.

    Returns:
        Spread series (same length as shorter input).
    """
    n = min(len(prices_a), len(prices_b))
    a = prices_a[-n:]
    b = prices_b[-n:]
    return [round(b[i] - hedge_ratio * a[i], 4) for i in range(n)]


def check_spread_stationarity(spread: list[float]) -> bool:
    """
    Simplified stationarity check: is the spread mean-reverting?

    Uses half-life < 15 days as the criterion.
    For production, use ADF test from statsmodels.

    Returns:
        True if spread appears stationary (mean-reverting).
    """
    hl = compute_half_life(spread)
    return hl < 15


def find_cointegrated_pairs(
    stock_prices: dict[str, list[float]],
    min_correlation: float = 0.80,
    max_half_life: float = 15.0,
) -> list[dict]:
    """
    Find pairs of stocks that appear cointegrated.

    Step 1: High correlation filter (> 0.80)
    Step 2: Compute hedge ratio and spread
    Step 3: Check if spread is mean-reverting (half-life < 15 days)

    Args:
        stock_prices:     {symbol: [daily_prices]}
        min_correlation:  minimum Pearson correlation to consider
        max_half_life:    maximum half-life for mean-reversion

    Returns:
        List of dicts: {pair, correlation, hedge_ratio, half_life}
    """
    symbols = list(stock_prices.keys())
    pairs: list[dict] = []

    for i in range(len(symbols)):
        for j in range(i + 1, len(symbols)):
            s1, s2 = symbols[i], symbols[j]
            p1, p2 = stock_prices[s1], stock_prices[s2]

            corr = compute_correlation(p1, p2)
            if abs(corr) < min_correlation:
                continue

            hr = compute_hedge_ratio(p1, p2)
            spread = compute_spread(p1, p2, hr)
            hl = compute_half_life(spread)

            if hl < max_half_life:
                pairs.append({
                    "pair": (s1, s2),
                    "correlation": corr,
                    "hedge_ratio": hr,
                    "half_life": hl,
                })

    return pairs
