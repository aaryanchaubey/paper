"""
Overfitting Detector — WFE + parameter sensitivity + degrees of freedom.

Detects overfitting through:
1. Walk-Forward Efficiency (OOS vs IS performance)
2. Parameter-to-trade ratio (too many params → overfit)
3. Parameter sensitivity (Sharpe CV across parameter grid)
"""
from __future__ import annotations

import logging
from typing import Optional

from backend.backtest.models import WalkForwardWindow

logger = logging.getLogger(__name__)


def detect_overfitting(
    is_sharpe: float,
    oos_sharpe: float,
    num_params: int = 3,
    num_trades: int = 100,
) -> str:
    """
    Detect overfitting risk from Walk-Forward Efficiency + degrees of freedom.

    Args:
        is_sharpe:   in-sample Sharpe ratio
        oos_sharpe:  out-of-sample Sharpe ratio
        num_params:  number of optimizable parameters in the strategy
        num_trades:  total number of trades in sample

    Returns:
        "low", "medium", or "high" overfitting risk.
    """
    # Walk-Forward Efficiency
    wfe = oos_sharpe / is_sharpe if is_sharpe > 0 else 0.0

    # Params-per-trade ratio (too many params relative to trades → overfit)
    params_per_trade = num_params / num_trades if num_trades > 0 else 1.0

    if wfe < 0.3 or params_per_trade > 0.05:
        return "high"
    elif wfe < 0.5 or params_per_trade > 0.02:
        return "medium"
    else:
        return "low"


def compute_parameter_sensitivity(
    sharpe_values: list[float],
) -> tuple[str, float]:
    """
    Measure parameter sensitivity from a grid of Sharpe ratios.

    A robust strategy should have stable Sharpe across parameter variations.
    High coefficient of variation (CV) → high sensitivity → overfitting.

    Args:
        sharpe_values: list of Sharpe ratios from parameter grid search
                       (e.g., [1.2, 1.1, 1.3, 0.9, 1.15, ...])

    Returns:
        (sensitivity_label, cv_value)
        sensitivity_label: "low", "medium", or "high"
    """
    if not sharpe_values or len(sharpe_values) < 2:
        return "unknown", 0.0

    mean_sharpe = sum(sharpe_values) / len(sharpe_values)
    if mean_sharpe == 0:
        return "high", float("inf")

    variance = sum((s - mean_sharpe) ** 2 for s in sharpe_values) / len(sharpe_values)
    std = variance ** 0.5
    cv = abs(std / mean_sharpe)

    if cv < 0.15:
        return "low", round(cv, 4)
    elif cv < 0.30:
        return "medium", round(cv, 4)
    else:
        return "high", round(cv, 4)


def compute_degrees_of_freedom_ratio(
    num_params: int,
    num_trades: int,
) -> tuple[str, float]:
    """
    Check degrees of freedom: too many params per trade → overfit.

    Rule of thumb:
      < 0.01 (1 param per 100 trades) → low risk
      0.01-0.03 → medium risk
      > 0.03 → high risk

    Returns:
        (risk_label, ratio)
    """
    if num_trades <= 0:
        return "high", 1.0

    ratio = num_params / num_trades

    if ratio < 0.01:
        return "low", round(ratio, 4)
    elif ratio < 0.03:
        return "medium", round(ratio, 4)
    else:
        return "high", round(ratio, 4)


def combined_overfitting_score(
    wfe: float,
    param_sensitivity: str,
    dof_risk: str,
) -> str:
    """
    Combine multiple overfitting signals into a single verdict.

    Args:
        wfe:               Walk-Forward Efficiency ratio
        param_sensitivity:  "low", "medium", or "high"
        dof_risk:          "low", "medium", or "high"

    Returns:
        Overall overfitting risk: "low", "medium", or "high"
    """
    scores = {"low": 0, "medium": 1, "high": 2, "unknown": 1}

    # WFE score
    if wfe >= 0.5:
        wfe_score = 0
    elif wfe >= 0.3:
        wfe_score = 1
    else:
        wfe_score = 2

    total = wfe_score + scores.get(param_sensitivity, 1) + scores.get(dof_risk, 1)

    if total <= 1:
        return "low"
    elif total <= 3:
        return "medium"
    else:
        return "high"
