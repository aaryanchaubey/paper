"""
Mean Reversion Signals — RSI extreme, Bollinger reversion, gap fill.

Short-term mean-reversion patterns that exploit temporary dislocations
in structurally sound stocks.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Signal definitions
# ---------------------------------------------------------------------------
MEAN_REVERSION_SIGNALS: dict[str, dict] = {
    "rsi_extreme": {
        "buy_condition": "RSI(14) < 25 AND 52-week return > 20%",
        "sell_condition": "RSI(14) > 75 AND 52-week return < -20%",
        "rationale": "Short-term oversold in structurally strong stocks",
    },
    "bollinger_reversion": {
        "buy_condition": "Price < lower BB (2.5σ) AND volume < avg",
        "sell_condition": "Price returns to middle band",
        "rationale": "Low-volume touches are exhaustion, not breakdowns",
    },
    "gap_fill": {
        "buy_condition": "Stock gaps down > 3% on no news AND sector flat",
        "target": "Fill 50–100% of gap (gap fill probability ~70%)",
        "rationale": "Institutional orders create temporary imbalance",
    },
}


def check_rsi_extreme_buy(
    rsi: float,
    return_52w: float,
    rsi_threshold: float = 25.0,
    min_52w_return: float = 0.20,
) -> tuple[bool, str]:
    """
    RSI extreme buy signal: oversold + structurally strong.

    Args:
        rsi:            current RSI(14) value
        return_52w:     52-week return as fraction (e.g., 0.30 = 30%)
        rsi_threshold:  RSI below this = oversold
        min_52w_return: minimum 52-week return to confirm structural strength

    Returns:
        (signal_triggered, reason)
    """
    if rsi < rsi_threshold and return_52w > min_52w_return:
        return True, f"RSI {rsi:.1f} < {rsi_threshold} with 52w return {return_52w:.1%}"
    return False, ""


def check_rsi_extreme_sell(
    rsi: float,
    return_52w: float,
    rsi_threshold: float = 75.0,
    max_52w_return: float = -0.20,
) -> tuple[bool, str]:
    """RSI extreme sell: overbought + structurally weak."""
    if rsi > rsi_threshold and return_52w < max_52w_return:
        return True, f"RSI {rsi:.1f} > {rsi_threshold} with 52w return {return_52w:.1%}"
    return False, ""


def check_bollinger_reversion(
    price: float,
    lower_bb: float,
    middle_bb: float,
    volume: int,
    avg_volume: float,
    bb_multiplier: float = 2.5,
) -> tuple[bool, str]:
    """
    Bollinger Band reversion buy signal.

    Triggered when price touches lower band on low volume
    (exhaustion move, not a breakdown).

    Args:
        price:       current price
        lower_bb:    lower Bollinger Band value
        middle_bb:   middle band (SMA)
        volume:      current volume
        avg_volume:  average volume (20-day)

    Returns:
        (signal_triggered, reason)
    """
    if price <= lower_bb and volume < avg_volume:
        target = middle_bb
        return True, f"Price {price:.2f} ≤ lower BB {lower_bb:.2f}, low volume, target={target:.2f}"
    return False, ""


def check_gap_fill(
    current_price: float,
    prev_close: float,
    sector_change_pct: float = 0.0,
    min_gap_pct: float = 0.03,
    max_sector_move: float = 0.01,
) -> tuple[bool, dict]:
    """
    Gap fill buy signal: stock gaps down significantly while sector is flat.

    Args:
        current_price:     current/open price
        prev_close:        previous day's close
        sector_change_pct: sector index change % (as fraction)
        min_gap_pct:       minimum gap down % to trigger (default 3%)
        max_sector_move:   max sector move to consider "flat"

    Returns:
        (signal_triggered, details)
    """
    if prev_close <= 0:
        return False, {}

    gap_pct = (current_price - prev_close) / prev_close

    if gap_pct < -min_gap_pct and abs(sector_change_pct) < max_sector_move:
        gap_50_target = prev_close + (current_price - prev_close) * 0.5
        gap_100_target = prev_close
        return True, {
            "gap_pct": round(gap_pct * 100, 2),
            "target_50pct": round(gap_50_target, 2),
            "target_100pct": round(gap_100_target, 2),
            "reason": f"Gap down {gap_pct:.1%} with sector flat ({sector_change_pct:.1%})",
        }

    return False, {}
