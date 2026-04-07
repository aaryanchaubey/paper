"""
OHLCV Data Normalizer — unified schema, timezone, precision.

Ensures all data has consistent column names, UTC timestamps, and rounding.
"""
from __future__ import annotations

import pandas as pd


def normalize_ohlcv(df: pd.DataFrame, interval: str = "1d") -> pd.DataFrame:
    """Normalize OHLCV to standard schema."""
    if df.empty:
        return df

    df = df.copy()

    # 1. Lowercase column names
    df.columns = [c.lower() for c in df.columns]

    # 2. Ensure datetime index is UTC
    if hasattr(df.index, 'tz'):
        if df.index.tz is None:
            df.index = df.index.tz_localize("UTC")
        else:
            df.index = df.index.tz_convert("UTC")

    # 3. Round prices to 4 decimal places
    for col in ["open", "high", "low", "close"]:
        if col in df.columns:
            df[col] = df[col].round(4)

    # 4. Ensure volume is integer
    if "volume" in df.columns:
        df["volume"] = df["volume"].fillna(0).astype(int)

    # 5. Add interval metadata
    df.attrs["interval"] = interval

    return df
