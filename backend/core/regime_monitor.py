"""
Regime Monitor — market regime detection + strategy selection matrix.

Detects regime from Nifty daily data, VIX, and SGX overnight change.
Zero LLM tokens — all rule-based.

Regimes:  trending_up | trending_down | ranging | volatile
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

import pandas as pd

from backend.data.indicators import TechnicalIndicators

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------------------
# Strategy Selection Matrix
# (regime, bias) → [primary, fallback_11am, fallback_1pm]
# ---------------------------------------------------------------------------
STRATEGY_PRIORITY: dict[tuple[str, str], list[str]] = {
    ("trending_up",   "bullish"):  ["orb",       "momentum",      "supertrend_flip"],
    ("trending_up",   "neutral"):  ["orb",       "macd_pullback", "momentum"],
    ("trending_up",   "bearish"):  ["vwap",      "macd_pullback", "vwap"],
    ("trending_down", "bullish"):  ["vwap",      "macd_pullback", "vwap"],
    ("trending_down", "neutral"):  ["orb",       "momentum",      "supertrend_flip"],
    ("trending_down", "bearish"):  ["orb",       "momentum",      "supertrend_flip"],
    ("ranging",       "bullish"):  ["vwap",      "bollinger_squeeze", "orb"],
    ("ranging",       "bearish"):  ["vwap",      "bollinger_squeeze", "orb"],
    ("ranging",       "neutral"):  ["vwap",      "vwap",          "vwap"],
    ("volatile",      "bullish"):  ["momentum",  "orb",           "vwap"],
    ("volatile",      "bearish"):  ["momentum",  "orb",           "vwap"],
    ("volatile",      "neutral"):  ["vwap",      "vwap",          "vwap"],
}

# Default fallback if (regime, bias) pair not in matrix
_DEFAULT_PRIORITY = ["vwap", "vwap", "vwap"]


def detect_regime(
    nifty_daily: pd.DataFrame,
    vix: float = 15.0,
    sgx_pct: float = 0.0,
) -> str:
    """
    Detect current market regime from Nifty daily data.

    Args:
        nifty_daily: DataFrame with columns [open, high, low, close] — at least 20 rows.
        vix:         India VIX value.
        sgx_pct:     SGX Nifty overnight change (%).

    Returns:
        One of: "trending_up", "trending_down", "ranging", "volatile"
    """
    if nifty_daily is None or len(nifty_daily) < 10:
        return "ranging"

    # Normalise column names
    df = nifty_daily.copy()
    df.columns = [c.lower() for c in df.columns]

    # VIX-based volatility override
    if vix > 25:
        return "volatile"

    # ADX for trend strength
    adx_data = TechnicalIndicators.adx(df, period=14)
    adx_val = float(adx_data["adx"].iloc[-1]) if not adx_data["adx"].empty else 20.0

    # 5-day return
    if len(df) >= 6:
        return_5d = (df["close"].iloc[-1] / df["close"].iloc[-6] - 1) * 100
    else:
        return_5d = 0.0

    # Trend detection
    if adx_val > 25 and return_5d > 1.5:
        return "trending_up"
    elif adx_val > 25 and return_5d < -1.5:
        return "trending_down"
    else:
        return "ranging"


def get_active_strategies(
    regime: str,
    bias: str = "neutral",
) -> list[str]:
    """
    Get the ordered list of strategies for current regime and bias.

    Returns:
        [primary_strategy, fallback_11am, fallback_1pm] — lowercase names
        matching registry keys.
    """
    key = (regime, bias)
    return list(STRATEGY_PRIORITY.get(key, _DEFAULT_PRIORITY))


def get_strategy_for_time(
    regime: str,
    bias: str = "neutral",
    current_time: datetime | None = None,
) -> str:
    """
    Get the single best strategy for the current time slot.

    Time slots:
        09:15–11:00  → primary
        11:00–13:00  → fallback_11am
        13:00–15:15  → fallback_1pm

    Returns:
        Strategy name (lowercase, matching registry key).
    """
    strategies = get_active_strategies(regime, bias)

    if current_time is None:
        current_time = datetime.now(IST)

    # Ensure IST
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=IST)

    hour_min = current_time.hour * 100 + current_time.minute

    if hour_min < 1100:
        return strategies[0]  # primary
    elif hour_min < 1300:
        return strategies[1]  # fallback 11am
    else:
        return strategies[2]  # fallback 1pm
