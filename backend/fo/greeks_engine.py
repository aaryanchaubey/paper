"""
Greeks Engine — Black-Scholes Greeks computation and portfolio monitoring.

Computes delta, gamma, theta, vega for individual options and aggregates
across the portfolio. Checks against GREEKS_LIMITS.
"""
from __future__ import annotations

import logging
import math
from datetime import date
from typing import Optional

from backend.fo.models import Greeks, GREEKS_LIMITS, FoPosition

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Black-Scholes helpers
# ---------------------------------------------------------------------------
def _norm_cdf(x: float) -> float:
    """Standard normal CDF (approximation)."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    """Standard normal PDF."""
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _d1(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Black-Scholes d1."""
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        return 0.0
    return (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))


def _d2(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Black-Scholes d2."""
    if T <= 0 or sigma <= 0:
        return 0.0
    return _d1(S, K, T, r, sigma) - sigma * math.sqrt(T)


# ---------------------------------------------------------------------------
# Individual option Greeks
# ---------------------------------------------------------------------------
def compute_greeks(
    spot: float,
    strike: float,
    dte: int,
    iv: float,
    option_type: str = "CE",
    risk_free_rate: float = 0.065,
    lot_size: int = 1,
) -> Greeks:
    """
    Compute Black-Scholes Greeks for a single option.

    Args:
        spot:           underlying spot price
        strike:         option strike price
        dte:            days to expiry
        iv:             implied volatility (annualized, e.g., 0.20 for 20%)
        option_type:    "CE" (call) or "PE" (put)
        risk_free_rate: annual risk-free rate (default 6.5% India)
        lot_size:       contract lot size

    Returns:
        Greeks dataclass with delta, gamma, theta, vega.
    """
    T = max(dte, 1) / 365.0  # time to expiry in years
    sigma = iv

    if spot <= 0 or strike <= 0 or sigma <= 0:
        return Greeks()

    d1_val = _d1(spot, strike, T, risk_free_rate, sigma)
    d2_val = _d2(spot, strike, T, risk_free_rate, sigma)
    sqrt_T = math.sqrt(T)

    # Delta
    if option_type == "CE":
        delta = _norm_cdf(d1_val)
    else:
        delta = _norm_cdf(d1_val) - 1.0

    # Gamma (same for calls and puts)
    gamma = _norm_pdf(d1_val) / (spot * sigma * sqrt_T) if (sigma * sqrt_T) > 0 else 0.0

    # Theta (per day, in ₹ per unit)
    pdf_d1 = _norm_pdf(d1_val)
    if option_type == "CE":
        theta = (
            -(spot * pdf_d1 * sigma) / (2 * sqrt_T)
            - risk_free_rate * strike * math.exp(-risk_free_rate * T) * _norm_cdf(d2_val)
        ) / 365.0
    else:
        theta = (
            -(spot * pdf_d1 * sigma) / (2 * sqrt_T)
            + risk_free_rate * strike * math.exp(-risk_free_rate * T) * _norm_cdf(-d2_val)
        ) / 365.0

    # Vega (per 1% IV change, in ₹ per unit)
    vega = spot * sqrt_T * pdf_d1 / 100.0

    return Greeks(
        delta=round(delta, 4),
        gamma=round(gamma, 6),
        theta=round(theta * lot_size, 2),
        vega=round(vega * lot_size, 2),
    )


# ---------------------------------------------------------------------------
# Portfolio-level Greeks
# ---------------------------------------------------------------------------
def aggregate_portfolio_greeks(positions: list[FoPosition]) -> Greeks:
    """
    Aggregate Greeks across all F&O positions.

    Returns total portfolio Greeks.
    """
    total = Greeks()
    for pos in positions:
        total = total + pos.portfolio_greeks
    return total


def check_greeks_limits(
    portfolio_greeks: Greeks,
    limits: Optional[dict[str, float]] = None,
) -> list[str]:
    """
    Check portfolio Greeks against limits.

    Returns list of alert strings. Empty list = all OK.
    """
    lim = limits or GREEKS_LIMITS
    alerts: list[str] = []

    if portfolio_greeks.delta > lim.get("net_delta_max", 50):
        alerts.append(
            f"Delta too high: {portfolio_greeks.delta:.1f} > {lim['net_delta_max']}"
        )
    if portfolio_greeks.delta < lim.get("net_delta_min", -50):
        alerts.append(
            f"Delta too low: {portfolio_greeks.delta:.1f} < {lim['net_delta_min']}"
        )
    if portfolio_greeks.theta < lim.get("theta_min", -500):
        alerts.append(
            f"Theta bleed too high: ₹{portfolio_greeks.theta:.0f}/day (min ₹{lim['theta_min']:.0f})"
        )
    if portfolio_greeks.vega > lim.get("vega_max", 2000):
        alerts.append(
            f"Vega exposure too high: ₹{portfolio_greeks.vega:.0f} > ₹{lim['vega_max']:.0f}"
        )
    if portfolio_greeks.vega < lim.get("vega_min", -2000):
        alerts.append(
            f"Vega exposure too low: ₹{portfolio_greeks.vega:.0f} < ₹{lim['vega_min']:.0f}"
        )

    return alerts
