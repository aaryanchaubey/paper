"""
IV Calculator — Implied Volatility Rank and Percentile.

IV Rank determines buy vs. sell strategy:
  0–30:  Low IV  → prefer option BUYING (cheap premiums)
  30–60: Normal  → both buying and selling work
  60–100: High IV → prefer option SELLING (rich premiums)
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)


def compute_iv_rank(
    current_iv: float,
    iv_high_52w: float,
    iv_low_52w: float,
) -> float:
    """
    IV Rank = (current_IV - 52w_low) / (52w_high - 52w_low) × 100

    Args:
        current_iv:  current implied volatility
        iv_high_52w: 52-week high IV
        iv_low_52w:  52-week low IV

    Returns:
        IV Rank as percentage (0–100). Returns 50.0 if range is zero.
    """
    iv_range = iv_high_52w - iv_low_52w
    if iv_range <= 0:
        return 50.0
    rank = (current_iv - iv_low_52w) / iv_range * 100
    return max(0.0, min(100.0, round(rank, 2)))


def compute_iv_percentile(
    current_iv: float,
    historical_ivs: list[float],
) -> float:
    """
    IV Percentile = % of days in lookback where IV was below current.

    Args:
        current_iv:     current implied volatility
        historical_ivs: list of daily IV values (e.g., 252 days)

    Returns:
        IV Percentile (0–100).
    """
    if not historical_ivs:
        return 50.0
    below = sum(1 for iv in historical_ivs if iv < current_iv)
    return round(below / len(historical_ivs) * 100, 2)


def iv_regime(iv_rank: float) -> str:
    """
    Classify IV regime from IV Rank.

    Returns: "low", "normal", or "high"
    """
    if iv_rank < 30:
        return "low"
    elif iv_rank < 60:
        return "normal"
    else:
        return "high"


def recommend_bias(iv_rank: float) -> str:
    """
    Recommend option buying vs. selling bias based on IV Rank.

    Returns: "buy_options", "either", or "sell_options"
    """
    if iv_rank < 30:
        return "buy_options"
    elif iv_rank < 60:
        return "either"
    else:
        return "sell_options"
