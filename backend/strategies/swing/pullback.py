"""
Swing Pullback Strategy.

Logic:
- Identify stocks in a strong uptrend (price > 200 EMA, above 50 EMA)
- Wait for a pullback to key support level (20 EMA or Fibonacci 38.2%-61.8%)
- Enter when pullback shows signs of reversal (bullish candle pattern or RSI bounce)
- Confirm with volume drying up on pullback and returning on reversal
- Stop loss: below the pullback low
- Target: previous swing high or 1.5x risk

Best in: Strong trending stocks that temporarily pull back
Avoid in: Range-bound or volatile markets (ADX < 20)
"""
from __future__ import annotations

import logging
from backend.strategies.base import Signal, IST
from backend.strategies.swing.base import BaseSwingStrategy

logger = logging.getLogger(__name__)


class PullbackStrategy(BaseSwingStrategy):
    name = "SwingPullback"
    display_name = "Swing Pullback Entry"
    strategy_type = "swing"

    def __init__(self, params: dict | None = None) -> None:
        super().__init__(params)
        p = params or {}
        self.trend_ema: int = p.get("trend_ema", 200)
        self.support_ema: int = p.get("support_ema", 20)
        self.mid_ema: int = p.get("mid_ema", 50)
        self.rsi_bounce_low: float = p.get("rsi_bounce_low", 35.0)
        self.rsi_bounce_high: float = p.get("rsi_bounce_high", 55.0)
        self.min_pullback_pct: float = p.get("min_pullback_pct", 2.0)
        self.max_pullback_pct: float = p.get("max_pullback_pct", 8.0)
        self.risk_reward: float = p.get("risk_reward", 1.5)
        self.trailing_stop_pct = p.get("trailing_stop_pct", 2.5)
        self.trail_activation_pct = p.get("trail_activation_pct", 1.5)
        self.max_holding_days = p.get("max_holding_days", 7)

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

            ema_trend = sym.get(f"ema_{self.trend_ema}", sym.get("ema_200", 0))
            ema_support = sym.get(f"ema_{self.support_ema}", sym.get("ema_20", 0))
            ema_mid = sym.get(f"ema_{self.mid_ema}", sym.get("ema_50", 0))
            rsi = sym.get("rsi", 50)
            recent_high = sym.get("high_20d", sym.get("high", 0))
            recent_low = sym.get("low_5d", sym.get("low", 0))
            atr = sym.get("atr", 0)
            volume = sym.get("volume", 0)
            avg_volume = sym.get("avg_volume", 1)

            if ema_trend <= 0 or ema_support <= 0:
                continue

            # Uptrend confirmation: price above 200 EMA
            if ltp <= ema_trend:
                continue

            # Price above 50 EMA (longer-term trend intact)
            if ema_mid > 0 and ltp <= ema_mid * 0.98:
                continue

            # Pullback measurement: how far from recent high
            if recent_high <= 0:
                continue
            pullback_pct = ((recent_high - ltp) / recent_high) * 100

            # Pullback must be in the sweet spot
            if pullback_pct < self.min_pullback_pct or pullback_pct > self.max_pullback_pct:
                continue

            # Price near or touching support EMA (within 1%)
            support_dist_pct = ((ltp - ema_support) / ema_support) * 100
            if support_dist_pct > 2.0 or support_dist_pct < -1.0:
                continue

            # RSI showing bounce (not deeply oversold, starting to turn)
            if not (self.rsi_bounce_low <= rsi <= self.rsi_bounce_high):
                continue

            # Volume drying up on pullback (below average = sellers exhausted)
            vol_ratio = volume / avg_volume if avg_volume > 0 else 1
            low_vol_pullback = vol_ratio < 1.2  # volume below average = good for pullback entry

            # Stop loss: below recent pullback low or ATR-based
            sl = recent_low if recent_low > 0 else ltp - (atr * 2 if atr > 0 else ltp * 0.03)
            risk = ltp - sl
            if risk <= 0:
                continue

            target = ltp + (risk * self.risk_reward)

            # Confidence
            confidence = 0.55
            if support_dist_pct <= 0.5:
                confidence += 0.1  # right at EMA support
            if low_vol_pullback:
                confidence += 0.05  # volume confirmation
            if 3.0 <= pullback_pct <= 5.0:
                confidence += 0.05  # ideal pullback depth (Fibonacci zone)
            confidence = min(confidence, 0.85)

            signals.append(Signal(
                symbol=symbol,
                action="BUY",
                price=ltp,
                stop_loss=round(sl, 2),
                target=round(target, 2),
                confidence=round(confidence, 2),
                strategy=self.name,
                reason=(
                    f"Swing pullback: {pullback_pct:.1f}% from high, "
                    f"at EMA{self.support_ema} support ({support_dist_pct:+.1f}%), "
                    f"RSI={rsi:.0f}, vol_ratio={vol_ratio:.1f}x"
                ),
            ))
            self._trade_count += 1

        return signals
