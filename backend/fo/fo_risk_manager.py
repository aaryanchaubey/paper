"""
F&O Risk Manager — F&O-specific risk orchestrator.

Validates F&O trades against:
- Margin availability
- Greeks limits
- DTE-based expiry rules
- IV condition for the selected strategy
- Position limits
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Optional

from backend.fo.models import FoPosition, Greeks, GREEKS_LIMITS
from backend.fo.greeks_engine import aggregate_portfolio_greeks, check_greeks_limits
from backend.fo.expiry_manager import compute_dte, can_add_position, should_close_short_options
from backend.fo.strategy_selector import check_iv_condition
from backend.core.margin_monitor import MarginMonitor

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Risk verdict
# ---------------------------------------------------------------------------
@dataclass
class FoRiskVerdict:
    """Result of F&O risk validation."""
    approved: bool
    reason: str
    alerts: list[str] | None = None


# ---------------------------------------------------------------------------
# F&O Risk defaults
# ---------------------------------------------------------------------------
FO_RISK_DEFAULTS: dict[str, object] = {
    "max_fo_positions": 4,
    "max_overnight_positions": 3,
    "max_lots_per_position": 2,
    "require_hedge_overnight": True,
}


class FoRiskManager:
    """
    Orchestrates all F&O-specific risk checks.

    Usage:
        fo_rm = FoRiskManager(margin_monitor=mm)
        verdict = fo_rm.validate_new_position(
            strategy_name="iron_condor",
            symbol="NIFTY",
            expiry=date(2025, 6, 26),
            iv_rank=45,
            required_margin=50000,
            open_positions=[...],
        )
    """

    def __init__(
        self,
        margin_monitor: Optional[MarginMonitor] = None,
        settings: Optional[dict] = None,
    ) -> None:
        self._margin = margin_monitor
        self._settings = {**FO_RISK_DEFAULTS, **(settings or {})}

    def validate_new_position(
        self,
        strategy_name: str,
        symbol: str,
        expiry: date,
        iv_rank: float = 50.0,
        required_margin: float = 0.0,
        is_overnight: bool = False,
        open_positions: list[FoPosition] | None = None,
    ) -> FoRiskVerdict:
        """
        Validate a new F&O position against all risk rules.

        Args:
            strategy_name:   e.g., "iron_condor", "long_call"
            symbol:          underlying symbol
            expiry:          option expiry date
            iv_rank:         current IV Rank (0–100)
            required_margin: SPAN + exposure margin needed
            is_overnight:    whether position will be held overnight
            open_positions:  current open F&O positions

        Returns:
            FoRiskVerdict with approved/rejected + reason.
        """
        positions = open_positions or []

        # Step 1: Position count limit
        max_pos = int(self._settings["max_fo_positions"])
        if len(positions) >= max_pos:
            return FoRiskVerdict(
                approved=False,
                reason=f"F&O position limit: {len(positions)}/{max_pos}",
            )

        # Step 2: DTE check — can we add positions at this DTE?
        dte = compute_dte(expiry)
        if not can_add_position(dte):
            return FoRiskVerdict(
                approved=False,
                reason=f"DTE {dte} — not allowed to add positions (expiry too close)",
            )

        # Step 3: IV condition for strategy
        iv_ok, iv_reason = check_iv_condition(strategy_name, iv_rank)
        if not iv_ok:
            return FoRiskVerdict(
                approved=False,
                reason=f"IV condition: {iv_reason}",
            )

        # Step 4: Margin availability
        if self._margin and required_margin > 0:
            margin_ok, margin_reason = self._margin.check_margin(
                required_margin=required_margin,
                is_overnight=is_overnight,
            )
            if not margin_ok:
                return FoRiskVerdict(
                    approved=False,
                    reason=f"Margin: {margin_reason}",
                )

        # Step 5: Overnight constraints
        if is_overnight:
            max_overnight = int(self._settings["max_overnight_positions"])
            overnight_count = len(positions)  # simplified — all open = potential overnight
            if overnight_count >= max_overnight:
                return FoRiskVerdict(
                    approved=False,
                    reason=f"Overnight limit: {overnight_count}/{max_overnight}",
                )

        # Step 6: Greeks limits check (if positions exist)
        if positions:
            portfolio_greeks = aggregate_portfolio_greeks(positions)
            alerts = check_greeks_limits(portfolio_greeks)
            if alerts:
                return FoRiskVerdict(
                    approved=False,
                    reason=f"Greeks limit: {alerts[0]}",
                    alerts=alerts,
                )

        return FoRiskVerdict(approved=True, reason="All F&O risk checks passed")

    def check_expiry_actions(
        self,
        positions: list[FoPosition],
    ) -> list[dict]:
        """
        Check what expiry-driven actions are needed for open positions.

        Returns list of action recommendations:
            [{position_idx, action, reason}]
        """
        actions = []
        for i, pos in enumerate(positions):
            for leg in pos.legs:
                dte = compute_dte(leg.expiry)

                # Close short options at 1-2 DTE
                if leg.is_short and should_close_short_options(dte):
                    actions.append({
                        "position_idx": i,
                        "symbol": pos.symbol,
                        "action": "close_short",
                        "reason": f"DTE {dte} — close short {leg.option_type.value} {leg.strike}",
                        "dte": dte,
                    })

                # Expiry day — close everything by 14:00
                if dte == 0:
                    actions.append({
                        "position_idx": i,
                        "symbol": pos.symbol,
                        "action": "close_expiry_day",
                        "reason": f"Expiry day — close {leg.option_type.value} {leg.strike}",
                        "dte": 0,
                    })

        return actions

    def get_status(self, positions: list[FoPosition]) -> dict:
        """Get F&O risk status for dashboard."""
        portfolio_greeks = aggregate_portfolio_greeks(positions)
        alerts = check_greeks_limits(portfolio_greeks)

        margin_status = None
        if self._margin:
            margin_status = self._margin.get_status()

        return {
            "open_positions": len(positions),
            "portfolio_greeks": portfolio_greeks.to_dict(),
            "greeks_alerts": alerts,
            "margin": margin_status,
            "expiry_actions": self.check_expiry_actions(positions),
        }
