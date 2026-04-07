"""
Futures Manager — futures-specific sizing, rules, and rollover awareness.

Futures are used for:
- Directional bets with leverage
- Hedging equity portfolio (short futures)
- Spot-futures arbitrage when premium > 0.5%
"""
from __future__ import annotations

import logging
from datetime import date

from backend.fo.models import LOT_SIZES

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Futures rules
# ---------------------------------------------------------------------------
FUTURES_RULES: dict = {
    "max_lots_per_position": 2,
    "margin_pct_per_position": 0.15,   # 15% of F&O bucket per position
    "use_stop_loss": True,             # hard SL always — unlimited loss otherwise
    "trailing_sl_method": "atr",       # 1.5× ATR trailing SL
    "max_overnight_positions": 3,
    "rollover_dte": 3,                 # rollover at 3 DTE
}

# Symbols eligible for futures trading (liquid only)
ELIGIBLE_FUTURES: set[str] = {
    "NIFTY", "BANKNIFTY", "FINNIFTY",
    "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
    "SBIN", "AXISBANK", "KOTAKBANK", "TATAMOTORS",
    "BAJFINANCE", "LT", "ITC", "HINDUNILVR",
    "BHARTIARTL", "MARUTI", "SUNPHARMA", "TATASTEEL",
    "WIPRO", "HCLTECH", "ADANIENT",
}


def is_eligible(symbol: str) -> bool:
    """Check if a symbol is eligible for futures trading."""
    return symbol.upper() in ELIGIBLE_FUTURES


def compute_futures_size(
    fo_capital: float,
    spot_price: float,
    symbol: str,
    max_lots: int | None = None,
) -> dict:
    """
    Compute futures position size.

    Args:
        fo_capital:  F&O bucket capital
        spot_price:  current spot price
        symbol:      underlying symbol
        max_lots:    override max lots (default from FUTURES_RULES)

    Returns:
        dict with lots, margin_required, contract_value
    """
    lot_size = LOT_SIZES.get(symbol.upper(), 1)
    contract_value = spot_price * lot_size
    margin_per_lot = contract_value * 0.12  # ~12% SPAN margin estimate

    max_margin = fo_capital * FUTURES_RULES["margin_pct_per_position"]
    max_lots_by_margin = int(max_margin / margin_per_lot) if margin_per_lot > 0 else 0
    lot_limit = max_lots or FUTURES_RULES["max_lots_per_position"]

    lots = min(max_lots_by_margin, lot_limit)
    lots = max(0, lots)

    return {
        "lots": lots,
        "lot_size": lot_size,
        "quantity": lots * lot_size,
        "margin_required": round(margin_per_lot * lots, 2),
        "contract_value": round(contract_value * lots, 2),
    }


def should_rollover(expiry_date: date, as_of: date | None = None) -> bool:
    """
    Check if futures position should be rolled over (DTE <= rollover_dte).

    Args:
        expiry_date: current contract expiry
        as_of:       reference date

    Returns:
        True if position should be rolled to next month.
    """
    ref = as_of or date.today()
    dte = max(0, (expiry_date - ref).days)
    return dte <= FUTURES_RULES["rollover_dte"]


def compute_basis(spot: float, futures: float) -> dict:
    """
    Compute futures basis (premium/discount over spot).

    Basis > 0: futures at premium (contango — normal)
    Basis < 0: futures at discount (backwardation — bearish signal)

    Returns:
        dict with basis_absolute, basis_pct, is_contango
    """
    if spot <= 0:
        return {"basis_absolute": 0, "basis_pct": 0, "is_contango": True}

    basis = futures - spot
    basis_pct = (basis / spot) * 100

    return {
        "basis_absolute": round(basis, 2),
        "basis_pct": round(basis_pct, 4),
        "is_contango": basis >= 0,
    }
