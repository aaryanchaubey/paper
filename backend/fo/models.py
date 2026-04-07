"""
F&O Models — dataclasses for options/futures positions, Greeks, chain data.

All F&O-specific data structures live here. Pure data — no business logic.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
LOT_SIZES: dict[str, int] = {
    "NIFTY": 25,
    "BANKNIFTY": 15,
    "FINNIFTY": 25,
    # Stock F&O lot sizes (major ones)
    "RELIANCE": 250,
    "TCS": 150,
    "INFY": 300,
    "HDFCBANK": 550,
    "ICICIBANK": 700,
    "SBIN": 750,
    "AXISBANK": 600,
    "KOTAKBANK": 400,
    "TATAMOTORS": 575,
    "BAJFINANCE": 125,
    "LT": 150,
    "ITC": 1600,
    "HINDUNILVR": 300,
    "BHARTIARTL": 475,
    "MARUTI": 100,
    "SUNPHARMA": 350,
    "TATASTEEL": 550,
    "WIPRO": 1500,
    "HCLTECH": 350,
    "ADANIENT": 500,
}

STRIKE_GAPS: dict[str, float] = {
    "NIFTY": 50.0,
    "BANKNIFTY": 100.0,
    "FINNIFTY": 50.0,
}

# Default strike gap for stock options
DEFAULT_STRIKE_GAP = 2.5  # ₹2.50 for most stock options

EXPIRY_CALENDAR: dict[str, str] = {
    "nifty_weekly": "Every Thursday",
    "banknifty_weekly": "Every Wednesday",
    "finnifty_weekly": "Every Tuesday",
    "monthly": "Last Thursday of each month",
}


# ---------------------------------------------------------------------------
# Option type enum
# ---------------------------------------------------------------------------
class OptionType(str, enum.Enum):
    CE = "CE"  # Call
    PE = "PE"  # Put


class OptionAction(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"


# ---------------------------------------------------------------------------
# Greeks
# ---------------------------------------------------------------------------
@dataclass
class Greeks:
    """Option Greeks for a single position or portfolio aggregate."""
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0   # ₹/day (negative for long options)
    vega: float = 0.0    # ₹ per 1% IV change

    def __add__(self, other: Greeks) -> Greeks:
        return Greeks(
            delta=self.delta + other.delta,
            gamma=self.gamma + other.gamma,
            theta=self.theta + other.theta,
            vega=self.vega + other.vega,
        )

    def __mul__(self, scalar: float) -> Greeks:
        return Greeks(
            delta=self.delta * scalar,
            gamma=self.gamma * scalar,
            theta=self.theta * scalar,
            vega=self.vega * scalar,
        )

    def to_dict(self) -> dict:
        return {
            "delta": round(self.delta, 4),
            "gamma": round(self.gamma, 6),
            "theta": round(self.theta, 2),
            "vega": round(self.vega, 2),
        }


# ---------------------------------------------------------------------------
# Option Leg
# ---------------------------------------------------------------------------
@dataclass
class OptionLeg:
    """A single leg in a multi-leg options strategy."""
    action: OptionAction   # BUY or SELL
    option_type: OptionType  # CE or PE
    strike: float
    expiry: date
    lots: int = 1
    premium: float = 0.0    # per-unit premium at entry
    greeks: Greeks = field(default_factory=Greeks)

    @property
    def is_long(self) -> bool:
        return self.action == OptionAction.BUY

    @property
    def is_short(self) -> bool:
        return self.action == OptionAction.SELL

    def to_dict(self) -> dict:
        return {
            "action": self.action.value,
            "option_type": self.option_type.value,
            "strike": self.strike,
            "expiry": self.expiry.isoformat(),
            "lots": self.lots,
            "premium": self.premium,
            "greeks": self.greeks.to_dict(),
        }


# ---------------------------------------------------------------------------
# F&O Position
# ---------------------------------------------------------------------------
@dataclass
class FoPosition:
    """A complete F&O position (may have multiple legs)."""
    symbol: str                      # underlying (NIFTY, BANKNIFTY, RELIANCE, etc.)
    strategy_name: str               # e.g., "iron_condor", "long_call"
    legs: list[OptionLeg] = field(default_factory=list)
    entry_time: Optional[datetime] = None
    margin_used: float = 0.0         # SPAN + exposure margin
    net_premium: float = 0.0         # net premium paid/received

    @property
    def lot_size(self) -> int:
        return LOT_SIZES.get(self.symbol.upper(), 1)

    @property
    def total_lots(self) -> int:
        return max((leg.lots for leg in self.legs), default=0)

    @property
    def portfolio_greeks(self) -> Greeks:
        """Aggregate Greeks across all legs."""
        total = Greeks()
        for leg in self.legs:
            multiplier = 1.0 if leg.is_long else -1.0
            scaled = leg.greeks * (multiplier * leg.lots * self.lot_size)
            total = total + scaled
        return total

    @property
    def is_hedged(self) -> bool:
        """Check if position has both long and short legs (defined risk)."""
        has_long = any(leg.is_long for leg in self.legs)
        has_short = any(leg.is_short for leg in self.legs)
        return has_long and has_short

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "strategy_name": self.strategy_name,
            "legs": [leg.to_dict() for leg in self.legs],
            "entry_time": self.entry_time.isoformat() if self.entry_time else None,
            "margin_used": round(self.margin_used, 2),
            "net_premium": round(self.net_premium, 2),
            "portfolio_greeks": self.portfolio_greeks.to_dict(),
            "is_hedged": self.is_hedged,
        }


# ---------------------------------------------------------------------------
# Options Chain Data
# ---------------------------------------------------------------------------
@dataclass
class OptionsChainRow:
    """A single row (strike) from the options chain."""
    strike: float
    ce_oi: int = 0
    pe_oi: int = 0
    ce_volume: int = 0
    pe_volume: int = 0
    ce_iv: float = 0.0
    pe_iv: float = 0.0
    ce_ltp: float = 0.0
    pe_ltp: float = 0.0
    ce_delta: float = 0.0
    pe_delta: float = 0.0


@dataclass
class ChainAnalysis:
    """Derived analytics from options chain data."""
    pcr: float = 0.0             # Put-Call Ratio
    max_pain: float = 0.0        # Max pain strike
    support: list[float] = field(default_factory=list)      # Top 3 put OI strikes
    resistance: list[float] = field(default_factory=list)   # Top 3 call OI strikes
    iv_skew: float = 0.0         # Mean CE IV - Mean PE IV
    total_ce_oi: int = 0
    total_pe_oi: int = 0

    def to_dict(self) -> dict:
        return {
            "pcr": round(self.pcr, 2),
            "max_pain": self.max_pain,
            "support": self.support,
            "resistance": self.resistance,
            "iv_skew": round(self.iv_skew, 4),
            "total_ce_oi": self.total_ce_oi,
            "total_pe_oi": self.total_pe_oi,
        }


# ---------------------------------------------------------------------------
# Greeks Limits (portfolio-level)
# ---------------------------------------------------------------------------
GREEKS_LIMITS: dict[str, float] = {
    "net_delta_max": 50.0,
    "net_delta_min": -50.0,
    "theta_min": -500.0,       # max bleed ₹500/day
    "vega_max": 2000.0,
    "vega_min": -2000.0,
    "gamma_reduce_dte": 2,     # reduce gamma-heavy positions at 2 DTE
}
