"""
Walk-Forward Validation — rolling train/test window management.

Splits historical data into overlapping windows:
  - Train (in-sample): optimise strategy parameters
  - Test (out-of-sample): validate on unseen data

Walk-Forward Efficiency = mean(OOS Sharpe) / mean(IS Sharpe)
  > 0.5 = robust;  < 0.3 = likely overfitted.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from backend.backtest.models import WalkForwardWindow

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Default settings
# ---------------------------------------------------------------------------
WF_DEFAULTS: dict[str, int] = {
    "train_months": 36,       # 36 months in-sample
    "test_months": 3,         # 3 months out-of-sample
    "step_months": 3,         # roll forward 3 months each window
}


def generate_windows(
    data_start: date,
    data_end: date,
    train_months: int | None = None,
    test_months: int | None = None,
    step_months: int | None = None,
) -> list[WalkForwardWindow]:
    """
    Generate walk-forward windows from a date range.

    Args:
        data_start:    first date in dataset
        data_end:      last date in dataset
        train_months:  months of in-sample data per window
        test_months:   months of out-of-sample data per window
        step_months:   months to step forward between windows

    Returns:
        List of WalkForwardWindow objects.
    """
    t_months = train_months or WF_DEFAULTS["train_months"]
    s_months = test_months or WF_DEFAULTS["test_months"]
    step = step_months or WF_DEFAULTS["step_months"]

    windows: list[WalkForwardWindow] = []
    window_id = 1
    train_start = data_start

    while True:
        train_end = _add_months(train_start, t_months) - timedelta(days=1)
        test_start = train_end + timedelta(days=1)
        test_end = _add_months(test_start, s_months) - timedelta(days=1)

        if test_end > data_end:
            # Last window: extend test to data_end if there's enough data
            test_end = data_end
            if test_start > data_end:
                break

        windows.append(WalkForwardWindow(
            window_id=window_id,
            train_start=train_start,
            train_end=train_end,
            test_start=test_start,
            test_end=test_end,
        ))

        window_id += 1
        train_start = _add_months(train_start, step)

        # Stop if we can't form a new complete window
        next_test_end = _add_months(_add_months(train_start, t_months), s_months)
        if next_test_end > data_end + timedelta(days=90):
            break

    return windows


def compute_walk_forward_efficiency(
    windows: list[WalkForwardWindow],
) -> float:
    """
    Walk-Forward Efficiency = mean(test Sharpe) / mean(train Sharpe).

    > 0.5 = robust strategy
    0.3–0.5 = acceptable, reduce allocation
    < 0.3 = likely overfitted, reject

    Returns:
        WFE ratio (0.0 if no valid windows).
    """
    valid = [w for w in windows if w.train_sharpe > 0]
    if not valid:
        return 0.0

    avg_train = sum(w.train_sharpe for w in valid) / len(valid)
    avg_test = sum(w.test_sharpe for w in valid) / len(valid)

    if avg_train <= 0:
        return 0.0

    return round(avg_test / avg_train, 4)


def classify_wfe(wfe: float) -> str:
    """Classify Walk-Forward Efficiency into risk category."""
    if wfe >= 0.5:
        return "robust"
    elif wfe >= 0.3:
        return "acceptable"
    else:
        return "overfitted"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _add_months(d: date, months: int) -> date:
    """Add months to a date, handling year rollover."""
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    # Clamp day to max days in target month
    import calendar
    max_day = calendar.monthrange(year, month)[1]
    day = min(d.day, max_day)
    return date(year, month, day)
