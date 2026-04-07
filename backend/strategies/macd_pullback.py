"""
MACD Pullback Strategy.

Signal: MACD histogram shrinks back toward zero in the direction of the
existing trend, then re-expands — a low-risk continuation entry.

Window: 10:00–14:00 IST
SL: Recent swing low/high (3-bar)
Target: 1.5× ATR from entry
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.data.indicators import TechnicalIndicators
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class MACDPullbackStrategy(BaseStrategy):
    name = "macd_pullback"
    display_name = "MACD Pullback"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.macd_fast: int = p.get("macd_fast", 12)
        self.macd_slow: int = p.get("macd_slow", 26)
        self.macd_signal: int = p.get("macd_signal", 9)
        self.target_atr_mult: float = p.get("target_atr_multiplier", 1.5)
        self.max_trades_per_day: int = p.get("max_trades_per_day", 4)
        self.min_histogram_bars: int = p.get("min_histogram_bars", 3)

        self._trade_count: int = 0
        self._last_reset_date: str = ""

    def _reset_if_new_day(self) -> None:
        today = datetime.now(IST).strftime("%Y-%m-%d")
        if today != self._last_reset_date:
            self._trade_count = 0
            self._last_reset_date = today

    async def scan(self, symbols: list[str], market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        now = datetime.now(IST)
        signals: list[Signal] = []

        window_start = now.replace(hour=10, minute=0, second=0, microsecond=0)
        window_end = now.replace(hour=14, minute=0, second=0, microsecond=0)
        if now < window_start or now > window_end:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        data = market_data or {}

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            candles = sym_data.get("candles_15m", [])
            ltp = sym_data.get("ltp", 0)

            if not candles or len(candles) < 30 or ltp <= 0:
                continue

            try:
                import pandas as pd
                df = pd.DataFrame(candles)
                df.columns = [c.lower() for c in df.columns]

                macd_data = TechnicalIndicators.macd(
                    df["close"], fast=self.macd_fast, slow=self.macd_slow, signal=self.macd_signal
                )
                histogram = macd_data["histogram"]
                macd_line = macd_data["macd"]

                if histogram.empty or len(histogram) < self.min_histogram_bars + 2:
                    continue

                # Need at least min_histogram_bars of same-sign histogram, then a pullback
                recent = histogram.iloc[-(self.min_histogram_bars + 2):]
                recent_clean = recent.dropna()
                if len(recent_clean) < self.min_histogram_bars + 2:
                    continue

                vals = recent_clean.values

                # Bullish: histogram was positive, pulled back (shrunk), now re-expanding
                if (all(v > 0 for v in vals[:-2])
                        and vals[-2] < vals[-3]   # pullback (shrink)
                        and vals[-1] > vals[-2]):  # re-expansion
                    atr = TechnicalIndicators.atr_series(df)
                    atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0
                    if atr_val <= 0:
                        continue

                    sl = float(df["low"].iloc[-3:].min())
                    target = ltp + self.target_atr_mult * atr_val
                    confidence = min(0.55 + abs(float(macd_line.iloc[-1])) * 0.01, 0.85)

                    signals.append(Signal(
                        symbol=symbol,
                        action="BUY",
                        price=ltp,
                        stop_loss=round(sl, 2),
                        target=round(target, 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason="MACD histogram pullback re-expansion (bullish continuation)",
                    ))
                    self._trade_count += 1

                # Bearish: histogram was negative, pulled back, now re-expanding down
                elif (all(v < 0 for v in vals[:-2])
                        and vals[-2] > vals[-3]   # pullback (less negative)
                        and vals[-1] < vals[-2]):  # re-expansion (more negative)
                    atr = TechnicalIndicators.atr_series(df)
                    atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0
                    if atr_val <= 0:
                        continue

                    sl = float(df["high"].iloc[-3:].max())
                    target = ltp - self.target_atr_mult * atr_val
                    confidence = min(0.55 + abs(float(macd_line.iloc[-1])) * 0.01, 0.85)

                    signals.append(Signal(
                        symbol=symbol,
                        action="SELL",
                        price=ltp,
                        stop_loss=round(sl, 2),
                        target=round(max(target, 0), 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason="MACD histogram pullback re-expansion (bearish continuation)",
                    ))
                    self._trade_count += 1

            except Exception as e:
                logger.warning("MACD pullback scan error for %s: %s", symbol, e)
                continue

        return signals
