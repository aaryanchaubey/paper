"""
Momentum Factor — 12-1 skip-month momentum score.

12-month return minus last 1-month return (skip the most recent month
to avoid short-term reversal effect). Classic Jegadeesh & Titman (1993).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def compute_momentum_score(
    prices: list[float],
    lookback_long: int = 252,
    skip_short: int = 21,
) -> float:
    """
    12-1 skip-month momentum.

    Args:
        prices:         chronological daily close prices (oldest first)
        lookback_long:  total lookback period in trading days (default ~12 months)
        skip_short:     days to skip from recent end (default ~1 month)

    Returns:
        Momentum score as return fraction (e.g., 0.25 = 25%).
        Returns 0.0 if insufficient data.
    """
    if len(prices) < lookback_long + 1:
        return 0.0

    price_today = prices[-1]
    price_12m_ago = prices[-(lookback_long + 1)]
    price_1m_ago = prices[-(skip_short + 1)]

    if price_12m_ago <= 0 or price_1m_ago <= 0:
        return 0.0

    ret_12m = (price_today / price_12m_ago) - 1
    ret_1m = (price_today / price_1m_ago) - 1

    return round(ret_12m - ret_1m, 6)


def rank_by_momentum(
    stock_prices: dict[str, list[float]],
    lookback_long: int = 252,
    skip_short: int = 21,
) -> list[tuple[str, float]]:
    """
    Rank stocks by momentum score (descending).

    Args:
        stock_prices: {symbol: [daily_close_prices]}

    Returns:
        List of (symbol, momentum_score), highest first.
    """
    scored = []
    for symbol, prices in stock_prices.items():
        score = compute_momentum_score(prices, lookback_long, skip_short)
        scored.append((symbol, score))

    scored.sort(key=lambda x: x[1], reverse=True)
    return scored
