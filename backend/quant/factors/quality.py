"""
Quality Factor — ROE, FCF yield, low leverage composite.

High-quality companies: high return on equity, strong free cash flow,
low debt-to-equity. Best risk-adjusted factor in Indian markets.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def compute_quality_score(
    roe: float,
    fcf_yield: float,
    debt_to_equity: float,
    weights: tuple[float, float, float] = (0.4, 0.35, 0.25),
) -> float:
    """
    Composite quality score.

    Higher ROE and FCF yield = better. Lower D/E = better.
    D/E is inverted so that lower leverage gives higher score.

    Args:
        roe:            Return on Equity as fraction (e.g., 0.20 = 20%)
        fcf_yield:      Free Cash Flow yield as fraction
        debt_to_equity: Debt / Equity ratio (lower = better)
        weights:        (ROE weight, FCF weight, leverage weight)

    Returns:
        Composite quality score (higher = better quality).
    """
    roe_score = max(0.0, roe)
    fcf_score = max(0.0, fcf_yield)
    # Invert D/E: use 1/(1+D/E) so 0 debt → 1.0, high debt → low score
    lev_score = 1.0 / (1.0 + max(0.0, debt_to_equity))

    score = (roe_score * weights[0]
             + fcf_score * weights[1]
             + lev_score * weights[2])
    return round(score, 6)


def rank_by_quality(
    fundamentals: list[dict],
) -> list[tuple[str, float]]:
    """
    Rank stocks by quality score (descending — highest quality first).

    Args:
        fundamentals: list of dicts with keys:
            symbol, roe, fcf_yield, debt_to_equity

    Returns:
        List of (symbol, quality_score), highest first.
    """
    scored = []
    for f in fundamentals:
        score = compute_quality_score(
            roe=f.get("roe", 0),
            fcf_yield=f.get("fcf_yield", 0),
            debt_to_equity=f.get("debt_to_equity", 0),
        )
        scored.append((f["symbol"], score))

    scored.sort(key=lambda x: x[1], reverse=True)
    return scored
