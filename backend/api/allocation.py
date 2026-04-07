"""
Capital Allocation REST API.

GET  /api/allocation/plan     — Current allocation plan (regime, weights, sizing)
GET  /api/allocation/history  — Historical allocation snapshots
POST /api/allocation/simulate — Simulate allocation with custom parameters
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from backend.security.auth import require_auth

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/allocation", tags=["allocation"])


@router.get("/plan")
async def get_allocation_plan(
    mode: str = Query("paper"),
    user: dict = Depends(require_auth),
) -> dict:
    """Compute and return the current capital allocation plan."""
    from backend.core.capital_allocator import (
        CapitalAllocator,
        build_market_context,
        build_strategy_performances,
        get_current_drawdown,
    )
    from backend.brokers.factory import get_broker

    # Get current capital
    try:
        broker = get_broker(mode)
        pnl_data = await broker.get_pnl()
        capital = pnl_data.get("capital", 10_000)
    except Exception:
        from backend.db.factory import get_session_factory
        from backend.db.models import Setting
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(Setting.value).where(Setting.key == f"{mode}_capital")
            )
            capital = float(result.scalar_one_or_none() or 10_000)

    # Build context
    market_ctx = await build_market_context()
    strategies = await build_strategy_performances(mode)
    drawdown = await get_current_drawdown(mode)

    # Get open positions count
    try:
        broker = get_broker(mode)
        positions = await broker.get_positions()
        open_count = len(positions)
        open_risk = sum(abs(p.pnl_pct) for p in positions) if positions else 0
    except Exception:
        open_count = 0
        open_risk = 0.0

    allocator = CapitalAllocator(total_capital=capital, mode=mode)
    plan = await allocator.compute_allocation(
        strategies=strategies,
        market_context=market_ctx,
        current_drawdown_pct=drawdown,
        open_position_count=open_count,
        open_position_risk_pct=open_risk,
    )

    return {"status": "ok", "plan": plan.to_dict()}


class SimulateRequest(BaseModel):
    capital: float = 100_000
    mode: str = "paper"
    safety_buffer_pct: float = 10.0
    max_portfolio_heat_pct: float = 6.0
    drawdown_threshold_pct: float = 3.0
    drawdown_override_pct: float = 0.0
    strategy_weights: dict[str, float] | None = None


@router.post("/simulate")
async def simulate_allocation(
    body: SimulateRequest,
    user: dict = Depends(require_auth),
) -> dict:
    """Simulate allocation with custom parameters (what-if analysis)."""
    from backend.core.capital_allocator import (
        CapitalAllocator,
        build_market_context,
        build_strategy_performances,
        StrategyPerformance,
    )

    market_ctx = await build_market_context()
    strategies = await build_strategy_performances(body.mode)

    # Apply custom weights if provided
    if body.strategy_weights:
        for strat in strategies:
            if strat.name in body.strategy_weights:
                strat.config_weight = body.strategy_weights[strat.name]

    allocator = CapitalAllocator(
        total_capital=body.capital,
        mode=body.mode,
        safety_buffer_pct=body.safety_buffer_pct,
        max_portfolio_heat_pct=body.max_portfolio_heat_pct,
        drawdown_threshold_pct=body.drawdown_threshold_pct,
    )

    plan = await allocator.compute_allocation(
        strategies=strategies,
        market_context=market_ctx,
        current_drawdown_pct=body.drawdown_override_pct,
    )

    return {"status": "ok", "plan": plan.to_dict()}


@router.get("/sizing-methods")
async def list_sizing_methods(user: dict = Depends(require_auth)) -> dict:
    """List available position sizing methods with descriptions."""
    from backend.core.capital_allocator import SizingMethod

    return {
        "methods": [
            {
                "id": SizingMethod.FIXED_FRACTION,
                "name": "Fixed Fraction",
                "description": "Risk a fixed percentage of capital per trade (default 1%)",
                "best_for": "All market conditions — reliable baseline",
            },
            {
                "id": SizingMethod.KELLY,
                "name": "Full Kelly",
                "description": "Optimal fraction based on win rate and payoff ratio",
                "best_for": "Strategies with proven edge (high sample count)",
            },
            {
                "id": SizingMethod.HALF_KELLY,
                "name": "Half Kelly",
                "description": "50% of Kelly optimal — safer but still performance-scaled",
                "best_for": "Trending markets with moderate confidence",
            },
            {
                "id": SizingMethod.VOLATILITY_ADJUSTED,
                "name": "Volatility Adjusted",
                "description": "Position size inversely proportional to ATR — smaller in volatile markets",
                "best_for": "High volatility regimes (VIX > 20)",
            },
            {
                "id": SizingMethod.EQUAL_WEIGHT,
                "name": "Equal Weight",
                "description": "Same capital allocated to every trade regardless of conviction",
                "best_for": "Drawdown recovery — most conservative",
            },
        ],
    }
