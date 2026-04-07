"""
Regime-Based Factor Rotation — select factors based on market regime.

Uses regime detector (from core) + VIX level to pick the optimal
factor combination. Rebalances monthly.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Factor rotation by regime + VIX
# ---------------------------------------------------------------------------
REGIME_FACTOR_ROTATION: dict[str, list[str]] = {
    "trending_up_low_vix":  ["momentum", "quality"],
    "trending_up_high_vix": ["quality", "low_volatility"],
    "ranging":              ["value", "low_volatility"],
    "trending_down":        ["quality", "low_volatility"],
    "volatile":             ["low_volatility", "quality"],
}

# Default factor weights when two factors are active
DEFAULT_WEIGHTS: dict[int, list[float]] = {
    1: [1.0],
    2: [0.6, 0.4],
    3: [0.5, 0.3, 0.2],
}

# VIX threshold for "high VIX" classification
VIX_HIGH_THRESHOLD = 20.0


def get_regime_key(regime: str, vix: float = 15.0) -> str:
    """
    Map (regime, VIX) to a rotation key.

    Args:
        regime: "trending_up", "trending_down", "ranging", "volatile"
        vix:    current India VIX value

    Returns:
        Key into REGIME_FACTOR_ROTATION.
    """
    if regime == "trending_up":
        if vix >= VIX_HIGH_THRESHOLD:
            return "trending_up_high_vix"
        return "trending_up_low_vix"
    elif regime == "trending_down":
        return "trending_down"
    elif regime == "volatile":
        return "volatile"
    else:
        return "ranging"


def get_active_factors(
    regime: str,
    vix: float = 15.0,
) -> list[str]:
    """
    Get active factors for the current regime.

    Args:
        regime: market regime
        vix:    India VIX

    Returns:
        List of factor names (e.g., ["momentum", "quality"]).
    """
    key = get_regime_key(regime, vix)
    return REGIME_FACTOR_ROTATION.get(key, ["quality", "low_volatility"])


def get_factor_weights(
    regime: str,
    vix: float = 15.0,
) -> dict[str, float]:
    """
    Get factor weights for the current regime.

    Returns:
        {factor_name: weight} dict summing to 1.0.
    """
    factors = get_active_factors(regime, vix)
    n = len(factors)
    weights = DEFAULT_WEIGHTS.get(n, [1.0 / n] * n)

    return dict(zip(factors, weights[:n]))


def should_rebalance(
    current_regime: str,
    previous_regime: str,
    current_vix: float,
    previous_vix: float,
) -> bool:
    """
    Check if factor rotation warrants a rebalance.

    Rebalance when:
    - Regime changed
    - VIX crossed the high/low threshold

    Returns:
        True if rebalance is needed.
    """
    if current_regime != previous_regime:
        return True

    current_high = current_vix >= VIX_HIGH_THRESHOLD
    previous_high = previous_vix >= VIX_HIGH_THRESHOLD
    if current_high != previous_high:
        return True

    return False
