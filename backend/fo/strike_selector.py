"""
Strike Selector — ATM/OTM/ITM strike computation for options.

Handles Nifty (50-pt gap), BankNifty (100-pt gap), and stock options.
Adjusts OTM offset for DTE: wider strikes when DTE > 7.
"""
from __future__ import annotations

import math
from datetime import date

from backend.fo.models import STRIKE_GAPS, DEFAULT_STRIKE_GAP


def get_strike_gap(symbol: str) -> float:
    """Get strike price gap for a symbol."""
    return STRIKE_GAPS.get(symbol.upper(), DEFAULT_STRIKE_GAP)


def round_to_strike(price: float, strike_gap: float) -> float:
    """Round price to the nearest valid strike."""
    if strike_gap <= 0:
        return round(price, 2)
    return round(round(price / strike_gap) * strike_gap, 2)


def select_strike(
    spot_price: float,
    expiry_date: date,
    option_type: str = "CE",
    position: str = "ATM",
    symbol: str = "NIFTY",
) -> float:
    """
    Select an option strike based on spot, expiry, type, and position descriptor.

    Position descriptors:
        "ATM"    — nearest strike to spot
        "ATM+1"  — 1 strike OTM (CE: above spot; PE: below spot)
        "ATM-1"  — 1 strike ITM (CE: below spot; PE: above spot)
        "OTM+1"  — same as ATM+1
        "OTM+2"  — 2 strikes OTM
        "OTM-2"  — 2 strikes OTM on the put side (for Iron Condor notation)
        "ITM-1"  — 1 strike ITM

    For DTE > 7, step multiplier doubles (wider strikes expected).

    Args:
        spot_price:   current underlying price
        expiry_date:  option expiry date
        option_type:  "CE" or "PE"
        position:     strike position descriptor
        symbol:       underlying symbol (for strike gap)

    Returns:
        Selected strike price.
    """
    gap = get_strike_gap(symbol)
    atm = round_to_strike(spot_price, gap)

    dte = max(0, (expiry_date - date.today()).days)
    step_mult = 1 if dte <= 7 else 2

    # Parse offset from position descriptor
    offset = _parse_offset(position)

    # Apply offset direction based on option type
    if option_type.upper() == "CE":
        # OTM for calls = above spot
        strike = atm + (offset * gap * step_mult)
    else:
        # OTM for puts = below spot
        strike = atm - (offset * gap * step_mult)

    return round(strike, 2)


def _parse_offset(position: str) -> int:
    """
    Parse position descriptor to numeric offset.

    "ATM" → 0, "ATM+1" → 1, "ATM-1" → -1,
    "OTM+1" → 1, "OTM+2" → 2, "OTM-2" → 2 (OTM always positive offset),
    "ITM-1" → -1
    """
    pos = position.upper().strip()

    if pos == "ATM":
        return 0

    # OTM+N
    if pos.startswith("OTM+"):
        try:
            return int(pos.replace("OTM+", ""))
        except ValueError:
            return 1

    # OTM-N (used for put side of iron condor — still OTM)
    if pos.startswith("OTM-"):
        try:
            return int(pos.replace("OTM-", ""))
        except ValueError:
            return 1

    # ATM+N
    if pos.startswith("ATM+"):
        try:
            return int(pos.replace("ATM+", ""))
        except ValueError:
            return 1

    # ATM-N / ITM-N
    if pos.startswith("ATM-") or pos.startswith("ITM-"):
        try:
            val = int(pos.split("-")[-1])
            return -val
        except ValueError:
            return -1

    return 0


def get_atm_strike(spot_price: float, symbol: str = "NIFTY") -> float:
    """Get the ATM strike for a given spot price."""
    gap = get_strike_gap(symbol)
    return round_to_strike(spot_price, gap)


def get_strike_range(
    spot_price: float,
    symbol: str = "NIFTY",
    num_strikes: int = 5,
) -> list[float]:
    """
    Get a range of strikes centered on ATM.

    Returns 2*num_strikes + 1 strikes (num_strikes above + ATM + num_strikes below).
    """
    gap = get_strike_gap(symbol)
    atm = round_to_strike(spot_price, gap)
    return [round(atm + i * gap, 2) for i in range(-num_strikes, num_strikes + 1)]
