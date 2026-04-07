"""
Margin Monitor — F&O margin safety checks.

Ensures sufficient free margin before allowing new F&O positions
and alerts when margin utilisation reaches warning thresholds.
"""
from __future__ import annotations

import logging
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
DEFAULT_MARGIN_RULES = {
    "min_free_margin_pct":   0.30,  # always keep 30% of F&O capital as free margin
    "margin_call_threshold": 0.15,  # if free margin < 15% → close cheapest position
    "overnight_margin_pct":  0.50,  # before 15:00, ensure 50% free for overnight risk
}

_CACHE_KEY = "risk:margin_status"
_CACHE_TTL = 300  # 5 min


class MarginMonitor:
    """
    Tracks F&O margin utilisation and enforces safety thresholds.

    Usage:
        mm = MarginMonitor(fo_capital=200_000)
        allowed, reason = mm.check_margin(required_margin=30_000)
        status = mm.get_status()
    """

    def __init__(
        self,
        fo_capital: float = 100_000.0,
        rules: Optional[dict[str, float]] = None,
    ) -> None:
        self._fo_capital = fo_capital
        self._rules = rules or DEFAULT_MARGIN_RULES
        self._used_margin: float = 0.0
        self._cache = get_cache()

    @property
    def free_margin(self) -> float:
        return max(0.0, self._fo_capital - self._used_margin)

    @property
    def free_margin_pct(self) -> float:
        if self._fo_capital <= 0:
            return 0.0
        return self.free_margin / self._fo_capital

    @property
    def utilisation_pct(self) -> float:
        if self._fo_capital <= 0:
            return 0.0
        return self._used_margin / self._fo_capital

    def update_capital(self, fo_capital: float) -> None:
        """Update F&O capital allocation."""
        self._fo_capital = fo_capital

    def update_used_margin(self, used: float) -> None:
        """Update current margin utilisation (from broker API)."""
        self._used_margin = used

    def check_margin(
        self,
        required_margin: float,
        is_overnight: bool = False,
    ) -> tuple[bool, str]:
        """
        Check if there's enough free margin for a new F&O position.

        Args:
            required_margin: SPAN + exposure margin for the new position
            is_overnight: whether this position will be held overnight

        Returns:
            (allowed, reason)
        """
        if required_margin <= 0:
            return True, "ok"

        # After adding this position, would free margin remain above min?
        margin_after = self._fo_capital - self._used_margin - required_margin
        free_after_pct = margin_after / self._fo_capital if self._fo_capital > 0 else 0

        min_required = self._rules["min_free_margin_pct"]
        if is_overnight:
            min_required = self._rules["overnight_margin_pct"]

        if free_after_pct < min_required:
            return (
                False,
                f"Insufficient margin: free would be {free_after_pct:.1%} "
                f"(min {min_required:.0%}). Need ₹{required_margin:,.0f}, "
                f"free ₹{self.free_margin:,.0f}"
            )

        return True, "ok"

    def check_alerts(self) -> list[str]:
        """Check for margin alerts (called by position monitor)."""
        alerts: list[str] = []

        if self.free_margin_pct < self._rules["margin_call_threshold"]:
            alerts.append(
                f"MARGIN CRITICAL: free margin {self.free_margin_pct:.1%} "
                f"below {self._rules['margin_call_threshold']:.0%} — close cheapest position"
            )
        elif self.free_margin_pct < self._rules["min_free_margin_pct"]:
            alerts.append(
                f"MARGIN WARNING: free margin {self.free_margin_pct:.1%} "
                f"below minimum {self._rules['min_free_margin_pct']:.0%}"
            )

        return alerts

    def get_status(self) -> dict:
        """Return current margin status for dashboard/API."""
        return {
            "fo_capital": round(self._fo_capital, 2),
            "used_margin": round(self._used_margin, 2),
            "free_margin": round(self.free_margin, 2),
            "free_margin_pct": round(self.free_margin_pct * 100, 2),
            "utilisation_pct": round(self.utilisation_pct * 100, 2),
            "alerts": self.check_alerts(),
        }
