"""
Cost Model — realistic transaction cost calculator for Indian markets.

Computes: brokerage, STT, exchange charges, SEBI fees, GST, stamp duty,
and slippage. Used by the backtest engine to adjust every fill.
"""
from __future__ import annotations

import logging

from backend.backtest.models import COST_MODEL

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Trade type enum (determines STT rates)
# ---------------------------------------------------------------------------
TRADE_TYPES = {"intraday", "delivery", "fo"}


def compute_trade_costs(
    entry_price: float,
    exit_price: float,
    quantity: int,
    trade_type: str = "intraday",
    cost_params: dict | None = None,
) -> dict:
    """
    Compute total transaction costs for a round-trip trade.

    Args:
        entry_price:  fill price at entry
        exit_price:   fill price at exit
        quantity:     number of shares/lots
        trade_type:   "intraday", "delivery", or "fo"
        cost_params:  override cost model parameters

    Returns:
        dict with itemized costs and total
    """
    cm = {**COST_MODEL, **(cost_params or {})}

    buy_value = entry_price * quantity
    sell_value = exit_price * quantity
    turnover = buy_value + sell_value

    # Brokerage: ₹20 per order (entry + exit), capped at 0.03% of turnover
    brokerage_per_side = min(cm["brokerage_per_order"], buy_value * 0.0003)
    brokerage = brokerage_per_side * 2  # entry + exit

    # STT (Securities Transaction Tax) — only on sell side for intraday/F&O
    if trade_type == "delivery":
        stt = (buy_value * cm["stt_delivery_buy"]
               + sell_value * cm["stt_delivery_sell"])
    elif trade_type == "fo":
        stt = sell_value * cm["stt_fo_sell"]
    else:  # intraday
        stt = sell_value * cm["stt_intraday_sell"]

    # Exchange transaction charges (both sides)
    exchange_charges = turnover * cm["exchange_txn_charge"]

    # SEBI fees (both sides)
    sebi_fees = turnover * cm["sebi_fee"]

    # GST: 18% on (brokerage + exchange charges)
    gst = (brokerage + exchange_charges) * cm["gst_rate"]

    # Stamp duty (buy side only)
    if trade_type == "delivery":
        stamp_duty = buy_value * cm["stamp_duty_buy"]
    else:
        stamp_duty = buy_value * cm["stamp_duty_intraday"]

    total = brokerage + stt + exchange_charges + sebi_fees + gst + stamp_duty

    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_charges": round(exchange_charges, 2),
        "sebi_fees": round(sebi_fees, 4),
        "gst": round(gst, 2),
        "stamp_duty": round(stamp_duty, 2),
        "total": round(total, 2),
        "cost_pct_of_turnover": round(total / turnover * 100, 4) if turnover > 0 else 0,
    }


def apply_slippage(
    price: float,
    side: str = "BUY",
    slippage_pct: float | None = None,
    bar_high: float | None = None,
    bar_low: float | None = None,
) -> float:
    """
    Apply slippage to an order price.

    - BUY: fill higher than signal price (adverse for buyer)
    - SELL: fill lower than signal price (adverse for seller)
    - Never fill outside the bar's high-low range

    Args:
        price:        signal price
        side:         "BUY" or "SELL"
        slippage_pct: override slippage % (default from COST_MODEL)
        bar_high:     bar high price (optional clamp)
        bar_low:      bar low price (optional clamp)

    Returns:
        Adjusted fill price.
    """
    slip = slippage_pct if slippage_pct is not None else COST_MODEL["slippage_pct"]

    if side.upper() == "BUY":
        fill = price * (1 + slip)
    else:
        fill = price * (1 - slip)

    # Clamp to bar range if provided
    if bar_high is not None:
        fill = min(fill, bar_high)
    if bar_low is not None:
        fill = max(fill, bar_low)

    return round(fill, 2)


def estimate_round_trip_cost_pct(
    price: float,
    trade_type: str = "intraday",
) -> float:
    """
    Quick estimate of round-trip cost as % of trade value.
    Useful for setting minimum profit targets.

    Returns:
        Estimated cost as fraction (e.g., 0.0012 = 0.12%).
    """
    # Simulate a 100-share round trip at the given price
    costs = compute_trade_costs(price, price, 100, trade_type)
    turnover = price * 100 * 2
    return costs["total"] / turnover if turnover > 0 else 0
