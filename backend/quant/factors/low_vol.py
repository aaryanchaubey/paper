"""
Low Volatility Factor — 252-day return standard deviation, ranked ascending.

Low-vol anomaly: stocks with lowest historical volatility tend to deliver
higher risk-adjusted returns. Underperforms in strong bull markets.
"""
from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


def compute_volatility(
    prices: list[float],
    lookback: int = 252,
) -> float:
    """
    Compute annualised return volatility from daily prices.

    Args:
        prices:   chronological daily close prices (oldest first)
        lookback: number of days to use (default ~1 year)

    Returns:
        Annualised volatility as fraction (e.g., 0.25 = 25%).
        Returns float('inf') if insufficient data.
    """
    if len(prices) < max(lookback, 2) + 1:
        return float("inf")

    recent = prices[-(lookback + 1):]
    daily_returns = [
        (recent[i] / recent[i - 1]) - 1
        for i in range(1, len(recent))
        if recent[i - 1] > 0
    ]

    if len(daily_returns) < 2:
        return float("inf")

    mean_r = sum(daily_returns) / len(daily_returns)
    variance = sum((r - mean_r) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
    daily_vol = math.sqrt(variance)

    # Annualise
    return round(daily_vol * math.sqrt(252), 6)


def compute_low_vol_score(
    prices: list[float],
    lookback: int = 252,
) -> float:
    """
    Low-volatility score: inverse of volatility.

    Higher score = lower volatility = more attractive for low-vol factor.

    Returns:
        1 / volatility (or 0 if infinite vol).
    """
    vol = compute_volatility(prices, lookback)
    if vol <= 0 or vol == float("inf"):
        return 0.0
    return round(1.0 / vol, 6)


def rank_by_low_vol(
    stock_prices: dict[str, list[float]],
    lookback: int = 252,
) -> list[tuple[str, float]]:
    """
    Rank stocks by volatility ascending (lowest vol first).

    Returns:
        List of (symbol, volatility), lowest first.
    """
    scored = []
    for symbol, prices in stock_prices.items():
        vol = compute_volatility(prices, lookback)
        scored.append((symbol, vol))

    scored.sort(key=lambda x: x[1])
    return scored
