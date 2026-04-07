"""
Value Factor — P/E, P/B, EV/EBITDA composite z-score.

Low valuation multiples → high value score. Computed as inverse
of multiples, then z-scored within sector for fair comparison.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def compute_value_score(
    pe_ratio: float,
    pb_ratio: float,
    ev_ebitda: float,
    weights: tuple[float, float, float] = (0.4, 0.3, 0.3),
) -> float:
    """
    Composite value score from valuation multiples.

    Uses inverse of each ratio (lower multiple = higher score).

    Args:
        pe_ratio:   Price / Earnings ratio
        pb_ratio:   Price / Book ratio
        ev_ebitda:  Enterprise Value / EBITDA ratio
        weights:    (PE weight, PB weight, EV/EBITDA weight)

    Returns:
        Composite value score (higher = cheaper = more attractive).
        Returns 0.0 for invalid inputs.
    """
    inv_pe = 1.0 / pe_ratio if pe_ratio > 0 else 0.0
    inv_pb = 1.0 / pb_ratio if pb_ratio > 0 else 0.0
    inv_ev = 1.0 / ev_ebitda if ev_ebitda > 0 else 0.0

    score = inv_pe * weights[0] + inv_pb * weights[1] + inv_ev * weights[2]
    return round(score, 6)


def rank_by_value(
    fundamentals: list[dict],
) -> list[tuple[str, float]]:
    """
    Rank stocks by composite value score (descending — cheapest first).

    Args:
        fundamentals: list of dicts with keys:
            symbol, pe_ratio, pb_ratio, ev_ebitda

    Returns:
        List of (symbol, value_score), highest (cheapest) first.
    """
    scored = []
    for f in fundamentals:
        score = compute_value_score(
            pe_ratio=f.get("pe_ratio", 0),
            pb_ratio=f.get("pb_ratio", 0),
            ev_ebitda=f.get("ev_ebitda", 0),
        )
        scored.append((f["symbol"], score))

    scored.sort(key=lambda x: x[1], reverse=True)
    return scored
