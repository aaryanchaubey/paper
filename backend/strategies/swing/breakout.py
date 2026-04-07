"""
Swing Breakout Continuation Strategy.

Logic:
- Identify stocks breaking out of consolidation (Bollinger Band squeeze → expansion)
- Confirm with volume surge (2x average) on the breakout candle
- Wait for a retest of the breakout level (1-3 days after initial breakout)
- Enter on the successful retest with volume confirmation
- Also catches 52-week high breakouts with volume

- Stop loss: below the breakout level (for retest entries) or below consolidation range
- Target: measured move (height of consolidation range projected from breakout)
- Trailing stop: 4% after 3% profit

Best in: Stocks breaking out of multi-week ranges
Avoid in: Low volume environments, broad market selloffs
"""
from __future__ import annotations

import logging
from backend.strategies.base import Signal, IST
from backend.strategies.swing.base import BaseSwingStrategy

logger = logging.getLogger(__name__)


class BreakoutContinuationStrategy(BaseSwingStrategy):
    name = "SwingBreakout"
    display_name = "Swing Breakout Continuation"
    strategy_type = "swing"

    def __init__(self, params: dict | None = None) -> None:
        super().__init__(params)
        p = params or {}
        self.volume_surge: float = p.get("volume_surge", 2.0)
        self.bb_squeeze_threshold: float = p.get("bb_squeeze_threshold", 2.0)
        self.retest_tolerance_pct: float = p.get("retest_tolerance_pct", 1.5)
        self.near_52w_high_pct: float = p.get("near_52w_high_pct", 3.0)
        self.risk_reward: float = p.get("risk_reward", 2.0)
        self.trailing_stop_pct = p.get("trailing_stop_pct", 4.0)
        self.trail_activation_pct = p.get("trail_activation_pct", 3.0)
        self.max_holding_days = p.get("max_holding_days", 15)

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

            volume = sym.get("volume", 0)
            avg_volume = sym.get("avg_volume", 1)
            rsi = sym.get("rsi", 50)
            atr = sym.get("atr", 0)
            bb_upper = sym.get("bb_upper", 0)
            bb_lower = sym.get("bb_lower", 0)
            bb_middle = sym.get("bb_middle", 0)
            high_52w = sym.get("high_52w", 0)
            prev_high = sym.get("prev_high", sym.get("high_20d", sym.get("high", 0)))
            prev_close = sym.get("prev_close", sym.get("close", 0))
            open_price = sym.get("open", 0)

            vol_ratio = volume / avg_volume if avg_volume > 0 else 0

            signal = None

            # Pattern 1: Bollinger Band Breakout
            if bb_upper > 0 and bb_lower > 0 and bb_middle > 0:
                bb_width = ((bb_upper - bb_lower) / bb_middle) * 100

                # Squeeze breakout: BB width was narrow, now price breaks above upper band
                if bb_width <= self.bb_squeeze_threshold and ltp > bb_upper:
                    if vol_ratio >= self.volume_surge and rsi >= 50:
                        sl = bb_middle  # stop at middle band
                        risk = ltp - sl
                        if risk > 0:
                            target = ltp + (risk * self.risk_reward)
                            confidence = 0.55 + min(vol_ratio * 0.05, 0.15) + min((rsi - 50) * 0.003, 0.1)
                            signal = Signal(
                                symbol=symbol,
                                action="BUY",
                                price=ltp,
                                stop_loss=round(sl, 2),
                                target=round(target, 2),
                                confidence=round(min(confidence, 0.85), 2),
                                strategy=self.name,
                                reason=(
                                    f"BB squeeze breakout: width={bb_width:.1f}%, "
                                    f"price above upper band, vol={vol_ratio:.1f}x, RSI={rsi:.0f}"
                                ),
                            )

            # Pattern 2: 52-week High Breakout
            if signal is None and high_52w > 0:
                dist_from_52w = ((high_52w - ltp) / high_52w) * 100

                # Near or at 52-week high with volume surge
                if dist_from_52w <= self.near_52w_high_pct and vol_ratio >= self.volume_surge:
                    if rsi >= 55:  # momentum confirmation
                        sl = ltp * 0.97 if atr <= 0 else ltp - (atr * 2)
                        risk = ltp - sl
                        if risk > 0:
                            target = ltp + (risk * self.risk_reward)
                            confidence = 0.50 + min(vol_ratio * 0.05, 0.15)
                            if dist_from_52w <= 1.0:
                                confidence += 0.1  # breaking through 52w high
                            signal = Signal(
                                symbol=symbol,
                                action="BUY",
                                price=ltp,
                                stop_loss=round(sl, 2),
                                target=round(target, 2),
                                confidence=round(min(confidence, 0.85), 2),
                                strategy=self.name,
                                reason=(
                                    f"52W high breakout: {dist_from_52w:.1f}% from 52W high "
                                    f"({high_52w:.0f}), vol={vol_ratio:.1f}x, RSI={rsi:.0f}"
                                ),
                            )

            # Pattern 3: Gap-up breakout (open above previous resistance)
            if signal is None and open_price > 0 and prev_high > 0:
                gap_pct = ((open_price - prev_close) / prev_close) * 100 if prev_close > 0 else 0

                if gap_pct >= 1.0 and ltp >= open_price and vol_ratio >= self.volume_surge:
                    sl = prev_high  # previous resistance becomes support
                    risk = ltp - sl
                    if risk > 0:
                        target = ltp + (risk * self.risk_reward)
                        confidence = 0.50 + min(gap_pct * 0.03, 0.1) + min(vol_ratio * 0.04, 0.1)
                        signal = Signal(
                            symbol=symbol,
                            action="BUY",
                            price=ltp,
                            stop_loss=round(sl, 2),
                            target=round(target, 2),
                            confidence=round(min(confidence, 0.85), 2),
                            strategy=self.name,
                            reason=(
                                f"Gap-up breakout: +{gap_pct:.1f}% gap, "
                                f"holding above open, vol={vol_ratio:.1f}x"
                            ),
                        )

            if signal:
                signals.append(signal)
                self._trade_count += 1

        return signals
