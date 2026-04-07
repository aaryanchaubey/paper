"""
Position Sizer — Kelly-inspired position sizing.

Computes per-trade quantity using regime awareness, signal confidence,
intelligence score, and remaining daily loss budget.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Regime base risk percentages (of bucket capital per trade)
# ---------------------------------------------------------------------------
REGIME_BASE_RISK: dict[str, float] = {
    "trending_up":   0.020,   # 2.0%
    "trending_down": 0.020,   # 2.0%
    "ranging":       0.012,   # 1.2%
    "volatile":      0.007,   # 0.7%
}

# Default daily loss budget per bucket (fraction of bucket capital)
DEFAULT_DAILY_LOSS_BUDGET = 0.0025  # 0.25%


def compute_position_size(
    bucket_capital: float,
    entry_price: float,
    stop_loss: float,
    confidence: float = 0.60,
    intel_score: float = 50.0,
    regime: str = "ranging",
    daily_loss_used: float = 0.0,
    daily_loss_budget: float = DEFAULT_DAILY_LOSS_BUDGET,
    size_multiplier: float = 1.0,
) -> int:
    """
    Kelly-inspired position sizing.

    Args:
        bucket_capital:   capital allocated to this strategy bucket
        entry_price:      intended entry price
        stop_loss:        stop-loss price (must differ from entry_price)
        confidence:       signal confidence 0.0–1.0
        intel_score:      intelligence score 0–100
        regime:           market regime (trending_up/down, ranging, volatile)
        daily_loss_used:  fraction of bucket capital already lost today (0.0–1.0)
        daily_loss_budget: max daily loss as fraction of bucket capital
        size_multiplier:  from circuit breaker (1.0 normal, 0.5 defensive)

    Returns:
        Quantity (shares). 0 if cannot size.
    """
    if bucket_capital <= 0 or entry_price <= 0 or stop_loss <= 0:
        return 0

    sl_distance = abs(entry_price - stop_loss)
    if sl_distance == 0:
        return 0

    # Base risk % from regime
    base = REGIME_BASE_RISK.get(regime, 0.012)

    # Confidence factor: direct scaling (0.55–1.0 → same multiplier)
    conf_factor = max(0.0, min(1.0, confidence))

    # Intelligence factor: intel 60–100 → 0.75–1.0 multiplier
    intel_clamped = max(0.0, min(100.0, intel_score))
    intel_factor = 0.75 + (max(0.0, intel_clamped - 60.0) / 40.0 * 0.25)

    risk_pct = base * conf_factor * intel_factor

    # Budget constraint: never risk more than half of remaining daily budget
    remaining = max(0.0, daily_loss_budget - daily_loss_used)
    max_from_budget = (remaining / 2.0) * bucket_capital

    risk_amount = min(bucket_capital * risk_pct, max_from_budget)

    # Apply circuit breaker size multiplier
    risk_amount *= size_multiplier

    if risk_amount <= 0:
        return 0

    quantity = int(risk_amount / sl_distance)
    return max(1, quantity) if quantity > 0 else 0


def compute_max_quantity(
    capital: float,
    entry_price: float,
    max_capital_pct: float = 0.20,
) -> int:
    """
    Simple max quantity from capital allocation limit.

    Args:
        capital:         available capital
        entry_price:     price per share
        max_capital_pct: max fraction of capital for one trade

    Returns:
        Maximum quantity.
    """
    if capital <= 0 or entry_price <= 0:
        return 0
    max_value = capital * max_capital_pct
    return int(max_value / entry_price)
