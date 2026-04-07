"""
Approval Gate — threshold checks that determine if a strategy is fit for live.

No strategy goes live without passing these minimum thresholds.
Auto-fail rules immediately disqualify dangerous strategies.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Approval thresholds
# ---------------------------------------------------------------------------
APPROVAL_THRESHOLDS: dict[str, object] = {
    "min_total_trades": 100,
    "min_sharpe_ratio": 1.0,
    "min_sortino_ratio": 1.5,
    "max_max_drawdown_pct": 0.20,        # 20%
    "min_profit_factor": 1.5,
    "min_calmar_ratio": 0.5,
    "min_walk_forward_efficiency": 0.5,
    "min_alpha": 0.02,                    # 2% alpha vs benchmark
    "max_consecutive_losses": 8,
    "max_parameter_sensitivity": "low",   # "low" only
}

# Auto-fail: any of these → immediate rejection regardless of other metrics
AUTO_FAIL_RULES: list[dict] = [
    {"metric": "sharpe_ratio", "op": "<", "value": 0.5, "reason": "Sharpe < 0.5 — unacceptable risk-adjusted return"},
    {"metric": "max_drawdown_pct", "op": ">", "value": 0.35, "reason": "Max drawdown > 35% — catastrophic risk"},
    {"metric": "walk_forward_efficiency", "op": "<", "value": 0.3, "reason": "WFE < 0.3 — severely overfitted"},
    {"metric": "total_trades", "op": "<", "value": 50, "reason": "< 50 trades — statistically unreliable"},
    {"metric": "profit_factor", "op": "<", "value": 1.0, "reason": "Profit factor < 1.0 — net losing strategy"},
]


def check_approval(metrics: dict) -> tuple[bool, list[str]]:
    """
    Check metrics against approval thresholds.

    Args:
        metrics: dict with keys matching APPROVAL_THRESHOLDS
                 (from metrics.compute_metrics or BacktestReport fields)

    Returns:
        (approved, rejection_reasons)
    """
    reasons: list[str] = []

    # Step 1: Auto-fail rules (immediate disqualification)
    for rule in AUTO_FAIL_RULES:
        value = metrics.get(rule["metric"], 0)
        threshold = rule["value"]
        op = rule["op"]

        if op == "<" and value < threshold:
            reasons.append(f"AUTO-FAIL: {rule['reason']} (got {value:.4f})")
        elif op == ">" and value > threshold:
            reasons.append(f"AUTO-FAIL: {rule['reason']} (got {value:.4f})")

    # If any auto-fail triggered, return immediately
    if reasons:
        return False, reasons

    # Step 2: Standard threshold checks
    _check_min(metrics, "total_trades", APPROVAL_THRESHOLDS["min_total_trades"], reasons)
    _check_min(metrics, "sharpe_ratio", APPROVAL_THRESHOLDS["min_sharpe_ratio"], reasons)
    _check_min(metrics, "sortino_ratio", APPROVAL_THRESHOLDS["min_sortino_ratio"], reasons)
    _check_max(metrics, "max_drawdown_pct", APPROVAL_THRESHOLDS["max_max_drawdown_pct"], reasons)
    _check_min(metrics, "profit_factor", APPROVAL_THRESHOLDS["min_profit_factor"], reasons)
    _check_min(metrics, "calmar_ratio", APPROVAL_THRESHOLDS["min_calmar_ratio"], reasons)
    _check_min(metrics, "walk_forward_efficiency", APPROVAL_THRESHOLDS["min_walk_forward_efficiency"], reasons)
    _check_max(metrics, "max_consecutive_losses", APPROVAL_THRESHOLDS["max_consecutive_losses"], reasons)

    # Alpha check (optional — skipped if no benchmark data)
    if "alpha" in metrics:
        _check_min(metrics, "alpha", APPROVAL_THRESHOLDS["min_alpha"], reasons)

    # Parameter sensitivity check
    sensitivity = metrics.get("parameter_sensitivity", "unknown")
    max_sens = APPROVAL_THRESHOLDS["max_parameter_sensitivity"]
    sens_order = {"low": 0, "medium": 1, "high": 2, "unknown": 1}
    if sens_order.get(sensitivity, 1) > sens_order.get(max_sens, 0):
        reasons.append(
            f"Parameter sensitivity too high: '{sensitivity}' (max '{max_sens}')"
        )

    approved = len(reasons) == 0
    return approved, reasons


def get_approval_summary(metrics: dict) -> dict:
    """
    Generate a structured approval summary.

    Returns:
        dict with approved flag, reasons, and per-metric status.
    """
    approved, reasons = check_approval(metrics)

    per_metric: list[dict] = []
    checks = [
        ("total_trades", ">=", APPROVAL_THRESHOLDS["min_total_trades"]),
        ("sharpe_ratio", ">=", APPROVAL_THRESHOLDS["min_sharpe_ratio"]),
        ("sortino_ratio", ">=", APPROVAL_THRESHOLDS["min_sortino_ratio"]),
        ("max_drawdown_pct", "<=", APPROVAL_THRESHOLDS["max_max_drawdown_pct"]),
        ("profit_factor", ">=", APPROVAL_THRESHOLDS["min_profit_factor"]),
        ("calmar_ratio", ">=", APPROVAL_THRESHOLDS["min_calmar_ratio"]),
        ("walk_forward_efficiency", ">=", APPROVAL_THRESHOLDS["min_walk_forward_efficiency"]),
        ("max_consecutive_losses", "<=", APPROVAL_THRESHOLDS["max_consecutive_losses"]),
    ]

    for metric_name, op, threshold in checks:
        value = metrics.get(metric_name, 0)
        if op == ">=":
            passed = value >= threshold
        else:
            passed = value <= threshold

        per_metric.append({
            "metric": metric_name,
            "value": value,
            "threshold": threshold,
            "op": op,
            "passed": passed,
        })

    return {
        "approved": approved,
        "rejection_reasons": reasons,
        "checks": per_metric,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _check_min(metrics: dict, key: str, threshold: object, reasons: list[str]) -> None:
    value = metrics.get(key, 0)
    if value < threshold:
        reasons.append(f"{key}: {value} < {threshold} (minimum required)")


def _check_max(metrics: dict, key: str, threshold: object, reasons: list[str]) -> None:
    value = metrics.get(key, 0)
    if value > threshold:
        reasons.append(f"{key}: {value} > {threshold} (maximum allowed)")
