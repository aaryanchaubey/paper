"""
Risk Manager — every trade MUST pass through here before execution.

Rules:
1. Daily loss circuit breaker (max_daily_loss_pct)
2. Max concurrent positions (max_positions)
3. Max capital per trade (max_capital_per_trade_pct)
4. Position sizing based on risk % per trade
5. Minimum signal confidence filter
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta

from backend.strategies.base import Signal

logger = logging.getLogger(__name__)

from backend.core.constants import IST


@dataclass
class RiskResult:
    approved: bool
    reason: str
    quantity: int = 0


@dataclass
class RiskManager:
    """Validates signals against risk rules before allowing execution."""

    max_daily_loss_pct: float = 0.5
    max_positions: int = 3
    max_capital_per_trade_pct: float = 20.0
    risk_per_trade_pct: float = 1.0
    min_signal_confidence: float = 0.60

    # State — reset daily
    daily_pnl: float = 0.0
    current_positions: int = 0
    capital: float = 10_000.0
    initial_capital: float = 10_000.0
    _last_reset_date: str = field(default="", repr=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def reset_daily(self) -> None:
        """Reset daily P&L tracking. Called at start of each trading day."""
        today = datetime.now(IST).strftime("%Y-%m-%d")
        if today != self._last_reset_date:
            self.daily_pnl = 0.0
            self._last_reset_date = today
            logger.info("RiskManager daily reset for %s", today)

    def update_pnl(self, pnl: float) -> None:
        """Update running daily P&L after a trade closes."""
        self.daily_pnl += pnl

    def update_positions(self, count: int) -> None:
        """Set current open position count."""
        self.current_positions = count

    def update_capital(self, capital: float) -> None:
        """Update available capital."""
        self.capital = capital

    def validate_signal(self, signal: Signal) -> RiskResult:
        """
        Validate a trade signal against all risk rules.

        Returns RiskResult with approved=True and calculated quantity,
        or approved=False with the rejection reason.
        """
        self.reset_daily()

        # Rule 5: Minimum signal confidence
        if signal.confidence < self.min_signal_confidence:
            return RiskResult(
                approved=False,
                reason=(
                    f"Signal confidence {signal.confidence:.2f} below "
                    f"minimum {self.min_signal_confidence:.2f}"
                ),
            )

        # Rule 1: Daily loss circuit breaker
        max_loss = self.initial_capital * (self.max_daily_loss_pct / 100)
        if self.daily_pnl < 0 and abs(self.daily_pnl) >= max_loss:
            return RiskResult(
                approved=False,
                reason=(
                    f"Daily loss circuit breaker: loss {abs(self.daily_pnl):.2f} "
                    f"exceeds limit {max_loss:.2f} ({self.max_daily_loss_pct}%)"
                ),
            )

        # Rule 2: Max concurrent positions
        if self.current_positions >= self.max_positions:
            return RiskResult(
                approved=False,
                reason=(
                    f"Max positions reached: {self.current_positions}/{self.max_positions}"
                ),
            )

        # Rule 3: Max capital per trade
        max_trade_capital = self.capital * (self.max_capital_per_trade_pct / 100)

        # Rule 4: Position sizing based on risk per trade
        if signal.quantity > 0:
            quantity = signal.quantity
        else:
            quantity = self._calculate_quantity(
                signal.price, signal.stop_loss, max_trade_capital
            )

        if quantity <= 0:
            return RiskResult(
                approved=False,
                reason="Calculated quantity is 0 — insufficient capital or invalid stop loss",
            )

        # Verify trade value doesn't exceed max capital per trade
        trade_value = signal.price * quantity
        if trade_value > max_trade_capital:
            # Scale down quantity
            quantity = int(max_trade_capital / signal.price)
            if quantity <= 0:
                return RiskResult(
                    approved=False,
                    reason=(
                        f"Trade value {trade_value:.2f} exceeds max "
                        f"{max_trade_capital:.2f} ({self.max_capital_per_trade_pct}%)"
                    ),
                )

        # Verify we have enough capital
        if signal.price * quantity > self.capital:
            quantity = int(self.capital / signal.price)
            if quantity <= 0:
                return RiskResult(
                    approved=False,
                    reason=f"Insufficient capital: {self.capital:.2f}",
                )

        return RiskResult(
            approved=True,
            reason="All risk checks passed",
            quantity=quantity,
        )

    def _calculate_quantity(
        self, entry_price: float, stop_loss: float | None, max_trade_capital: float
    ) -> int:
        """
        Calculate position size based on risk per trade.

        quantity = risk_amount / risk_per_share
        risk_per_share = abs(entry_price - stop_loss)
        """
        risk_amount = self.capital * (self.risk_per_trade_pct / 100)

        if stop_loss and stop_loss > 0:
            risk_per_share = abs(entry_price - stop_loss)
            if risk_per_share > 0:
                quantity = int(risk_amount / risk_per_share)
            else:
                quantity = int(max_trade_capital / entry_price) if entry_price > 0 else 0
        else:
            # No stop loss: use max capital per trade as limit
            quantity = int(max_trade_capital / entry_price) if entry_price > 0 else 0

        return quantity
