"""
Opening Range Breakout (ORB) Strategy.

Logic:
- First 15-minute candle (9:15 - 9:30 IST) defines the range.
- BUY when price breaks above range_high with volume > 1.5x average.
- SELL when price breaks below range_low with volume confirmation.
- Target = entry + (range_size * target_multiplier).
- Stop loss = opposite end of range.
- Only valid after 9:30 AM IST.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class ORBStrategy(BaseStrategy):
    name = "ORB"
    display_name = "Opening Range Breakout"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.timeframe_minutes: int = p.get("range_minutes", 15)
        self.target_multiplier: float = p.get("target_multiplier", 2.0)
        self.min_range_pct: float = p.get("min_range_pct", 0.3)
        self.max_range_pct: float = p.get("max_range_pct", 2.0)
        self.volume_multiplier: float = p.get("volume_multiplier", 1.5)
        self.breakout_buffer_pct: float = p.get("breakout_buffer_pct", 0.1)
        self.entry_window_end: str = p.get("entry_window_end", "10:15")
        self.max_trades_per_day: int = p.get("max_trades_per_day", 3)

        # Per-symbol state for the day
        self._ranges: dict[str, dict] = {}  # symbol -> {high, low, avg_volume}
        self._trade_count: int = 0
        self._last_reset_date: str = ""

    def _reset_if_new_day(self) -> None:
        today = datetime.now(IST).strftime("%Y-%m-%d")
        if today != self._last_reset_date:
            self._ranges.clear()
            self._trade_count = 0
            self._last_reset_date = today

    def set_opening_range(
        self, symbol: str, high: float, low: float, avg_volume: float = 0
    ) -> None:
        """Set the opening range for a symbol (called after the first candle closes)."""
        self._ranges[symbol] = {
            "high": high,
            "low": low,
            "avg_volume": avg_volume,
        }

    async def scan(self, symbols: list[str], market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        now = datetime.now(IST)
        signals: list[Signal] = []

        # Only scan after 9:30 IST
        market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
        if now < market_open:
            return signals

        # Parse entry window end
        parts = self.entry_window_end.split(":")
        window_end = now.replace(
            hour=int(parts[0]), minute=int(parts[1]), second=0, microsecond=0
        )
        if now > window_end:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        data = market_data or {}

        for symbol in symbols:
            rng = self._ranges.get(symbol)
            if rng is None:
                # Try to build range from market_data
                sym_data = data.get(symbol, {})
                if "opening_range_high" in sym_data and "opening_range_low" in sym_data:
                    rng = {
                        "high": sym_data["opening_range_high"],
                        "low": sym_data["opening_range_low"],
                        "avg_volume": sym_data.get("avg_volume", 0),
                    }
                    self._ranges[symbol] = rng
                else:
                    continue

            range_high = rng["high"]
            range_low = rng["low"]
            range_size = range_high - range_low
            avg_volume = rng.get("avg_volume", 0)

            if range_size <= 0:
                continue

            # Range size filter
            mid = (range_high + range_low) / 2
            range_pct = (range_size / mid) * 100
            if range_pct < self.min_range_pct or range_pct > self.max_range_pct:
                continue

            sym_data = data.get(symbol, {})
            ltp = sym_data.get("ltp", 0)
            volume = sym_data.get("volume", 0)

            if ltp <= 0:
                continue

            # Volume confirmation
            volume_ok = avg_volume <= 0 or volume >= avg_volume * self.volume_multiplier

            buffer = range_size * (self.breakout_buffer_pct / 100)

            # Bullish breakout
            if ltp > range_high + buffer and volume_ok:
                target = ltp + (range_size * self.target_multiplier)
                confidence = min(0.5 + (range_pct / 10), 0.95)
                if avg_volume > 0 and volume > 0:
                    vol_ratio = volume / avg_volume
                    confidence = min(confidence + (vol_ratio - 1) * 0.1, 0.95)

                signals.append(Signal(
                    symbol=symbol,
                    action="BUY",
                    price=ltp,
                    stop_loss=range_low,
                    target=round(target, 2),
                    confidence=round(confidence, 2),
                    strategy=self.name,
                    reason=(
                        f"ORB breakout above {range_high:.2f} "
                        f"(range: {range_low:.2f}-{range_high:.2f}, "
                        f"size: {range_pct:.1f}%)"
                    ),
                ))
                self._trade_count += 1

            # Bearish breakdown
            elif ltp < range_low - buffer and volume_ok:
                target = ltp - (range_size * self.target_multiplier)
                confidence = min(0.5 + (range_pct / 10), 0.95)
                if avg_volume > 0 and volume > 0:
                    vol_ratio = volume / avg_volume
                    confidence = min(confidence + (vol_ratio - 1) * 0.1, 0.95)

                signals.append(Signal(
                    symbol=symbol,
                    action="SELL",
                    price=ltp,
                    stop_loss=range_high,
                    target=round(max(target, 0), 2),
                    confidence=round(confidence, 2),
                    strategy=self.name,
                    reason=(
                        f"ORB breakdown below {range_low:.2f} "
                        f"(range: {range_low:.2f}-{range_high:.2f}, "
                        f"size: {range_pct:.1f}%)"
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
                return True, f"Stop loss hit at {current_price:.2f} (SL: {stop_loss:.2f})"
            if target > 0 and current_price >= target:
                return True, f"Target hit at {current_price:.2f} (Target: {target:.2f})"
        else:
            if stop_loss > 0 and current_price >= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f} (SL: {stop_loss:.2f})"
            if target > 0 and current_price <= target:
                return True, f"Target hit at {current_price:.2f} (Target: {target:.2f})"

        # EOD exit — close all positions by 15:15 IST
        now = datetime.now(IST)
        eod = now.replace(hour=15, minute=15, second=0, microsecond=0)
        if now >= eod:
            return True, f"EOD auto-exit at {current_price:.2f}"

        return False, ""
