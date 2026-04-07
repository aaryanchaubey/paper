"""
OHLCV Data Enricher — add technical indicators and derived columns.

Adds: SMA, EMA, RSI, ATR, VWAP, volume ratio, returns, volatility.
Uses backend.data.indicators for computation.
"""
from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def enrich_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Add technical indicators to an OHLCV DataFrame."""
    if df.empty or len(df) < 5:
        return df

    df = df.copy()

    try:
        from backend.data.indicators import TechnicalIndicators

        # Moving averages
        if len(df) >= 20:
            df["sma_20"] = TechnicalIndicators.sma(df["close"], period=20)
            df["ema_20"] = TechnicalIndicators.ema(df["close"], period=20)
        if len(df) >= 50:
            df["ema_50"] = TechnicalIndicators.ema(df["close"], period=50)

        # RSI
        if len(df) >= 15:
            rsi = TechnicalIndicators.rsi(df["close"], period=14)
            df["rsi"] = rsi

        # ATR
        if len(df) >= 15:
            atr = TechnicalIndicators.atr(df, period=14)
            if hasattr(atr, '__len__') and len(atr) == len(df):
                df["atr"] = atr
            elif isinstance(atr, (int, float)):
                df["atr"] = atr

        # VWAP (intraday only)
        if "volume" in df.columns and df["volume"].sum() > 0:
            try:
                vwap = TechnicalIndicators.vwap(df)
                if hasattr(vwap, '__len__') and len(vwap) == len(df):
                    df["vwap"] = vwap
            except Exception:
                pass

        # Volume ratio (vs 20-period average)
        if "volume" in df.columns and len(df) >= 20:
            avg_vol = df["volume"].rolling(20).mean()
            df["volume_ratio"] = (df["volume"] / avg_vol).round(2)

        # Returns
        df["returns"] = df["close"].pct_change()
        df["returns_pct"] = (df["returns"] * 100).round(4)

        # Volatility (20-period rolling std of returns)
        if len(df) >= 20:
            df["volatility"] = df["returns"].rolling(20).std().round(6)

    except ImportError:
        logger.debug("Indicators module not available for enrichment")
    except Exception as exc:
        logger.debug("Enrichment failed: %s", exc)

    return df
