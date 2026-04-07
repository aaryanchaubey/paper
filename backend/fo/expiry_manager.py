"""
Expiry Manager — DTE-based position management rules.

Handles expiry calendar, DTE computation, and escalating position
management rules as expiry approaches.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Expiry rules by DTE bracket
# ---------------------------------------------------------------------------
EXPIRY_RULES: dict[str, dict] = {
    "dte_gt_7": {
        "label": "Normal management",
        "trailing_sl_pct": 0.50,       # 50% of premium paid
        "target_exit_pct": 0.75,       # 75% of max profit
        "add_positions": True,
        "close_short_gamma": False,
    },
    "dte_3_to_7": {
        "label": "Heightened caution",
        "no_new_short_gamma": True,
        "tighten_sl_pct": 0.30,        # 30% of remaining premium
        "close_far_otm": True,         # close if < 5% of max value
        "far_otm_threshold": 0.05,
        "add_positions": False,
    },
    "dte_1_to_2": {
        "label": "Aggressive management",
        "close_all_short_options": True,
        "hold_long_only_if_itm": True,
        "add_positions": False,
    },
    "dte_0": {
        "label": "Expiry day",
        "close_all_by_hour": 14,       # 14:00 IST
        "add_positions": False,
    },
}


def compute_dte(expiry_date: date, as_of: date | None = None) -> int:
    """
    Compute days to expiry.

    Args:
        expiry_date: option expiry date
        as_of:       reference date (defaults to today)

    Returns:
        DTE (0 or positive integer)
    """
    ref = as_of or date.today()
    return max(0, (expiry_date - ref).days)


def get_dte_bracket(dte: int) -> str:
    """
    Get the DTE bracket key for applying rules.

    Returns one of: "dte_gt_7", "dte_3_to_7", "dte_1_to_2", "dte_0"
    """
    if dte == 0:
        return "dte_0"
    elif dte <= 2:
        return "dte_1_to_2"
    elif dte <= 7:
        return "dte_3_to_7"
    else:
        return "dte_gt_7"


def get_expiry_rules(dte: int) -> dict:
    """Get the applicable rules for a given DTE."""
    bracket = get_dte_bracket(dte)
    return EXPIRY_RULES[bracket]


def can_add_position(dte: int) -> bool:
    """Check if new positions are allowed at this DTE."""
    rules = get_expiry_rules(dte)
    return rules.get("add_positions", False)


def should_close_short_options(dte: int) -> bool:
    """Check if short options should be closed at this DTE."""
    rules = get_expiry_rules(dte)
    return rules.get("close_all_short_options", False)


def get_next_weekly_expiry(
    symbol: str = "NIFTY",
    as_of: date | None = None,
) -> date:
    """
    Get the next weekly expiry date.

    Nifty: Thursday
    BankNifty: Wednesday
    FinNifty: Tuesday
    Monthly: Last Thursday

    Args:
        symbol: "NIFTY", "BANKNIFTY", or "FINNIFTY"
        as_of:  reference date (defaults to today)

    Returns:
        Next expiry date.
    """
    ref = as_of or date.today()
    sym = symbol.upper()

    # Weekday targets: Mon=0, Tue=1, Wed=2, Thu=3, Fri=4
    if sym == "BANKNIFTY":
        target_weekday = 2  # Wednesday
    elif sym == "FINNIFTY":
        target_weekday = 1  # Tuesday
    else:
        target_weekday = 3  # Thursday (Nifty + stocks)

    current_weekday = ref.weekday()
    days_ahead = target_weekday - current_weekday
    if days_ahead <= 0:
        days_ahead += 7

    return ref + timedelta(days=days_ahead)


def get_next_monthly_expiry(as_of: date | None = None) -> date:
    """
    Get the next monthly expiry (last Thursday of the month).

    Args:
        as_of: reference date (defaults to today)

    Returns:
        Next monthly expiry date.
    """
    ref = as_of or date.today()

    # Start from the end of the current month
    if ref.month == 12:
        next_month_start = date(ref.year + 1, 1, 1)
    else:
        next_month_start = date(ref.year, ref.month + 1, 1)

    last_day = next_month_start - timedelta(days=1)

    # Walk backward to find last Thursday
    while last_day.weekday() != 3:  # Thursday
        last_day -= timedelta(days=1)

    # If this month's expiry is already past, go to next month
    if last_day <= ref:
        if last_day.month == 12:
            next_next = date(last_day.year + 1, 2, 1)
        else:
            next_next = date(last_day.year, last_day.month + 2, 1)
        last_day = next_next - timedelta(days=1)
        while last_day.weekday() != 3:
            last_day -= timedelta(days=1)

    return last_day
