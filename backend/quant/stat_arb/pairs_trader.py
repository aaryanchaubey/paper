"""
Pairs Trader — entry/exit/stop rules for statistical arbitrage pairs.

Monitors spread z-score and generates signals when spread deviates
from historical mean, expecting mean-reversion.
"""
from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Trading rules
# ---------------------------------------------------------------------------
PAIRS_TRADE_RULES: dict = {
    "entry_zscore": 2.0,        # Enter when spread is 2 σ from mean
    "exit_zscore": 0.5,         # Exit when spread reverts to 0.5 σ
    "stop_loss_z": 3.5,         # Stop if spread widens to 3.5 σ
    "holding_limit_days": 20,   # Max holding period
    "min_half_life": 2,         # Don't trade if too noisy
    "max_half_life": 15,        # Don't trade if too slow
}


def compute_zscore(spread: list[float], lookback: int = 60) -> float:
    """
    Compute z-score of the most recent spread value.

    z = (current - mean) / std

    Args:
        spread:   spread time series (oldest first)
        lookback: number of days for mean/std calculation

    Returns:
        z-score of the latest spread value.
    """
    if len(spread) < max(lookback, 2):
        return 0.0

    window = spread[-lookback:]
    mean = sum(window) / len(window)
    variance = sum((v - mean) ** 2 for v in window) / (len(window) - 1)
    std = math.sqrt(variance) if variance > 0 else 0.0

    if std == 0:
        return 0.0

    current = spread[-1]
    return round((current - mean) / std, 4)


def generate_pair_signal(
    spread: list[float],
    current_position: str = "none",
    holding_days: int = 0,
    rules: dict | None = None,
) -> dict:
    """
    Generate trading signal for a pair based on spread z-score.

    Args:
        spread:           spread time series (oldest first)
        current_position: "none", "long_spread", or "short_spread"
        holding_days:     how many days the current position has been held
        rules:            override PAIRS_TRADE_RULES

    Returns:
        dict with action, zscore, reason
        action: "enter_long" | "enter_short" | "exit" | "stop_loss" | "hold" | "none"
    """
    r = {**PAIRS_TRADE_RULES, **(rules or {})}
    z = compute_zscore(spread)

    result = {"action": "none", "zscore": z, "reason": ""}

    # Holding limit check
    if current_position != "none" and holding_days >= r["holding_limit_days"]:
        result["action"] = "exit"
        result["reason"] = f"Holding limit reached ({holding_days} days)"
        return result

    if current_position == "none":
        # Entry signals
        if z >= r["entry_zscore"]:
            result["action"] = "enter_short"
            result["reason"] = f"Spread z={z:.2f} ≥ {r['entry_zscore']} — short spread (expect reversion down)"
        elif z <= -r["entry_zscore"]:
            result["action"] = "enter_long"
            result["reason"] = f"Spread z={z:.2f} ≤ -{r['entry_zscore']} — long spread (expect reversion up)"
    else:
        # Exit / stop signals for existing position
        if current_position == "long_spread":
            if z >= -r["exit_zscore"]:
                result["action"] = "exit"
                result["reason"] = f"Spread reverted: z={z:.2f} ≥ -{r['exit_zscore']}"
            elif z <= -r["stop_loss_z"]:
                result["action"] = "stop_loss"
                result["reason"] = f"Stop loss: z={z:.2f} ≤ -{r['stop_loss_z']}"
            else:
                result["action"] = "hold"
                result["reason"] = f"Holding long spread: z={z:.2f}"
        elif current_position == "short_spread":
            if z <= r["exit_zscore"]:
                result["action"] = "exit"
                result["reason"] = f"Spread reverted: z={z:.2f} ≤ {r['exit_zscore']}"
            elif z >= r["stop_loss_z"]:
                result["action"] = "stop_loss"
                result["reason"] = f"Stop loss: z={z:.2f} ≥ {r['stop_loss_z']}"
            else:
                result["action"] = "hold"
                result["reason"] = f"Holding short spread: z={z:.2f}"

    return result
