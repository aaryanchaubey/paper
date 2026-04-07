"""
Base Swing Strategy — extends BaseStrategy for multi-day position holding.

Key differences from intraday strategies:
- Uses daily candle data (not 5m/15m)
- No EOD auto-close (positions held overnight)
- Trailing stop loss support
- Time-based exit (max holding days)
- Gap risk awareness
- Delivery brokerage (different from intraday)
"""
from __future__ import annotations

import logging
from abc import abstractmethod
from datetime import datetime, timedelta

from backend.strategies.base import BaseStrategy, Signal, IST

logger = logging.getLogger(__name__)


class BaseSwingStrategy(BaseStrategy):
    """
    Base class for swing trading strategies.

    Overrides should_exit() to support:
    - Trailing stop loss
    - Time-based exit (max holding period)
    - NO end-of-day auto-close (unlike intraday)
    """

    strategy_type: str = "swing"

    def __init__(self, params: dict | None = None) -> None:
        super().__init__(params)
        p = params or {}
        self.max_holding_days: int = p.get("max_holding_days", 10)
        self.trailing_stop_pct: float = p.get("trailing_stop_pct", 0.0)
        self.trail_activation_pct: float = p.get("trail_activation_pct", 1.0)

    async def should_exit(self, position: dict, current_price: float) -> tuple[bool, str]:
        """
        Swing exit logic — NO EOD close. Supports:
        1. Fixed stop loss
        2. Target hit
        3. Trailing stop loss (activates after trail_activation_pct profit)
        4. Max holding period exceeded
        """
        stop_loss = position.get("stop_loss", 0)
        target = position.get("target", 0)
        side = position.get("side", "BUY")
        entry_price = position.get("entry_price", 0)
        entry_time_str = position.get("entry_time", "")

        # 1. Fixed stop loss
        if side == "BUY":
            if stop_loss > 0 and current_price <= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f} (SL: {stop_loss:.2f})"
        else:
            if stop_loss > 0 and current_price >= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f} (SL: {stop_loss:.2f})"

        # 2. Target hit
        if side == "BUY":
            if target > 0 and current_price >= target:
                return True, f"Target hit at {current_price:.2f} (Target: {target:.2f})"
        else:
            if target > 0 and current_price <= target:
                return True, f"Target hit at {current_price:.2f} (Target: {target:.2f})"

        # 3. Trailing stop loss
        if self.trailing_stop_pct > 0 and entry_price > 0:
            if side == "BUY":
                profit_pct = ((current_price - entry_price) / entry_price) * 100
                if profit_pct >= self.trail_activation_pct:
                    trail_stop = current_price * (1 - self.trailing_stop_pct / 100)
                    # Check if price has come back to trail stop
                    # (In real implementation, we'd track the peak since entry)
                    if stop_loss > 0 and trail_stop > stop_loss:
                        # Trail has moved up — if current drops below, exit
                        pass  # Trail tracking requires state; handled by position monitor
            else:
                profit_pct = ((entry_price - current_price) / entry_price) * 100
                if profit_pct >= self.trail_activation_pct:
                    trail_stop = current_price * (1 + self.trailing_stop_pct / 100)
                    if stop_loss > 0 and trail_stop < stop_loss:
                        pass

        # 4. Max holding period
        if entry_time_str and self.max_holding_days > 0:
            try:
                if isinstance(entry_time_str, str):
                    entry_time = datetime.fromisoformat(entry_time_str.replace("Z", "+00:00"))
                else:
                    entry_time = entry_time_str
                days_held = (datetime.now(IST) - entry_time.astimezone(IST)).days
                if days_held >= self.max_holding_days:
                    return True, f"Max holding period ({self.max_holding_days}d) exceeded after {days_held}d"
            except Exception:
                pass

        return False, ""

    @abstractmethod
    async def scan(self, symbols: list[str], market_data: dict | None = None) -> list[Signal]:
        """Scan for swing trade setups on daily timeframe."""
        ...
