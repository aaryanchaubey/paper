"""
VWAP Mean Reversion Strategy.

Logic:
- Calculates VWAP from intraday price/volume data.
- BUY when price dips below VWAP by deviation_threshold_pct (mean reversion long).
- SELL when price rises above VWAP by deviation_threshold_pct (mean reversion short).
- Target = reversion back to VWAP (partial) + target_pct.
- Stop loss = further deviation by stop_loss_pct.
- Volume confirmation: current volume must be >= min_volume_ratio * avg volume.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from backend.core.constants import IST
from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class VWAPStrategy(BaseStrategy):
    name = "VWAP"
    display_name = "VWAP Mean Reversion"

    def __init__(self, params: dict | None = None) -> None:
        p = params or {}
        self.deviation_threshold_pct: float = p.get("deviation_threshold_pct", 0.5)
        self.stop_loss_pct: float = p.get("stop_loss_pct", 0.25)
        self.target_pct: float = p.get("target_pct", 0.3)
        self.max_trades_per_day: int = p.get("max_trades_per_day", 5)
        self.min_volume_ratio: float = p.get("min_volume_ratio", 1.5)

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
        # Only trade during market hours (9:30 - 15:15)
        market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
        market_close = now.replace(hour=15, minute=15, second=0, microsecond=0)
        if now < market_open or now > market_close:
            return signals

        if self._trade_count >= self.max_trades_per_day:
            return signals

        for symbol in symbols:
            sym_data = data.get(symbol, {})
            ltp = sym_data.get("ltp", 0)
            vwap = sym_data.get("vwap", 0)
            volume = sym_data.get("volume", 0)
            avg_volume = sym_data.get("avg_volume", 0)

            if ltp <= 0 or vwap <= 0:
                continue

            # Volume check
            if avg_volume > 0 and volume < avg_volume * self.min_volume_ratio:
                continue

            deviation_pct = ((ltp - vwap) / vwap) * 100

            # Mean reversion LONG: price is below VWAP by threshold
            if deviation_pct <= -self.deviation_threshold_pct:
                stop_loss = round(ltp * (1 - self.stop_loss_pct / 100), 2)
                target = round(vwap * (1 + self.target_pct / 100), 2)
                confidence = min(0.5 + abs(deviation_pct) * 0.15, 0.90)

                signals.append(Signal(
                    symbol=symbol,
                    action="BUY",
                    price=ltp,
                    stop_loss=stop_loss,
                    target=target,
                    confidence=round(confidence, 2),
                    strategy=self.name,
                    reason=(
                        f"VWAP mean reversion long: price {ltp:.2f} is "
                        f"{abs(deviation_pct):.1f}% below VWAP {vwap:.2f}"
                    ),
                ))
                self._trade_count += 1

            # Mean reversion SHORT: price is above VWAP by threshold
            elif deviation_pct >= self.deviation_threshold_pct:
                stop_loss = round(ltp * (1 + self.stop_loss_pct / 100), 2)
                target = round(vwap * (1 - self.target_pct / 100), 2)
                confidence = min(0.5 + abs(deviation_pct) * 0.15, 0.90)

                signals.append(Signal(
                    symbol=symbol,
                    action="SELL",
                    price=ltp,
                    stop_loss=stop_loss,
                    target=round(max(target, 0), 2),
                    confidence=round(confidence, 2),
                    strategy=self.name,
                    reason=(
                        f"VWAP mean reversion short: price {ltp:.2f} is "
                        f"{deviation_pct:.1f}% above VWAP {vwap:.2f}"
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
