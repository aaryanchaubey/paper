"""
Swing Trend Following Strategy.

Logic:
- Uses daily EMA crossover (20/50) to identify trend direction
- ADX > 25 confirms trend strength
- Entry on pullback to 20 EMA in the direction of the trend
- RSI filter: BUY only when RSI 40-70 (not overbought), SELL when RSI 30-60
- Volume confirmation: above 20-day average
- Stop loss: below recent swing low (BUY) or above swing high (SELL)
- Target: 2x risk (risk-reward 1:2)
- Trailing stop: 3% after 2% profit activation
- Max holding: 10 trading days

Best in: Trending markets (ADX > 25)
"""
from __future__ import annotations

import logging
from datetime import datetime

from backend.strategies.base import Signal, IST
from backend.strategies.swing.base import BaseSwingStrategy

logger = logging.getLogger(__name__)


class TrendFollowingStrategy(BaseSwingStrategy):
    name = "SwingTrend"
    display_name = "Swing Trend Following"
    strategy_type = "swing"

    def __init__(self, params: dict | None = None) -> None:
        super().__init__(params)
        p = params or {}
        self.ema_fast: int = p.get("ema_fast", 20)
        self.ema_slow: int = p.get("ema_slow", 50)
        self.adx_threshold: float = p.get("adx_threshold", 25.0)
        self.rsi_buy_low: float = p.get("rsi_buy_low", 40.0)
        self.rsi_buy_high: float = p.get("rsi_buy_high", 70.0)
        self.rsi_sell_low: float = p.get("rsi_sell_low", 30.0)
        self.rsi_sell_high: float = p.get("rsi_sell_high", 60.0)
        self.pullback_threshold_pct: float = p.get("pullback_threshold_pct", 1.0)
        self.risk_reward: float = p.get("risk_reward", 2.0)
        self.min_volume_ratio: float = p.get("min_volume_ratio", 1.0)
        self.trailing_stop_pct = p.get("trailing_stop_pct", 3.0)
        self.trail_activation_pct = p.get("trail_activation_pct", 2.0)
        self.max_holding_days = p.get("max_holding_days", 10)

    async def scan(self, symbols: list[str], market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        signals: list[Signal] = []
        data = market_data or {}

        if self._trade_count >= self.max_trades_per_day:
            return signals

        for symbol in symbols:
            sym = data.get(symbol, {})
            ltp = sym.get("ltp", sym.get("close", 0))
            if ltp <= 0:
                continue

            # Need daily indicators
            ema_fast = sym.get("ema_fast", sym.get(f"ema_{self.ema_fast}", 0))
            ema_slow = sym.get("ema_slow", sym.get(f"ema_{self.ema_slow}", 0))
            adx = sym.get("adx", 0)
            rsi = sym.get("rsi", 50)
            volume = sym.get("volume", 0)
            avg_volume = sym.get("avg_volume", 1)
            atr = sym.get("atr", 0)
            prev_low = sym.get("prev_low", sym.get("low", 0))
            prev_high = sym.get("prev_high", sym.get("high", 0))

            if ema_fast <= 0 or ema_slow <= 0:
                continue

            # Volume filter
            vol_ratio = volume / avg_volume if avg_volume > 0 else 0
            if vol_ratio < self.min_volume_ratio:
                continue

            # Trend confirmation: ADX > threshold
            if adx < self.adx_threshold:
                continue

            # Uptrend: fast EMA above slow EMA
            if ema_fast > ema_slow:
                # Pullback entry: price near fast EMA (within pullback_threshold_pct)
                pullback_dist = ((ltp - ema_fast) / ema_fast) * 100
                if -self.pullback_threshold_pct <= pullback_dist <= self.pullback_threshold_pct:
                    # RSI filter
                    if self.rsi_buy_low <= rsi <= self.rsi_buy_high:
                        # Stop loss: below recent swing low or ATR-based
                        sl = prev_low if prev_low > 0 else ltp * (1 - atr / ltp * 2) if atr > 0 else ltp * 0.97
                        risk = ltp - sl
                        if risk <= 0:
                            continue
                        target = ltp + (risk * self.risk_reward)

                        confidence = 0.5
                        confidence += min((adx - 25) * 0.01, 0.15)  # ADX boost
                        confidence += min(vol_ratio * 0.05, 0.1)  # volume boost
                        confidence += 0.05 if pullback_dist < 0 else 0  # touching EMA

                        signals.append(Signal(
                            symbol=symbol,
                            action="BUY",
                            price=ltp,
                            stop_loss=round(sl, 2),
                            target=round(target, 2),
                            confidence=round(min(confidence, 0.90), 2),
                            strategy=self.name,
                            reason=(
                                f"Swing trend BUY: EMA{self.ema_fast}({ema_fast:.0f}) > "
                                f"EMA{self.ema_slow}({ema_slow:.0f}), ADX={adx:.0f}, "
                                f"RSI={rsi:.0f}, pullback={pullback_dist:+.1f}%"
                            ),
                        ))
                        self._trade_count += 1

            # Downtrend: fast EMA below slow EMA
            elif ema_fast < ema_slow:
                pullback_dist = ((ema_fast - ltp) / ema_fast) * 100
                if -self.pullback_threshold_pct <= pullback_dist <= self.pullback_threshold_pct:
                    if self.rsi_sell_low <= rsi <= self.rsi_sell_high:
                        sl = prev_high if prev_high > 0 else ltp * (1 + atr / ltp * 2) if atr > 0 else ltp * 1.03
                        risk = sl - ltp
                        if risk <= 0:
                            continue
                        target = ltp - (risk * self.risk_reward)

                        confidence = 0.5
                        confidence += min((adx - 25) * 0.01, 0.15)
                        confidence += min(vol_ratio * 0.05, 0.1)

                        signals.append(Signal(
                            symbol=symbol,
                            action="SELL",
                            price=ltp,
                            stop_loss=round(sl, 2),
                            target=round(max(target, 0), 2),
                            confidence=round(min(confidence, 0.90), 2),
                            strategy=self.name,
                            reason=(
                                f"Swing trend SELL: EMA{self.ema_fast}({ema_fast:.0f}) < "
                                f"EMA{self.ema_slow}({ema_slow:.0f}), ADX={adx:.0f}, RSI={rsi:.0f}"
                            ),
                        ))
                        self._trade_count += 1

        return signals
