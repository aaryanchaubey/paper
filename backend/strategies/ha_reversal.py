"""
Heikin-Ashi Reversal Strategy.

Signal: HA candle colour flips after 3+ consecutive same-colour bars.
Smoothed price action reduces whipsaws compared to regular candles.

Window: 9:45–13:00 IST
SL: 1.5× ATR from entry
Target: 2× ATR from entry
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.data.indicators import TechnicalIndicators
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class HeikinAshiReversalStrategy(BaseStrategy):
    name = "ha_reversal"
    display_name = "Heikin-Ashi Reversal"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.min_consecutive: int = p.get("min_consecutive_bars", 3)
        self.sl_atr_mult: float = p.get("sl_atr_multiplier", 1.5)
        self.target_atr_mult: float = p.get("target_atr_multiplier", 2.0)
        self.max_trades_per_day: int = p.get("max_trades_per_day", 3)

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

        window_start = now.replace(hour=9, minute=45, second=0, microsecond=0)
        window_end = now.replace(hour=13, minute=0, second=0, microsecond=0)
        if now < window_start or now > window_end:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        data = market_data or {}

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            candles = sym_data.get("candles_15m", [])
            ltp = sym_data.get("ltp", 0)

            if not candles or len(candles) < self.min_consecutive + 5 or ltp <= 0:
                continue

            try:
                import pandas as pd
                df = pd.DataFrame(candles)
                df.columns = [c.lower() for c in df.columns]

                ha = TechnicalIndicators.heikin_ashi(df)
                if ha.empty or len(ha) < self.min_consecutive + 2:
                    continue

                # Determine HA candle colours (green = close > open, red = close < open)
                ha["green"] = ha["ha_close"] > ha["ha_open"]

                # Look at last N+1 bars: first N should be same colour, last one should flip
                window = ha.iloc[-(self.min_consecutive + 1):]
                prev_bars = window.iloc[:-1]
                last_bar = window.iloc[-1]

                all_green = prev_bars["green"].all()
                all_red = (~prev_bars["green"]).all()
                last_green = bool(last_bar["green"])

                atr = TechnicalIndicators.atr_series(df)
                atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0
                if atr_val <= 0:
                    continue

                # Bearish reversal: N green bars, then red
                if all_green and not last_green:
                    sl = ltp + self.sl_atr_mult * atr_val
                    target = ltp - self.target_atr_mult * atr_val
                    confidence = min(0.55 + self.min_consecutive * 0.03, 0.80)

                    signals.append(Signal(
                        symbol=symbol,
                        action="SELL",
                        price=ltp,
                        stop_loss=round(sl, 2),
                        target=round(max(target, 0), 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"HA reversal: {self.min_consecutive} green bars → red flip",
                    ))
                    self._trade_count += 1

                # Bullish reversal: N red bars, then green
                elif all_red and last_green:
                    sl = ltp - self.sl_atr_mult * atr_val
                    target = ltp + self.target_atr_mult * atr_val
                    confidence = min(0.55 + self.min_consecutive * 0.03, 0.80)

                    signals.append(Signal(
                        symbol=symbol,
                        action="BUY",
                        price=ltp,
                        stop_loss=round(sl, 2),
                        target=round(target, 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"HA reversal: {self.min_consecutive} red bars → green flip",
                    ))
                    self._trade_count += 1

            except Exception as e:
                logger.warning("HA reversal scan error for %s: %s", symbol, e)
                continue

        return signals
