"""
Bollinger Squeeze Strategy.

Signal: Bollinger Band width contracts to a low point (squeeze), then
price breaks out of the narrow range — predicts big moves.

Entry: Band width percentile drops below 20% of its 50-bar range,
then price breaks above upper band (BUY) or below lower band (SELL).

Window: All day (9:30–15:15 IST)
SL: Middle band (SMA)
Target: 2× ATR from entry
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.data.indicators import TechnicalIndicators
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class BollingerSqueezeStrategy(BaseStrategy):
    name = "bollinger_squeeze"
    display_name = "Bollinger Squeeze"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.bb_period: int = p.get("bb_period", 20)
        self.bb_std: float = p.get("bb_std_dev", 2.0)
        self.squeeze_percentile: float = p.get("squeeze_percentile", 20.0)
        self.squeeze_lookback: int = p.get("squeeze_lookback", 50)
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

        market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
        market_close = now.replace(hour=15, minute=15, second=0, microsecond=0)
        if now < market_open or now > market_close:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        data = market_data or {}

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            candles = sym_data.get("candles_15m", [])
            ltp = sym_data.get("ltp", 0)

            if not candles or len(candles) < self.squeeze_lookback or ltp <= 0:
                continue

            try:
                import pandas as pd
                df = pd.DataFrame(candles)
                df.columns = [c.lower() for c in df.columns]

                bb = TechnicalIndicators.bollinger_bands(
                    df["close"], period=self.bb_period, std_dev=self.bb_std
                )
                upper = bb["upper"]
                lower = bb["lower"]
                middle = bb["middle"]

                if upper.empty or pd.isna(upper.iloc[-1]):
                    continue

                # Band width series
                band_width = upper - lower
                bw_clean = band_width.dropna()
                if len(bw_clean) < self.squeeze_lookback:
                    continue

                # Current band width percentile over lookback
                recent_bw = bw_clean.iloc[-self.squeeze_lookback:]
                current_bw = float(bw_clean.iloc[-1])
                percentile = float((recent_bw < current_bw).sum() / len(recent_bw) * 100)

                # Check for squeeze (low percentile = tight bands)
                if percentile > self.squeeze_percentile:
                    continue  # bands not squeezed

                upper_val = float(upper.iloc[-1])
                lower_val = float(lower.iloc[-1])
                middle_val = float(middle.iloc[-1])

                atr = TechnicalIndicators.atr_series(df)
                atr_val = float(atr.iloc[-1]) if not atr.empty and not pd.isna(atr.iloc[-1]) else 0
                if atr_val <= 0:
                    continue

                # Breakout above upper band → BUY
                if ltp > upper_val:
                    target = ltp + self.target_atr_mult * atr_val
                    confidence = min(0.60 + (1 - percentile / 100) * 0.2, 0.85)

                    signals.append(Signal(
                        symbol=symbol,
                        action="BUY",
                        price=ltp,
                        stop_loss=round(middle_val, 2),
                        target=round(target, 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"Bollinger squeeze breakout up (width percentile {percentile:.0f}%)",
                    ))
                    self._trade_count += 1

                # Breakdown below lower band → SELL
                elif ltp < lower_val:
                    target = ltp - self.target_atr_mult * atr_val
                    confidence = min(0.60 + (1 - percentile / 100) * 0.2, 0.85)

                    signals.append(Signal(
                        symbol=symbol,
                        action="SELL",
                        price=ltp,
                        stop_loss=round(middle_val, 2),
                        target=round(max(target, 0), 2),
                        confidence=round(confidence, 2),
                        strategy=self.name,
                        reason=f"Bollinger squeeze breakdown (width percentile {percentile:.0f}%)",
                    ))
                    self._trade_count += 1

            except Exception as e:
                logger.warning("Bollinger squeeze scan error for %s: %s", symbol, e)
                continue

        return signals
