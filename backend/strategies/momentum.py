"""
Gap & Go Momentum Strategy.

Logic:
- Identify stocks gapping up/down at open with high volume.
- BUY when RSI > entry threshold and volume surge confirms momentum.
- Exit when RSI hits overbought (exit threshold) or stop loss is hit.
- Target based on target_pct from entry.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class MomentumStrategy(BaseStrategy):
    name = "Momentum"
    display_name = "Gap & Go Momentum"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.rsi_entry_threshold: float = p.get("rsi_entry_threshold", 60)
        self.rsi_exit_threshold: float = p.get("rsi_exit_threshold", 75)
        self.volume_surge_multiplier: float = p.get("volume_surge_multiplier", 2.0)
        self.stop_loss_pct: float = p.get("stop_loss_pct", 0.4)
        self.target_pct: float = p.get("target_pct", 0.8)
        self.max_trades_per_day: int = p.get("max_trades_per_day", 4)
        self.lookback_periods: int = p.get("lookback_periods", 14)
        self.min_gap_pct: float = p.get("min_gap_pct", 0.5)

        self._trade_count: int = 0
        self._last_reset_date: str = ""

    def _reset_if_new_day(self) -> None:
        today = datetime.now(IST).strftime("%Y-%m-%d")
        if today != self._last_reset_date:
            self._trade_count = 0
            self._last_reset_date = today

    async def scan(self, symbols: list[str], market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        signals: list[Signal] = []
        data = market_data or {}

        now = datetime.now(IST)
        market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
        # Momentum works best in early session
        window_end = now.replace(hour=11, minute=0, second=0, microsecond=0)
        if now < market_open or now > window_end:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            ltp = sym_data.get("ltp", 0)
            prev_close = sym_data.get("prev_close", sym_data.get("close", 0))
            volume = sym_data.get("volume", 0)
            avg_volume = sym_data.get("avg_volume", 0)
            rsi = sym_data.get("rsi", 0)
            open_price = sym_data.get("open", 0)

            if ltp <= 0 or prev_close <= 0:
                continue

            # Calculate gap
            gap_pct = ((open_price - prev_close) / prev_close) * 100 if open_price > 0 else 0

            # Volume surge check
            volume_ok = avg_volume <= 0 or volume >= avg_volume * self.volume_surge_multiplier

            # Gap up + momentum BUY
            if (
                gap_pct >= self.min_gap_pct
                and rsi >= self.rsi_entry_threshold
                and rsi < self.rsi_exit_threshold
                and volume_ok
                and ltp > open_price  # price continuing upward
            ):
                stop_loss = round(ltp * (1 - self.stop_loss_pct / 100), 2)
                target = round(ltp * (1 + self.target_pct / 100), 2)
                confidence = min(0.5 + (gap_pct * 0.05) + ((rsi - 50) * 0.005), 0.90)

                signals.append(Signal(
                    symbol=symbol,
                    action="BUY",
                    price=ltp,
                    stop_loss=stop_loss,
                    target=target,
                    confidence=round(confidence, 2),
                    strategy=self.name,
                    reason=(
                        f"Gap & Go: {gap_pct:.1f}% gap up, RSI={rsi:.0f}, "
                        f"volume surge {volume / avg_volume:.1f}x"
                        if avg_volume > 0 else
                        f"Gap & Go: {gap_pct:.1f}% gap up, RSI={rsi:.0f}"
                    ),
                ))
                self._trade_count += 1

            # Gap down + momentum SELL
            elif (
                gap_pct <= -self.min_gap_pct
                and rsi <= (100 - self.rsi_entry_threshold)
                and volume_ok
                and ltp < open_price
            ):
                stop_loss = round(ltp * (1 + self.stop_loss_pct / 100), 2)
                target = round(ltp * (1 - self.target_pct / 100), 2)
                confidence = min(0.5 + (abs(gap_pct) * 0.05) + ((50 - rsi) * 0.005), 0.90)

                signals.append(Signal(
                    symbol=symbol,
                    action="SELL",
                    price=ltp,
                    stop_loss=stop_loss,
                    target=round(max(target, 0), 2),
                    confidence=round(confidence, 2),
                    strategy=self.name,
                    reason=(
                        f"Gap & Go short: {gap_pct:.1f}% gap down, RSI={rsi:.0f}, "
                        f"volume surge {volume / avg_volume:.1f}x"
                        if avg_volume > 0 else
                        f"Gap & Go short: {gap_pct:.1f}% gap down, RSI={rsi:.0f}"
                    ),
                ))
                self._trade_count += 1

        return signals

    async def should_exit(self, position: dict, current_price: float) -> tuple[bool, str]:
        stop_loss = position.get("stop_loss", 0)
        target = position.get("target", 0)
        side = position.get("side", "BUY")

        if side == "BUY":
            if stop_loss > 0 and current_price <= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f}"
            if target > 0 and current_price >= target:
                return True, f"Target hit at {current_price:.2f}"
        else:
            if stop_loss > 0 and current_price >= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f}"
            if target > 0 and current_price <= target:
                return True, f"Target hit at {current_price:.2f}"

        # EOD auto-exit
        now = datetime.now(IST)
        eod = now.replace(hour=15, minute=15, second=0, microsecond=0)
        if now >= eod:
            return True, f"EOD auto-exit at {current_price:.2f}"

        return False, ""
