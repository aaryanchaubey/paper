"""
Circuit Breaker — 3-level real-time daily loss monitor.

Monitors portfolio P&L against escalating thresholds and restricts
trading activity accordingly.  Called on every position update
(1-minute monitor job during market hours).

State transitions (one-way within a day):
    NORMAL → DEFENSIVE → MONITOR_ONLY → HALTED

Reset: automatic at start of each trading day.
"""
from __future__ import annotations

import enum
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# IST helper
# ---------------------------------------------------------------------------
_IST = timezone(timedelta(hours=5, minutes=30))


def _today_ist() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Circuit State
# ---------------------------------------------------------------------------
class CircuitState(str, enum.Enum):
    """Trading restriction levels."""
    NORMAL       = "NORMAL"         # Full trading allowed
    DEFENSIVE    = "DEFENSIVE"      # Reduced aggression (VWAP only, size ×0.5)
    MONITOR_ONLY = "MONITOR_ONLY"   # No new entries; manage existing only
    HALTED       = "HALTED"         # Close all positions; stop for day

    @property
    def allows_new_entries(self) -> bool:
        return self in (CircuitState.NORMAL, CircuitState.DEFENSIVE)

    @property
    def size_multiplier(self) -> float:
        """Position size multiplier for the current state."""
        if self == CircuitState.DEFENSIVE:
            return 0.5
        if self == CircuitState.NORMAL:
            return 1.0
        return 0.0  # MONITOR / HALTED → no new positions


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------
DEFAULT_THRESHOLDS = {
    "defensive": 0.0015,   # 0.15% of capital → reduce aggression
    "monitor":   0.0020,   # 0.20% → no new entries
    "halt":      0.0025,   # 0.25% → close all, stop for day
}

_CACHE_KEY = "risk:circuit_breaker:state"
_CACHE_TTL = 86400  # 24 hours (reset naturally on new day)


class CircuitBreaker:
    """
    Real-time daily loss circuit breaker with 3 escalating levels.

    Usage:
        cb = CircuitBreaker(capital=1_000_000)
        state = await cb.check(daily_loss=-1200)
        if not state.allows_new_entries:
            reject_signal("circuit breaker active")
    """

    def __init__(
        self,
        capital: float = 100_000.0,
        thresholds: Optional[dict[str, float]] = None,
    ) -> None:
        self._capital = capital
        self._thresholds = thresholds or DEFAULT_THRESHOLDS
        self._cache = get_cache()
        self._state = CircuitState.NORMAL
        self._state_date: str = ""
        self._daily_loss: float = 0.0

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def daily_loss_pct(self) -> float:
        if self._capital <= 0:
            return 0.0
        return abs(self._daily_loss) / self._capital

    def update_capital(self, capital: float) -> None:
        """Update the capital base (called at start of day)."""
        self._capital = capital

    async def check(self, daily_loss: float) -> CircuitState:
        """
        Evaluate daily P&L against thresholds and return current state.

        Args:
            daily_loss: Today's realised + unrealised P&L (negative = loss).

        Returns:
            Current CircuitState after evaluation.
        """
        # Reset on new day
        today = _today_ist()
        if today != self._state_date:
            self._state = CircuitState.NORMAL
            self._state_date = today
            self._daily_loss = 0.0

        self._daily_loss = daily_loss
        loss_pct = abs(daily_loss) / self._capital if self._capital > 0 else 0.0

        # One-way escalation: never go back within same day
        new_state = self._state

        if loss_pct >= self._thresholds["halt"]:
            new_state = CircuitState.HALTED
        elif loss_pct >= self._thresholds["monitor"]:
            if self._state not in (CircuitState.HALTED,):
                new_state = CircuitState.MONITOR_ONLY
        elif loss_pct >= self._thresholds["defensive"]:
            if self._state == CircuitState.NORMAL:
                new_state = CircuitState.DEFENSIVE

        if new_state != self._state:
            logger.warning(
                "Circuit breaker: %s → %s (loss %.4f%% of capital ₹%.0f)",
                self._state.value, new_state.value,
                loss_pct * 100, self._capital,
            )
            self._state = new_state
            await self._persist_state()

        return self._state

    async def force_reset(self) -> None:
        """Force reset to NORMAL (for testing or manual override)."""
        self._state = CircuitState.NORMAL
        self._daily_loss = 0.0
        self._state_date = _today_ist()
        await self._persist_state()
        logger.info("Circuit breaker force reset to NORMAL")

    async def get_status(self) -> dict:
        """Return current status for WebSocket broadcast / API."""
        return {
            "circuit_state": self._state.value,
            "daily_loss": round(self._daily_loss, 2),
            "daily_loss_pct": round(self.daily_loss_pct * 100, 4),
            "capital": round(self._capital, 2),
            "allows_new_entries": self._state.allows_new_entries,
            "size_multiplier": self._state.size_multiplier,
            "thresholds": {
                k: round(v * 100, 4)
                for k, v in self._thresholds.items()
            },
        }

    async def _persist_state(self) -> None:
        """Cache current state for WebSocket consumers and API."""
        await self._cache.set(_CACHE_KEY, await self.get_status(), ttl=_CACHE_TTL)
