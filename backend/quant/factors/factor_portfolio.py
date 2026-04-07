"""
Factor Portfolio Builder — multi-factor composite scoring and portfolio construction.

Z-score normalises each factor, combines with weights, selects top-N stocks.
"""
from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


def z_score_normalize(values: list[float]) -> list[float]:
    """
    Z-score normalise a list of values.

    Returns list of z-scores (mean=0, std=1).
    Returns all zeros if std is 0.
    """
    if len(values) < 2:
        return [0.0] * len(values)

    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    std = math.sqrt(variance) if variance > 0 else 0.0

    if std == 0:
        return [0.0] * len(values)

    return [round((v - mean) / std, 6) for v in values]


def build_composite_scores(
    stocks: list[str],
    factor_scores: dict[str, list[float]],
    factor_weights: dict[str, float],
) -> list[tuple[str, float]]:
    """
    Build composite factor score for each stock.

    Args:
        stocks:         list of symbol names (ordered)
        factor_scores:  {factor_name: [score_per_stock]} — same order as stocks
        factor_weights: {factor_name: weight} — must sum to ~1.0

    Returns:
        List of (symbol, composite_score), sorted descending.
    """
    n = len(stocks)
    if n == 0:
        return []

    # Z-score normalise each factor
    z_scores: dict[str, list[float]] = {}
    for factor, scores in factor_scores.items():
        if len(scores) != n:
            z_scores[factor] = [0.0] * n
        else:
            z_scores[factor] = z_score_normalize(scores)

    # Weighted composite
    composites: list[float] = [0.0] * n
    for factor, weight in factor_weights.items():
        if factor in z_scores:
            for i in range(n):
                composites[i] += z_scores[factor][i] * weight

    result = list(zip(stocks, [round(c, 6) for c in composites]))
    result.sort(key=lambda x: x[1], reverse=True)
    return result


def select_top_n(
    composite_scores: list[tuple[str, float]],
    top_n: int = 20,
) -> list[str]:
    """
    Select top N stocks by composite score.

    Args:
        composite_scores: [(symbol, score)] sorted descending
        top_n:            number of stocks to select

    Returns:
        List of symbol names.
    """
    return [symbol for symbol, _ in composite_scores[:top_n]]


def build_factor_portfolio(
    stocks: list[str],
    factor_scores: dict[str, list[float]],
    factor_weights: dict[str, float],
    top_n: int = 20,
) -> list[str]:
    """
    End-to-end: compute composite scores and select top-N portfolio.

    Args:
        stocks:         universe of symbols
        factor_scores:  {factor_name: [raw scores]} — one per stock
        factor_weights: {factor_name: weight}
        top_n:          portfolio size

    Returns:
        List of selected symbols.
    """
    composites = build_composite_scores(stocks, factor_scores, factor_weights)
    return select_top_n(composites, top_n)
