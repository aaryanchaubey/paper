"""
Signal Scorer — threshold-based classifier for ML features.

Lightweight scoring that can run in production without ML model dependency.
Converts feature values into a composite signal confidence (0–1).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Feature scoring rules
# ---------------------------------------------------------------------------
SCORING_RULES: dict[str, dict] = {
    "rsi_14": {
        "bullish": {"min": 30, "max": 55, "weight": 0.15},
        "bearish": {"min": 65, "max": 85, "weight": 0.15},
    },
    "return_5d": {
        "bullish": {"min": -0.02, "max": 0.03, "weight": 0.10},
        "bearish": {"min": -0.05, "max": -0.01, "weight": 0.10},
    },
    "return_20d": {
        "bullish": {"min": 0.02, "max": 0.15, "weight": 0.10},
        "bearish": {"min": -0.15, "max": -0.02, "weight": 0.10},
    },
    "vol_ratio": {
        "bullish": {"min": 1.2, "max": 5.0, "weight": 0.10},
        "bearish": {"min": 1.2, "max": 5.0, "weight": 0.10},
    },
    "bb_position": {
        "bullish": {"min": 0.0, "max": 0.3, "weight": 0.10},  # near lower band
        "bearish": {"min": 0.7, "max": 1.0, "weight": 0.10},  # near upper band
    },
    "rs_rank": {
        "bullish": {"min": 1.02, "max": 2.0, "weight": 0.15},
        "bearish": {"min": 0.0, "max": 0.98, "weight": 0.15},
    },
    "atr_14": {
        "bullish": {"min": 0.01, "max": 0.04, "weight": 0.05},
        "bearish": {"min": 0.01, "max": 0.04, "weight": 0.05},
    },
}


def score_features(
    features: dict[str, float],
    bias: str = "bullish",
    rules: dict | None = None,
) -> dict:
    """
    Score features against threshold rules.

    Args:
        features: dict of feature_name → value
        bias:     "bullish" or "bearish"
        rules:    override SCORING_RULES

    Returns:
        dict with:
            score:       composite confidence (0.0–1.0)
            signals:     list of contributing signals
            total_weight: sum of triggered weights
    """
    r = rules or SCORING_RULES
    signals: list[dict] = []
    total_weight = 0.0
    triggered_weight = 0.0

    for feature_name, conditions in r.items():
        cond = conditions.get(bias)
        if not cond:
            continue

        weight = cond["weight"]
        total_weight += weight

        value = features.get(feature_name, 0.0)
        if cond["min"] <= value <= cond["max"]:
            triggered_weight += weight
            signals.append({
                "feature": feature_name,
                "value": value,
                "weight": weight,
                "triggered": True,
            })
        else:
            signals.append({
                "feature": feature_name,
                "value": value,
                "weight": weight,
                "triggered": False,
            })

    score = triggered_weight / total_weight if total_weight > 0 else 0.0

    return {
        "score": round(score, 4),
        "bias": bias,
        "signals": signals,
        "total_weight": round(total_weight, 4),
        "triggered_weight": round(triggered_weight, 4),
    }


def is_actionable(
    features: dict[str, float],
    bias: str = "bullish",
    threshold: float = 0.60,
) -> tuple[bool, float]:
    """
    Quick check: is the signal actionable (above threshold)?

    Returns:
        (is_actionable, score)
    """
    result = score_features(features, bias)
    return result["score"] >= threshold, result["score"]
