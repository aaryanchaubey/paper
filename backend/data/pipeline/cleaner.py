"""
OHLCV Data Cleaner — fix common data quality issues.

Operations: dedup, NaN fill, outlier clamp, OHLC fix, zero-vol removal.
"""
from __future__ import annotations

import pandas as pd


def clean_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Clean raw OHLCV data. Returns a new DataFrame."""
    if df.empty:
        return df

    df = df.copy()
    df.columns = [c.lower() for c in df.columns]

    # 1. Remove duplicate timestamps
    if hasattr(df.index, 'duplicated'):
        df = df[~df.index.duplicated(keep='last')]

    # 2. Sort by time
    df = df.sort_index()

    # 3. Forward-fill NaN prices (small gaps)
    for col in ["open", "high", "low", "close"]:
        if col in df.columns:
            df[col] = df[col].ffill().bfill()

    # 4. Fill NaN volume with 0
    if "volume" in df.columns:
        df["volume"] = df["volume"].fillna(0).astype(int)

    # 5. Fix OHLC consistency
    if all(c in df.columns for c in ["open", "high", "low", "close"]):
        # high must be >= open and close
        df["high"] = df[["high", "open", "close"]].max(axis=1)
        # low must be <= open and close
        df["low"] = df[["low", "open", "close"]].min(axis=1)

    # 6. Remove rows with zero prices
    if "close" in df.columns:
        df = df[df["close"] > 0]

    # 7. Outlier clamping — remove candles with >50% single-bar move
    if "close" in df.columns and len(df) > 1:
        returns = df["close"].pct_change().abs()
        df = df[returns.fillna(0) < 0.5]  # drop >50% single-bar moves

    return df
