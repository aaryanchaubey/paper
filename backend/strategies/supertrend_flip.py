"""
Supertrend Flip Strategy.

Signal: Supertrend direction changes from -1 to +1 (BUY) or +1 to -1 (SELL).
Catches sustained trend reversals early using the Supertrend indicator.

Window: 9:30–14:00 IST
SL: Supertrend line value at entry
Target: 2× ATR from entry (initial)
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.data.indicators import TechnicalIndicators
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class SupertrendFlipStrategy(BaseStrategy):
    name = "supertrend_flip"
    display_name = "Supertrend Flip"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.st_period: int = p.get("supertrend_period", 7)
        self.st_multiplier: float = p.get("supertrend_multiplier", 3.0)
        self.target_atr_mult: float = p.get("target_atr_multiplier", 2.0)
        self.min_atr_pct: float = p.get("min_atr_pct", 0.3)
        self.max_trades_per_day: int = p.get("max_trades_per_day", 4)
        self.entry_window_end: str = p.get("entry_window_end", "14:00")

        self._trade_count: int = 0
        self._last_reset_date: str = ""
        self._prev_direction: dict[str, int] = {}  # symbol → last known direction

    def _reset_if_new_day(self) -> None:
        today = datetime.now(IST).strftime("%Y-%m-%d")
        if today != self._last_reset_date:
            self._trade_count = 0
            self._prev_direction.clear()
            self._last_reset_date = today

    async def scan(self, symbols: list[str], market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        now = datetime.now(IST)
        signals: list[Signal] = []

        market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
        if now < market_open:
            return signals

        parts = self.entry_window_end.split(":")
        window_end = now.replace(hour=int(parts[0]), minute=int(parts[1]), second=0, microsecond=0)
        if now > window_end:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        data = market_data or {}

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            candles = sym_data.get("candles_15m", [])
            ltp = sym_data.get("ltp", 0)

            if not candles or len(candles) < 10 or ltp <= 0:
                continue

            try:
                import pandas as pd
                df = pd.DataFrame(candles)
                df.columns = [c.lower() for c in df.columns]

                st = TechnicalIndicators.supertrend(df, period=self.st_period, mult=self.st_multiplier)
                direction = st["direction"]
                supertrend_val = st["supertrend"]

                if direction.empty or pd.isna(direction.iloc[-1]):
                    continue

                curr_dir = int(direction.iloc[-1])
                prev_dir = self._prev_direction.get(symbol)
                self._prev_direction[symbol] = curr_dir

                if prev_dir is None:
                    continue  # first scan — establish baseline

                # No flip
                if curr_dir == prev_dir:
                    continue

                sl_val = float(supertrend_val.iloc[-1])
                atr = TechnicalIndicators.atr_series(df)
                atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0

                if atr_val <= 0:
                    continue

                # Filter: ATR must be meaningful
                atr_pct = (atr_val / ltp) * 100
                if atr_pct < self.min_atr_pct:
                    continue

                if curr_dir == 1 and prev_dir == -1:
                    # Bullish flip
                    target = ltp + self.target_atr_mult * atr_val
                    confidence = min(0.55 + atr_pct * 0.05, 0.85)
                    signals.append(Signal(
                        symbol=symbol,
                        action="BUY",
                        price=ltp,
                        stop_loss=round(sl_val, 2),
                        target=round(target, 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"Supertrend flipped bullish (ATR {atr_pct:.1f}%)",
                    ))
                    self._trade_count += 1

                elif curr_dir == -1 and prev_dir == 1:
                    # Bearish flip
                    target = ltp - self.target_atr_mult * atr_val
                    confidence = min(0.55 + atr_pct * 0.05, 0.85)
                    signals.append(Signal(
                        symbol=symbol,
                        action="SELL",
                        price=ltp,
                        stop_loss=round(sl_val, 2),
                        target=round(max(target, 0), 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"Supertrend flipped bearish (ATR {atr_pct:.1f}%)",
                    ))
                    self._trade_count += 1

            except Exception as e:
                logger.warning("Supertrend scan error for %s: %s", symbol, e)
                continue

        return signals
