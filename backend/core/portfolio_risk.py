"""
Portfolio Risk Gate — 7-step signal validation before order execution.

Every strategy signal flows through validate_signal() which checks:
1. Confidence threshold
2. Circuit breaker state
3. Max positions
4. Sector concentration
5. Correlation risk
6. Margin availability (F&O)
7. Single-stock exposure

If all pass, quantity is computed via Kelly-inspired position sizing.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from backend.core.circuit_breaker import CircuitBreaker, CircuitState
from backend.core.sector_mapper import (
    check_sector_concentration,
    check_single_stock_exposure,
)
from backend.core.correlation_engine import CorrelationEngine
from backend.core.margin_monitor import MarginMonitor
from backend.core.position_sizer import compute_position_size

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Risk settings (defaults)
# ---------------------------------------------------------------------------
DEFAULT_RISK_SETTINGS: dict[str, object] = {
    "min_signal_confidence": 0.55,
    "max_positions_intraday": 5,
    "max_positions_swing": 8,
    "max_positions_fo": 4,
    "max_single_stock_pct": 0.15,
    "max_sector_pct": 0.40,
    "max_correlation": 0.80,
    "intraday_daily_loss_pct": 0.0025,
    "swing_weekly_loss_pct": 0.020,
    "fo_expiry_loss_pct": 0.030,
    "total_daily_loss_pct": 0.005,
    "min_free_margin_pct": 0.30,
}

# Bucket → max positions key mapping
_BUCKET_POSITION_LIMITS: dict[str, str] = {
    "intraday": "max_positions_intraday",
    "swing": "max_positions_swing",
    "fo": "max_positions_fo",
}


@dataclass
class RiskVerdict:
    """Result of the 7-step risk validation."""
    approved: bool
    reason: str
    quantity: int = 0
    size_multiplier: float = 1.0
    circuit_state: str = "NORMAL"


class PortfolioRiskGate:
    """
    Orchestrates all risk checks for incoming strategy signals.

    Usage:
        gate = PortfolioRiskGate(
            circuit_breaker=cb,
            correlation_engine=ce,
            margin_monitor=mm,
        )
        verdict = await gate.validate_signal(
            symbol="RELIANCE",
            action="BUY",
            price=2500.0,
            stop_loss=2450.0,
            confidence=0.72,
            strategy_bucket="intraday",
            ...
        )
        if verdict.approved:
            execute_order(symbol, verdict.quantity)
    """

    def __init__(
        self,
        circuit_breaker: CircuitBreaker,
        correlation_engine: Optional[CorrelationEngine] = None,
        margin_monitor: Optional[MarginMonitor] = None,
        settings: Optional[dict] = None,
    ) -> None:
        self._cb = circuit_breaker
        self._corr = correlation_engine or CorrelationEngine()
        self._margin = margin_monitor
        self._settings = {**DEFAULT_RISK_SETTINGS, **(settings or {})}

    def update_settings(self, overrides: dict) -> None:
        """Update risk settings at runtime."""
        self._settings.update(overrides)

    async def validate_signal(
        self,
        symbol: str,
        action: str,
        price: float,
        stop_loss: float,
        confidence: float,
        strategy_bucket: str,
        bucket_capital: float,
        total_capital: float,
        open_positions: list[dict],
        open_position_count: int,
        daily_loss_used: float = 0.0,
        intel_score: float = 50.0,
        regime: str = "ranging",
        is_fo: bool = False,
        required_margin: float = 0.0,
        is_overnight: bool = False,
    ) -> RiskVerdict:
        """
        Run the 7-step risk validation pipeline.

        Args:
            symbol:              stock symbol
            action:              BUY or SELL
            price:               entry price
            stop_loss:           stop-loss price
            confidence:          signal confidence (0.0–1.0)
            strategy_bucket:     "intraday", "swing", or "fo"
            bucket_capital:      capital allocated to this bucket
            total_capital:       total portfolio capital
            open_positions:      list of {symbol, quantity, ltp} dicts
            open_position_count: number of currently open positions
            daily_loss_used:     fraction of bucket capital lost today
            intel_score:         intelligence pipeline score (0–100)
            regime:              market regime string
            is_fo:               True if this is an F&O position
            required_margin:     SPAN + exposure margin needed (F&O)
            is_overnight:        whether position will be held overnight

        Returns:
            RiskVerdict with approved/rejected + reason + quantity.
        """
        # -----------------------------------------------------------
        # Step 1: Confidence threshold
        # -----------------------------------------------------------
        min_conf = float(self._settings["min_signal_confidence"])
        if confidence < min_conf:
            return RiskVerdict(
                approved=False,
                reason=f"Low confidence: {confidence:.2f} < {min_conf:.2f}",
            )

        # -----------------------------------------------------------
        # Step 2: Circuit breaker state
        # -----------------------------------------------------------
        cb_state = self._cb.state
        if cb_state == CircuitState.HALTED:
            return RiskVerdict(
                approved=False,
                reason="Daily halt active — circuit breaker HALTED",
                circuit_state=cb_state.value,
            )

        if cb_state == CircuitState.MONITOR_ONLY:
            return RiskVerdict(
                approved=False,
                reason="Monitor-only mode — no new entries allowed",
                circuit_state=cb_state.value,
            )

        size_multiplier = cb_state.size_multiplier

        # -----------------------------------------------------------
        # Step 3: Max positions
        # -----------------------------------------------------------
        limit_key = _BUCKET_POSITION_LIMITS.get(strategy_bucket, "max_positions_intraday")
        max_pos = int(self._settings[limit_key])
        if open_position_count >= max_pos:
            return RiskVerdict(
                approved=False,
                reason=f"Position limit: {open_position_count}/{max_pos} ({strategy_bucket})",
                circuit_state=cb_state.value,
            )

        # -----------------------------------------------------------
        # Step 4: Sector concentration
        # -----------------------------------------------------------
        max_sector = float(self._settings["max_sector_pct"])
        sector_ok, sector_reason = check_sector_concentration(
            positions=open_positions,
            new_symbol=symbol,
            new_quantity=1,  # quantity-agnostic check — uses price
            new_price=price,
            max_pct=max_sector,
        )
        if not sector_ok:
            return RiskVerdict(
                approved=False,
                reason=f"Sector limit: {sector_reason}",
                circuit_state=cb_state.value,
            )

        # -----------------------------------------------------------
        # Step 5: Correlation risk
        # -----------------------------------------------------------
        open_symbols = [p.get("symbol", "") for p in open_positions if p.get("symbol")]
        corr_ok, corr_reason = await self._corr.check_correlation(symbol, open_symbols)
        if not corr_ok:
            return RiskVerdict(
                approved=False,
                reason=f"Correlation limit: {corr_reason}",
                circuit_state=cb_state.value,
            )

        # -----------------------------------------------------------
        # Step 6: Margin availability (F&O only)
        # -----------------------------------------------------------
        if is_fo and self._margin and required_margin > 0:
            margin_ok, margin_reason = self._margin.check_margin(
                required_margin=required_margin,
                is_overnight=is_overnight,
            )
            if not margin_ok:
                return RiskVerdict(
                    approved=False,
                    reason=f"Margin: {margin_reason}",
                    circuit_state=cb_state.value,
                )

        # -----------------------------------------------------------
        # Step 7: Single-stock exposure
        # -----------------------------------------------------------
        max_stock = float(self._settings["max_single_stock_pct"])
        stock_ok, stock_reason = check_single_stock_exposure(
            positions=open_positions,
            new_symbol=symbol,
            new_quantity=1,
            new_price=price,
            total_capital=total_capital,
            max_pct=max_stock,
        )
        if not stock_ok:
            return RiskVerdict(
                approved=False,
                reason=f"Stock exposure: {stock_reason}",
                circuit_state=cb_state.value,
            )

        # -----------------------------------------------------------
        # Compute position size via Kelly-inspired sizing
        # -----------------------------------------------------------
        daily_budget = float(self._settings.get("intraday_daily_loss_pct", 0.0025))
        quantity = compute_position_size(
            bucket_capital=bucket_capital,
            entry_price=price,
            stop_loss=stop_loss,
            confidence=confidence,
            intel_score=intel_score,
            regime=regime,
            daily_loss_used=daily_loss_used,
            daily_loss_budget=daily_budget,
            size_multiplier=size_multiplier,
        )

        if quantity <= 0:
            return RiskVerdict(
                approved=False,
                reason="Position size computed as 0 — insufficient budget or invalid SL",
                circuit_state=cb_state.value,
            )

        return RiskVerdict(
            approved=True,
            reason="All 7 risk checks passed",
            quantity=quantity,
            size_multiplier=size_multiplier,
            circuit_state=cb_state.value,
        )

    async def get_risk_status(
        self,
        open_positions: list[dict],
        total_capital: float,
    ) -> dict:
        """
        Build a risk status snapshot for dashboard/WebSocket.

        Returns a dict suitable for the 'risk_status' WebSocket event.
        """
        from backend.core.sector_mapper import compute_sector_exposure

        cb_status = await self._cb.get_status()
        sector_exposure = compute_sector_exposure(open_positions)

        margin_status = None
        if self._margin:
            margin_status = self._margin.get_status()

        alerts = cb_status.get("alerts", [])
        if self._margin:
            alerts = alerts + self._margin.check_alerts()

        return {
            "circuit_state": cb_status.get("circuit_state", "NORMAL"),
            "daily_loss_pct": cb_status.get("daily_loss_pct", 0.0),
            "positions_open": len(open_positions),
            "sector_exposure": sector_exposure,
            "margin_free_pct": (
                margin_status.get("free_margin_pct", 0.0) if margin_status else None
            ),
            "alerts": alerts,
            "settings": {
                k: v for k, v in self._settings.items()
            },
        }
