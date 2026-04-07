"""
Options Chain — chain data fetching, PCR, max pain, OI analysis.

Fetches options chain from NSE and derives:
- Put-Call Ratio (PCR) — sentiment indicator
- Max Pain — strike where most OI expires worthless
- Support/Resistance from OI walls
- Unusual activity detection (volume > 3× OI)
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Optional

from backend.fo.models import OptionsChainRow, ChainAnalysis

logger = logging.getLogger(__name__)


def compute_pcr(chain: list[OptionsChainRow]) -> float:
    """
    Compute Put-Call Ratio from chain data.

    PCR > 1.2 → oversold (potential bounce)
    PCR < 0.8 → overbought (potential fall)
    """
    total_ce_oi = sum(row.ce_oi for row in chain)
    total_pe_oi = sum(row.pe_oi for row in chain)
    if total_ce_oi == 0:
        return 0.0
    return round(total_pe_oi / total_ce_oi, 2)


def compute_max_pain(chain: list[OptionsChainRow]) -> float:
    """
    Compute max pain strike — where total OI loss is minimized at expiry.

    For each strike K:
      call_pain = sum of (max(0, K - strike) * CE_OI) for all strikes
      put_pain  = sum of (max(0, strike - K) * PE_OI) for all strikes
      total_pain = call_pain + put_pain
    Max pain = strike with minimum total_pain.
    """
    if not chain:
        return 0.0

    strikes = [row.strike for row in chain]
    min_pain = float("inf")
    max_pain_strike = strikes[0] if strikes else 0.0

    for k in strikes:
        call_pain = sum(max(0, k - row.strike) * row.ce_oi for row in chain)
        put_pain = sum(max(0, row.strike - k) * row.pe_oi for row in chain)
        total_pain = call_pain + put_pain

        if total_pain < min_pain:
            min_pain = total_pain
            max_pain_strike = k

    return max_pain_strike


def compute_oi_support_resistance(
    chain: list[OptionsChainRow],
    top_n: int = 3,
) -> tuple[list[float], list[float]]:
    """
    Identify support and resistance from OI concentration.

    Support:    top N strikes by put OI (institutions defending these levels)
    Resistance: top N strikes by call OI

    Returns:
        (support_strikes, resistance_strikes)
    """
    if not chain:
        return [], []

    # Sort by PE OI descending for support
    pe_sorted = sorted(chain, key=lambda r: r.pe_oi, reverse=True)
    support = [row.strike for row in pe_sorted[:top_n]]

    # Sort by CE OI descending for resistance
    ce_sorted = sorted(chain, key=lambda r: r.ce_oi, reverse=True)
    resistance = [row.strike for row in ce_sorted[:top_n]]

    return support, resistance


def detect_unusual_activity(
    chain: list[OptionsChainRow],
    volume_oi_ratio: float = 3.0,
) -> list[dict]:
    """
    Detect unusual options activity where volume >> OI.
    Volume > 3× OI typically indicates institutional positioning.

    Returns list of unusual strikes with details.
    """
    unusual = []
    for row in chain:
        if row.ce_oi > 0 and row.ce_volume > row.ce_oi * volume_oi_ratio:
            unusual.append({
                "strike": row.strike,
                "type": "CE",
                "volume": row.ce_volume,
                "oi": row.ce_oi,
                "ratio": round(row.ce_volume / row.ce_oi, 1),
            })
        if row.pe_oi > 0 and row.pe_volume > row.pe_oi * volume_oi_ratio:
            unusual.append({
                "strike": row.strike,
                "type": "PE",
                "volume": row.pe_volume,
                "oi": row.pe_oi,
                "ratio": round(row.pe_volume / row.pe_oi, 1),
            })
    return unusual


def analyze_chain(chain: list[OptionsChainRow]) -> ChainAnalysis:
    """
    Run full chain analysis: PCR, max pain, support/resistance, IV skew.

    Args:
        chain: list of OptionsChainRow data

    Returns:
        ChainAnalysis with all derived metrics.
    """
    if not chain:
        return ChainAnalysis()

    pcr = compute_pcr(chain)
    max_pain = compute_max_pain(chain)
    support, resistance = compute_oi_support_resistance(chain)

    # IV skew: mean CE IV - mean PE IV
    ce_ivs = [row.ce_iv for row in chain if row.ce_iv > 0]
    pe_ivs = [row.pe_iv for row in chain if row.pe_iv > 0]
    iv_skew = 0.0
    if ce_ivs and pe_ivs:
        iv_skew = sum(ce_ivs) / len(ce_ivs) - sum(pe_ivs) / len(pe_ivs)

    total_ce_oi = sum(row.ce_oi for row in chain)
    total_pe_oi = sum(row.pe_oi for row in chain)

    return ChainAnalysis(
        pcr=pcr,
        max_pain=max_pain,
        support=support,
        resistance=resistance,
        iv_skew=round(iv_skew, 4),
        total_ce_oi=total_ce_oi,
        total_pe_oi=total_pe_oi,
    )
