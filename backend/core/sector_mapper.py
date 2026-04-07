"""
Sector Mapper — symbol-to-sector mapping + concentration check.

Prevents betting the portfolio on one sector.
Max 40% of deployed capital in any single sector (configurable).
"""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# NSE symbol → sector mapping
# Covers Nifty 50 + major F&O stocks.  "Other" for unmapped.
# ---------------------------------------------------------------------------
SECTOR_MAP: dict[str, str] = {
    # Banking & Financial Services
    "HDFCBANK": "Banking", "ICICIBANK": "Banking", "AXISBANK": "Banking",
    "KOTAKBANK": "Banking", "SBIN": "Banking", "BANKBARODA": "Banking",
    "INDUSINDBK": "Banking", "AUBANK": "Banking", "FEDERALBNK": "Banking",
    "IDFCFIRSTB": "Banking", "PNB": "Banking", "CANBK": "Banking",
    "BAJFINANCE": "NBFC", "BAJAJFINSV": "NBFC", "CHOLAFIN": "NBFC",
    "MUTHOOTFIN": "NBFC", "MANAPPURAM": "NBFC", "SHRIRAMFIN": "NBFC",
    "HDFCLIFE": "Insurance", "ICICIPRULI": "Insurance", "SBILIFE": "Insurance",

    # IT
    "TCS": "IT", "INFY": "IT", "WIPRO": "IT", "HCLTECH": "IT",
    "TECHM": "IT", "LTIM": "IT", "MPHASIS": "IT", "COFORGE": "IT",
    "PERSISTENT": "IT", "LTTS": "IT",

    # Energy
    "RELIANCE": "Energy", "ONGC": "Energy", "IOC": "Energy",
    "BPCL": "Energy", "HINDPETRO": "Energy", "GAIL": "Energy",
    "NTPC": "Energy", "POWERGRID": "Energy", "ADANIGREEN": "Energy",
    "TATAPOWER": "Energy",

    # Auto
    "MARUTI": "Auto", "TATAMOTORS": "Auto", "M&M": "Auto",
    "BAJAJ-AUTO": "Auto", "HEROMOTOCO": "Auto", "EICHERMOT": "Auto",
    "ASHOKLEY": "Auto", "TVSMOTOR": "Auto",

    # Pharma & Healthcare
    "SUNPHARMA": "Pharma", "DRREDDY": "Pharma", "CIPLA": "Pharma",
    "DIVISLAB": "Pharma", "APOLLOHOSP": "Pharma", "BIOCON": "Pharma",
    "LUPIN": "Pharma", "AUROPHARMA": "Pharma",

    # FMCG
    "HINDUNILVR": "FMCG", "ITC": "FMCG", "NESTLEIND": "FMCG",
    "BRITANNIA": "FMCG", "DABUR": "FMCG", "MARICO": "FMCG",
    "GODREJCP": "FMCG", "COLPAL": "FMCG", "TATACONSUM": "FMCG",

    # Metals & Mining
    "TATASTEEL": "Metals", "JSWSTEEL": "Metals", "HINDALCO": "Metals",
    "VEDL": "Metals", "COALINDIA": "Metals", "NMDC": "Metals",
    "SAIL": "Metals",

    # Cement & Construction
    "ULTRACEMCO": "Cement", "SHREECEM": "Cement", "AMBUJACEM": "Cement",
    "ACC": "Cement", "GRASIM": "Cement",
    "LT": "Infra", "ADANIENT": "Infra", "ADANIPORTS": "Infra",

    # Telecom
    "BHARTIARTL": "Telecom", "IDEA": "Telecom",

    # Media & Entertainment
    "ZEEL": "Media", "PVR": "Media",

    # Chemicals
    "PIDILITIND": "Chemicals", "UPL": "Chemicals", "SRF": "Chemicals",
    "ATUL": "Chemicals",

    # Realty
    "DLF": "Realty", "GODREJPROP": "Realty", "OBEROIRLTY": "Realty",
}

# Default max sector concentration
DEFAULT_MAX_SECTOR_PCT = 0.40  # 40%


def get_sector(symbol: str) -> str:
    """Return sector for a symbol. 'Other' if unmapped."""
    return SECTOR_MAP.get(symbol.upper(), "Other")


def compute_sector_exposure(
    positions: list[dict],
) -> dict[str, float]:
    """
    Compute sector exposure from open positions.

    Args:
        positions: list of dicts with at least {symbol, quantity, ltp}

    Returns:
        dict of sector → percentage of total deployed capital
    """
    sector_values: dict[str, float] = defaultdict(float)
    total = 0.0

    for pos in positions:
        symbol = pos.get("symbol", "")
        value = pos.get("quantity", 0) * pos.get("ltp", 0)
        sector = get_sector(symbol)
        sector_values[sector] += value
        total += value

    if total == 0:
        return {}

    return {
        sector: round(value / total, 4)
        for sector, value in sector_values.items()
    }


def check_sector_concentration(
    positions: list[dict],
    new_symbol: str,
    new_quantity: int,
    new_price: float,
    max_pct: float = DEFAULT_MAX_SECTOR_PCT,
) -> tuple[bool, str]:
    """
    Check if adding a new position would breach sector concentration limit.

    Args:
        positions: existing open positions [{symbol, quantity, ltp}]
        new_symbol: symbol to add
        new_quantity: quantity to add
        new_price: entry price
        max_pct: max allowed sector percentage (default 40%)

    Returns:
        (allowed, reason)
    """
    sector_values: dict[str, float] = defaultdict(float)
    total = 0.0

    for pos in positions:
        value = pos.get("quantity", 0) * pos.get("ltp", 0)
        sector = get_sector(pos.get("symbol", ""))
        sector_values[sector] += value
        total += value

    new_sector = get_sector(new_symbol)
    new_value = new_quantity * new_price
    total_after = total + new_value
    sector_after = sector_values[new_sector] + new_value

    if total_after == 0:
        return True, "ok"

    concentration = sector_after / total_after

    if concentration > max_pct:
        return (
            False,
            f"Sector {new_sector} would reach {concentration:.1%} (max {max_pct:.0%})"
        )
    return True, "ok"


def check_single_stock_exposure(
    positions: list[dict],
    new_symbol: str,
    new_quantity: int,
    new_price: float,
    total_capital: float,
    max_pct: float = 0.15,
) -> tuple[bool, str]:
    """
    Check if adding a new position would breach single-stock exposure limit.

    Args:
        total_capital: total portfolio capital (not just deployed)
        max_pct: max allowed single-stock percentage (default 15%)

    Returns:
        (allowed, reason)
    """
    # Sum existing exposure for this symbol
    existing_value = sum(
        pos.get("quantity", 0) * pos.get("ltp", 0)
        for pos in positions
        if pos.get("symbol", "") == new_symbol
    )

    new_value = new_quantity * new_price
    total_exposure = existing_value + new_value

    if total_capital <= 0:
        return True, "ok"

    exposure_pct = total_exposure / total_capital

    if exposure_pct > max_pct:
        return (
            False,
            f"{new_symbol} exposure would be {exposure_pct:.1%} of capital (max {max_pct:.0%})"
        )
    return True, "ok"
