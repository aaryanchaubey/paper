"""
F&O Strategy Selector — matrix-based options strategy selection.

Maps (regime, VIX range, bias) → options strategy.
Each strategy has defined legs, risk profile, and entry conditions.
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Strategy specifications
# ---------------------------------------------------------------------------
STRATEGY_SPECS: dict[str, dict] = {
    "long_call": {
        "legs": [("BUY", "CE", "ATM+1")],
        "rationale": "Bullish with defined risk",
        "max_loss": "premium paid",
        "max_gain": "unlimited",
        "delta_target": 0.4,
        "iv_condition": "iv_rank < 30",
        "exit_rule": "75% gain or 50% loss of premium OR 1 day before expiry",
    },
    "long_put": {
        "legs": [("BUY", "PE", "ATM+1")],
        "rationale": "Bearish with defined risk",
        "max_loss": "premium paid",
        "max_gain": "spot to zero",
        "delta_target": -0.4,
        "iv_condition": "iv_rank < 30",
        "exit_rule": "75% gain or 50% loss of premium OR 1 day before expiry",
    },
    "bull_call_spread": {
        "legs": [("BUY", "CE", "ATM"), ("SELL", "CE", "ATM+2")],
        "rationale": "Defined risk, lower cost, capped gain",
        "max_loss": "net premium paid",
        "max_gain": "spread width - net premium",
        "delta_target": 0.25,
        "iv_condition": None,
        "exit_rule": "50% of max profit achieved",
    },
    "bear_put_spread": {
        "legs": [("BUY", "PE", "ATM"), ("SELL", "PE", "ATM+2")],
        "rationale": "Bearish with defined risk and cost reduction",
        "max_loss": "net premium paid",
        "max_gain": "spread width - net premium",
        "delta_target": -0.25,
        "iv_condition": None,
        "exit_rule": "50% of max profit achieved",
    },
    "short_strangle": {
        "legs": [("SELL", "CE", "OTM+2"), ("SELL", "PE", "OTM+2")],
        "rationale": "Collect premium in low-VIX ranging market",
        "max_loss": "unlimited (must have hard SL)",
        "max_gain": "premium collected",
        "delta_target": 0.0,
        "iv_condition": "iv_rank < 30",
        "exit_rule": "Close if combined position loses 2× premium collected",
    },
    "iron_condor": {
        "legs": [
            ("SELL", "CE", "OTM+2"), ("BUY", "CE", "OTM+4"),
            ("SELL", "PE", "OTM+2"), ("BUY", "PE", "OTM+4"),
        ],
        "rationale": "Limited risk premium collection in volatile range-bound market",
        "max_loss": "spread width - net premium",
        "max_gain": "net premium collected",
        "delta_target": 0.0,
        "iv_condition": "30 <= iv_rank <= 60",
        "exit_rule": "Close when 50% of max profit achieved",
    },
    "long_straddle": {
        "legs": [("BUY", "CE", "ATM"), ("BUY", "PE", "ATM")],
        "rationale": "Profit from big move in either direction",
        "max_loss": "total premium paid",
        "max_gain": "unlimited",
        "delta_target": 0.0,
        "iv_condition": "iv_rank < 25",
        "exit_rule": "Event occurs then close",
    },
    "covered_call": {
        "legs": [("SELL", "CE", "OTM+1")],
        "rationale": "Generate income on existing equity holding",
        "max_loss": "stock downside - premium received",
        "max_gain": "premium + (strike - stock price)",
        "delta_target": -0.3,
        "iv_condition": None,
        "exit_rule": "Expires worthless (keep premium) or buy back at 80% profit",
    },
    "protective_put": {
        "legs": [("BUY", "PE", "ATM+1")],
        "rationale": "Hedge existing equity position — insurance",
        "max_loss": "premium paid",
        "max_gain": "stock downside protection",
        "delta_target": -0.35,
        "iv_condition": None,
        "exit_rule": "Until hedge no longer needed or equity SL triggered",
    },
}

# ---------------------------------------------------------------------------
# Strategy selection matrix
# Key: (regime, vix_low, vix_high, bias) → strategy name
# ---------------------------------------------------------------------------
_STRATEGY_MATRIX: list[tuple[str, int, int, str, str]] = [
    # (regime,         vix_lo, vix_hi, bias,      strategy)
    ("trending_up",    0,  15, "bullish",  "long_call"),
    ("trending_up",    0,  15, "neutral",  "bull_call_spread"),
    ("trending_down",  0,  15, "bearish",  "long_put"),
    ("trending_down",  0,  15, "neutral",  "bear_put_spread"),
    ("ranging",        0,  18, "neutral",  "short_strangle"),
    ("ranging",        0,  18, "bullish",  "covered_call"),
    ("volatile",      18,  30, "neutral",  "iron_condor"),
    ("volatile",      30,  99, "neutral",  "long_straddle"),
    ("volatile",      30,  99, "bearish",  "long_put"),
    # Hedge: works across all regimes/VIX
    ("any",            0,  99, "hedge",    "protective_put"),
]


def select_strategy(
    regime: str,
    vix: float,
    bias: str = "neutral",
) -> Optional[str]:
    """
    Select the best F&O strategy from the matrix.

    Args:
        regime: market regime (trending_up/down, ranging, volatile)
        vix:    India VIX value
        bias:   directional bias (bullish, bearish, neutral, hedge)

    Returns:
        Strategy name (key into STRATEGY_SPECS), or None if no match.
    """
    for r, vix_lo, vix_hi, b, strategy in _STRATEGY_MATRIX:
        if (r == regime or r == "any") and vix_lo <= vix < vix_hi and b == bias:
            return strategy
    return None


def get_strategy_spec(name: str) -> Optional[dict]:
    """Get full specification for a strategy."""
    return STRATEGY_SPECS.get(name)


def get_strategy_legs(name: str) -> list[tuple[str, str, str]]:
    """Get the leg definitions for a strategy."""
    spec = STRATEGY_SPECS.get(name)
    if not spec:
        return []
    return list(spec.get("legs", []))


def check_iv_condition(strategy_name: str, iv_rank: float) -> tuple[bool, str]:
    """
    Check if IV conditions are met for a strategy.

    Returns:
        (allowed, reason)
    """
    spec = STRATEGY_SPECS.get(strategy_name)
    if not spec:
        return False, f"Unknown strategy: {strategy_name}"

    condition = spec.get("iv_condition")
    if not condition:
        return True, "ok"

    # Parse simple conditions
    if "iv_rank < " in condition:
        threshold = float(condition.split("< ")[1])
        if iv_rank >= threshold:
            return False, f"IV Rank {iv_rank:.0f} >= {threshold:.0f} (need low IV for {strategy_name})"
    elif "<= iv_rank <=" in condition:
        parts = condition.replace("iv_rank", "").replace("<=", "").split()
        try:
            lo, hi = float(parts[0]), float(parts[1])
            if not (lo <= iv_rank <= hi):
                return False, f"IV Rank {iv_rank:.0f} outside [{lo:.0f}, {hi:.0f}] for {strategy_name}"
        except (ValueError, IndexError):
            pass

    return True, "ok"
