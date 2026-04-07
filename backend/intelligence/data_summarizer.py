"""
Data Summarizer — compresses market data into compact text for LLM consumption.

Instead of feeding raw OHLCV to the LLM (expensive, token-heavy),
this module creates 2-3 sentence summaries of each symbol's current state.

NOT an LLM call itself — this is a data compression step that runs BEFORE LLM calls.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class DataSummarizer:
    """Compresses market data into token-efficient text summaries."""

    def summarize_symbol(self, symbol: str, df, quote: dict) -> str:
        """
        Compress a symbol's data into a compact text summary.

        Args:
            symbol: Trading symbol
            df: DataFrame with OHLCV + indicators (RSI_14, SMA_200, ATR_14, Volume_Ratio)
            quote: Dict with price, change_pct

        Returns:
            Compact text like "RELIANCE: Rs2500 (+1.2%), RSI 65 (neutral), above SMA200"
        """
        try:
            import pandas as pd
        except ImportError:
            return f"{symbol}: Rs{quote.get('price', 0):.0f}"

        if df is None or (hasattr(df, 'empty') and df.empty):
            return f"{symbol}: No data"

        last = df.iloc[-1]
        parts = [f"{symbol}: Rs{quote.get('price', 0):.0f}"]

        # Change
        chg = quote.get("change_pct", 0)
        parts.append(f"({'+'if chg >= 0 else ''}{chg:.1f}%)")

        # RSI
        rsi = last.get("RSI_14") if hasattr(last, 'get') else None
        if rsi is not None and not (hasattr(pd, 'isna') and pd.isna(rsi)):
            zone = "oversold" if rsi < 30 else "overbought" if rsi > 70 else "neutral"
            parts.append(f"RSI {rsi:.0f} ({zone})")

        # SMA position
        sma200 = last.get("SMA_200") if hasattr(last, 'get') else None
        close = last.get("Close", 0) if hasattr(last, 'get') else 0
        if sma200 is not None and not (hasattr(pd, 'isna') and pd.isna(sma200)) and close > 0:
            parts.append("above SMA200" if close > sma200 else "below SMA200")

        # Volume
        vol_ratio = last.get("Volume_Ratio") if hasattr(last, 'get') else None
        if vol_ratio is not None and not (hasattr(pd, 'isna') and pd.isna(vol_ratio)):
            parts.append(f"vol {vol_ratio:.1f}x avg")

        # ATR
        atr = last.get("ATR_14") if hasattr(last, 'get') else None
        if atr is not None and not (hasattr(pd, 'isna') and pd.isna(atr)):
            parts.append(f"ATR Rs{atr:.0f}")

        return ", ".join(parts)

    def summarize_portfolio(self, positions: list[dict]) -> str:
        """Compress portfolio state into compact text."""
        if not positions:
            return "No open positions"

        total_pnl = sum(p.get("pnl", 0) for p in positions)
        count = len(positions)
        winners = sum(1 for p in positions if p.get("pnl", 0) > 0)

        return (
            f"{count} positions, {winners} winning, "
            f"total PnL Rs{total_pnl:+,.0f}"
        )
