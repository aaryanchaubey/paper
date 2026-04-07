"""
Feature Engineer — compute ML features from price/volume/fundamental data.

All features are point-in-time safe (no look-ahead bias).
Returns a flat dict of feature values for a single stock on a single day.
"""
from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


def compute_return(prices: list[float], days: int) -> float:
    """N-day return from price series (oldest first)."""
    if len(prices) < days + 1 or prices[-(days + 1)] <= 0:
        return 0.0
    return round(prices[-1] / prices[-(days + 1)] - 1, 6)


def compute_rsi(prices: list[float], period: int = 14) -> float:
    """
    RSI from daily close prices.

    Returns:
        RSI value (0–100). Returns 50 if insufficient data.
    """
    if len(prices) < period + 1:
        return 50.0

    changes = [prices[i] - prices[i - 1] for i in range(len(prices) - period, len(prices))]
    gains = [max(0, c) for c in changes]
    losses = [max(0, -c) for c in changes]

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - 100 / (1 + rs), 4)


def compute_atr_normalized(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 14,
) -> float:
    """
    ATR normalised by current price (ATR / close).

    Returns fraction (e.g., 0.02 = 2% daily range).
    """
    if len(highs) < period + 1 or len(lows) < period + 1 or len(closes) < period + 1:
        return 0.0

    trs = []
    for i in range(-period, 0):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)

    atr = sum(trs) / period
    current_close = closes[-1]
    if current_close <= 0:
        return 0.0
    return round(atr / current_close, 6)


def compute_volume_ratio(volumes: list[int], lookback: int = 20) -> float:
    """Current volume / 20-day average volume."""
    if len(volumes) < lookback + 1:
        return 1.0
    avg = sum(volumes[-(lookback + 1):-1]) / lookback
    if avg <= 0:
        return 1.0
    return round(volumes[-1] / avg, 4)


def compute_bb_position(
    prices: list[float],
    period: int = 20,
    num_std: float = 2.0,
) -> float:
    """
    Bollinger Band position: (price - lower) / (upper - lower).

    0 = at lower band, 1 = at upper band, 0.5 = at middle.
    """
    if len(prices) < period:
        return 0.5

    window = prices[-period:]
    mean = sum(window) / period
    variance = sum((p - mean) ** 2 for p in window) / period
    std = math.sqrt(variance) if variance > 0 else 0.0

    upper = mean + num_std * std
    lower = mean - num_std * std
    band_width = upper - lower

    if band_width == 0:
        return 0.5

    return round((prices[-1] - lower) / band_width, 4)


def compute_vwap_deviation(
    price: float,
    vwap: float,
) -> float:
    """(price - VWAP) / VWAP as fraction."""
    if vwap <= 0:
        return 0.0
    return round((price - vwap) / vwap, 6)


def compute_relative_strength(
    stock_prices: list[float],
    index_prices: list[float],
    lookback: int = 20,
) -> float:
    """
    Relative strength: stock return / index return over lookback.

    > 1.0 = outperforming;  < 1.0 = underperforming.
    """
    if len(stock_prices) < lookback + 1 or len(index_prices) < lookback + 1:
        return 1.0

    stock_ret = stock_prices[-1] / stock_prices[-(lookback + 1)] - 1
    index_ret = index_prices[-1] / index_prices[-(lookback + 1)] - 1

    if index_ret == 0:
        return 1.0 + stock_ret

    # RS = (1 + stock_ret) / (1 + index_ret)
    return round((1 + stock_ret) / (1 + index_ret), 4)


def compute_features(
    prices: list[float],
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    volumes: list[int] | None = None,
    vwap: float = 0.0,
    index_prices: list[float] | None = None,
) -> dict[str, float]:
    """
    Compute all ML features for a single stock.

    Args:
        prices:       daily close prices (oldest first, at least 253 values)
        highs:        daily high prices
        lows:         daily low prices
        volumes:      daily volumes
        vwap:         current VWAP
        index_prices: benchmark index daily closes

    Returns:
        Feature dict with all computed values.
    """
    features: dict[str, float] = {}

    # Price-derived returns
    features["return_1d"] = compute_return(prices, 1)
    features["return_5d"] = compute_return(prices, 5)
    features["return_20d"] = compute_return(prices, 20)

    # RSI
    features["rsi_14"] = compute_rsi(prices, 14)

    # ATR normalised
    if highs and lows:
        features["atr_14"] = compute_atr_normalized(highs, lows, prices, 14)
    else:
        features["atr_14"] = 0.0

    # Volume ratio
    if volumes:
        features["vol_ratio"] = compute_volume_ratio(volumes, 20)
    else:
        features["vol_ratio"] = 1.0

    # Bollinger position
    features["bb_position"] = compute_bb_position(prices, 20)

    # VWAP deviation
    features["vwap_deviation"] = compute_vwap_deviation(prices[-1] if prices else 0, vwap)

    # Relative strength vs index
    if index_prices:
        features["rs_rank"] = compute_relative_strength(prices, index_prices, 20)
    else:
        features["rs_rank"] = 1.0

    return features
