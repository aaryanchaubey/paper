"""
Strategies REST API routes.

GET  /api/strategies                  — all strategies + status
PUT  /api/strategies/{name}/toggle    — enable/disable strategy for a mode
PUT  /api/strategies/{name}/params    — update strategy parameters
GET  /api/strategies/{name}/signals   — recent signals (in-memory)
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.factory import get_db
from backend.db.models import Strategy

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/strategies", tags=["strategies"])

# In-memory signal cache (populated by the strategy execution loop)
_recent_signals: dict[str, list[dict]] = {}
MAX_SIGNALS_PER_STRATEGY = 50


def record_signal(strategy_name: str, signal_dict: dict) -> None:
    """Add a signal to the in-memory cache (called by the execution loop)."""
    if strategy_name not in _recent_signals:
        _recent_signals[strategy_name] = []
    signals = _recent_signals[strategy_name]
    signals.insert(0, signal_dict)
    if len(signals) > MAX_SIGNALS_PER_STRATEGY:
        _recent_signals[strategy_name] = signals[:MAX_SIGNALS_PER_STRATEGY]


def _strategy_to_dict(s: Strategy) -> dict:
    return {
        # Frontend expects lowercase names: 'orb', 'vwap', 'momentum'
        "name": s.name.lower() if s.name else s.name,
        "display_name": s.display_name or s.name,
        "description": s.description or "",
        "paper_enabled": s.paper_enabled,
        "live_enabled": s.live_enabled,
        "params": s.params or {},
        "stats": {
            "total_trades": s.total_trades or 0,
            "wins": s.winning_trades or 0,
            "losses": max((s.total_trades or 0) - (s.winning_trades or 0), 0),
            "win_rate": s.win_rate or 0,
            "paper_pnl": float(s.total_pnl or 0),
            "live_pnl": 0,
            "avg_pnl_pct": s.avg_pnl or 0,
        },
    }


@router.get("")
async def list_strategies(db: AsyncSession = Depends(get_db)) -> list[dict]:
    result = await db.execute(select(Strategy).order_by(Strategy.name))
    return [_strategy_to_dict(s) for s in result.scalars().all()]


class ToggleRequest(BaseModel):
    mode: str  # "paper" or "live"
    enabled: bool


async def _find_strategy(name: str, db: AsyncSession) -> Strategy:
    """Find strategy by name (case-insensitive). Raises 404 if not found."""
    from sqlalchemy import func as sqla_func
    result = await db.execute(
        select(Strategy).where(sqla_func.lower(Strategy.name) == name.lower())
    )
    strategy = result.scalar_one_or_none()
    if strategy is None:
        raise HTTPException(404, f"Strategy '{name}' not found")
    return strategy


@router.put("/{name}/toggle")
async def toggle_strategy(
    name: str,
    body: ToggleRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    strategy = await _find_strategy(name, db)

    if body.mode == "paper":
        strategy.paper_enabled = body.enabled
    elif body.mode == "live":
        strategy.live_enabled = body.enabled
    else:
        raise HTTPException(400, f"Invalid mode: {body.mode}")

    await db.flush()
    logger.info("Strategy %s %s_enabled=%s", name, body.mode, body.enabled)
    return _strategy_to_dict(strategy)


class ParamsRequest(BaseModel):
    params: dict


# M9: Validate strategy param values
VALID_PARAM_RANGES: dict[str, tuple[float, float]] = {
    "target_multiplier": (0.5, 10.0),
    "min_range_pct": (0.01, 5.0),
    "max_range_pct": (0.1, 10.0),
    "volume_multiplier": (0.5, 10.0),
    "breakout_buffer_pct": (0.0, 5.0),
    "max_trades_per_day": (1, 50),
    "deviation_threshold_pct": (0.1, 5.0),
    "stop_loss_pct": (0.05, 5.0),
    "target_pct": (0.1, 10.0),
    "min_volume_ratio": (0.5, 10.0),
    "rsi_entry_threshold": (30, 90),
    "rsi_exit_threshold": (50, 95),
    "volume_surge_multiplier": (1.0, 10.0),
    "lookback_periods": (5, 50),
    "range_minutes": (5, 60),
}


@router.put("/{name}/params")
async def update_strategy_params(
    name: str,
    body: ParamsRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    strategy = await _find_strategy(name, db)

    # Validate param values
    for key, value in body.params.items():
        if key in VALID_PARAM_RANGES and isinstance(value, (int, float)):
            lo, hi = VALID_PARAM_RANGES[key]
            if not (lo <= value <= hi):
                raise HTTPException(
                    400,
                    f"Parameter '{key}' value {value} out of range [{lo}, {hi}]",
                )

    # Merge new params with existing
    existing = strategy.params or {}
    existing.update(body.params)
    strategy.params = existing
    await db.flush()

    # Reset cached strategy instance so it picks up new params
    try:
        from backend.strategies.engine import reset_strategy_instance
        reset_strategy_instance(strategy.name)
    except ImportError:
        pass

    logger.info("Strategy %s params updated: %s", strategy.name, body.params)
    return _strategy_to_dict(strategy)


@router.get("/{name}/signals")
async def get_strategy_signals(name: str) -> list[dict]:
    # Signals are stored by DB name (mixed case), try both
    signals = _recent_signals.get(name, [])
    if not signals:
        # Try matching case-insensitively
        for key, val in _recent_signals.items():
            if key.lower() == name.lower():
                signals = val
                break
    return signals
