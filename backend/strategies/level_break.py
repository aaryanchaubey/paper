"""
Institutional Level Break Strategy.

Signal: Price breaks previous day's high/low (PDH/PDL) or weekly pivot
with strong volume. Institutions defend these levels — a break with
conviction signals large-player participation.

Window: 10:00–15:00 IST
SL: Previous support/resistance (opposite of break direction)
Target: 1.5× ATR from entry
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.data.indicators import TechnicalIndicators
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class LevelBreakStrategy(BaseStrategy):
    name = "level_break"
    display_name = "Institutional Level Break"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.volume_surge_mult: float = p.get("volume_surge_multiplier", 2.0)
        self.buffer_pct: float = p.get("buffer_pct", 0.1)
        self.target_atr_mult: float = p.get("target_atr_multiplier", 1.5)
        self.max_trades_per_day: int = p.get("max_trades_per_day", 4)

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
        window_end = now.replace(hour=15, minute=0, second=0, microsecond=0)
        if now < window_start or now > window_end:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        data = market_data or {}

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            ltp = sym_data.get("ltp", 0)
            volume = sym_data.get("volume", 0)
            avg_volume = sym_data.get("avg_volume", 0)

            # Daily candles for PDH/PDL + pivot points
            candles_1d = sym_data.get("candles_1d", [])

            if ltp <= 0 or not candles_1d or len(candles_1d) < 3:
                continue

            try:
                import pandas as pd
                df_daily = pd.DataFrame(candles_1d)
                df_daily.columns = [c.lower() for c in df_daily.columns]

                # Previous day's high/low
                prev = df_daily.iloc[-2]
                pdh = float(prev["high"])
                pdl = float(prev["low"])
                prev_close = float(prev["close"])

                # Volume check
                volume_ok = avg_volume <= 0 or volume >= avg_volume * self.volume_surge_mult

                if not volume_ok:
                    continue

                buffer = ltp * (self.buffer_pct / 100)

                # Compute pivot points for reference levels
                pivots = TechnicalIndicators.pivot_points(pdh, pdl, prev_close)
                pivot_pp = pivots["pp"]

                # ATR for target
                atr = TechnicalIndicators.atr_series(df_daily)
                atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0
                if atr_val <= 0:
                    continue

                # PDH breakout → BUY
                if ltp > pdh + buffer:
                    sl = max(pdl, pivot_pp)  # support at PDL or pivot
                    target = ltp + self.target_atr_mult * atr_val
                    vol_ratio = volume / avg_volume if avg_volume > 0 else 1.0
                    confidence = min(0.55 + (vol_ratio - 1) * 0.05, 0.85)

                    signals.append(Signal(
                        symbol=symbol,
                        action="BUY",
                        price=ltp,
                        stop_loss=round(sl, 2),
                        target=round(target, 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"PDH break above {pdh:.2f} with {vol_ratio:.1f}× volume",
                    ))
                    self._trade_count += 1

                # PDL breakdown → SELL
                elif ltp < pdl - buffer:
                    sl = min(pdh, pivot_pp)  # resistance at PDH or pivot
                    target = ltp - self.target_atr_mult * atr_val
                    vol_ratio = volume / avg_volume if avg_volume > 0 else 1.0
                    confidence = min(0.55 + (vol_ratio - 1) * 0.05, 0.85)

                    signals.append(Signal(
                        symbol=symbol,
                        action="SELL",
                        price=ltp,
                        stop_loss=round(sl, 2),
                        target=round(max(target, 0), 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"PDL break below {pdl:.2f} with {vol_ratio:.1f}× volume",
                    ))
                    self._trade_count += 1

            except Exception as e:
                logger.warning("Level break scan error for %s: %s", symbol, e)
                continue

        return signals
