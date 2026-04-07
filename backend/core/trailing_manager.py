"""
Trailing Manager — trailing stop-loss + adaptive target computation.

Three SL modes:
  ATR_BASED:  SL trails by 1.5× ATR from current price
  SUPERTREND: SL follows the Supertrend indicator line
  SWING_LOW:  SL = 3-bar swing low (long) or swing high (short)

Adaptive target expands when momentum is confirmed (>0.5% move) and
holds when RSI signals overbought/oversold conditions.

Core invariant: SL only moves in the trade's favour — never widens.
"""
from __future__ import annotations

import enum
import logging

import pandas as pd

from backend.data.indicators import TechnicalIndicators

logger = logging.getLogger(__name__)


class TrailingSLMode(str, enum.Enum):
    ATR_BASED = "atr"
    SUPERTREND = "supertrend"
    SWING_LOW = "swing_low"


def candles_to_df(candles: list[dict]) -> pd.DataFrame:
    """Convert list of candle dicts to DataFrame expected by indicators."""
    df = pd.DataFrame(candles)
    # Normalise column names to lowercase
    df.columns = [c.lower() for c in df.columns]
    return df


def compute_trailing_sl(
    side: str,
    current_sl: float,
    candles: list[dict],
    mode: TrailingSLMode = TrailingSLMode.ATR_BASED,
    atr_multiplier: float = 1.5,
) -> float:
    """
    Compute a new trailing stop-loss.

    Args:
        side:           "BUY" or "SELL"
        current_sl:     existing stop-loss price (0 if none)
        candles:        recent OHLCV candles (at least 15 bars)
        mode:           trailing SL algorithm
        atr_multiplier: ATR multiplier (only for ATR_BASED mode)

    Returns:
        Updated stop-loss price. Only moves in the trade's favour.
    """
    if not candles or len(candles) < 5:
        return current_sl

    df = candles_to_df(candles)
    ltp = float(df["close"].iloc[-1])

    if mode == TrailingSLMode.ATR_BASED:
        atr = TechnicalIndicators.atr_series(df)
        if atr.empty or pd.isna(atr.iloc[-1]):
            return current_sl
        atr_val = float(atr.iloc[-1])
        if side == "BUY":
            new_sl = ltp - atr_multiplier * atr_val
        else:
            new_sl = ltp + atr_multiplier * atr_val

    elif mode == TrailingSLMode.SUPERTREND:
        st = TechnicalIndicators.supertrend(df)
        st_series = st["supertrend"]
        if st_series.empty or pd.isna(st_series.iloc[-1]):
            return current_sl
        new_sl = float(st_series.iloc[-1])

    elif mode == TrailingSLMode.SWING_LOW:
        if len(df) < 3:
            return current_sl
        if side == "BUY":
            new_sl = float(df["low"].iloc[-3:].min())
        else:
            new_sl = float(df["high"].iloc[-3:].max())
    else:
        return current_sl

    # Core invariant: SL only moves in the trade's favour
    if current_sl and current_sl > 0:
        if side == "BUY":
            new_sl = max(new_sl, current_sl)  # only moves up for longs
        else:
            new_sl = min(new_sl, current_sl)  # only moves down for shorts

    return round(new_sl, 2)


def compute_trailing_target(
    side: str,
    entry_price: float,
    current_target: float,
    candles: list[dict],
    momentum_threshold: float = 0.005,
    rsi_overbought: float = 78.0,
    rsi_oversold: float = 22.0,
) -> float:
    """
    Compute an adaptive trailing target.

    Expands target when momentum is confirmed (price moved >0.5% from entry).
    Holds target when RSI signals exhaustion (overbought/oversold).

    Args:
        side:                "BUY" or "SELL"
        entry_price:         trade entry price
        current_target:      existing target price (0 if none)
        candles:             recent OHLCV candles
        momentum_threshold:  min move % from entry to expand target
        rsi_overbought:      RSI level above which long targets hold
        rsi_oversold:        RSI level below which short targets hold

    Returns:
        Updated target price.
    """
    if not candles or len(candles) < 5 or entry_price <= 0:
        return current_target

    df = candles_to_df(candles)
    ltp = float(df["close"].iloc[-1])

    atr = TechnicalIndicators.atr_series(df)
    rsi = TechnicalIndicators.rsi(df["close"])

    atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0.0
    rsi_val = float(rsi.iloc[-1]) if not rsi.empty and not pd.isna(rsi.iloc[-1]) else 50.0

    # Calculate move from entry
    if side == "BUY":
        move_pct = (ltp - entry_price) / entry_price
    else:
        move_pct = (entry_price - ltp) / entry_price

    # Overbought/oversold: hold current target (don't expand)
    if side == "BUY" and rsi_val > rsi_overbought:
        return current_target
    if side == "SELL" and rsi_val < rsi_oversold:
        return current_target

    # Momentum confirmed: expand target by 1 ATR
    if move_pct > momentum_threshold and atr_val > 0:
        if side == "BUY":
            new_target = ltp + atr_val
        else:
            new_target = ltp - atr_val
        return round(new_target, 2)

    # Default: keep current target
    return current_target
