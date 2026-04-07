"""
Goals REST API routes.

GET  /api/goals                — goal + milestones
GET  /api/goals/projection     — projection to goal date
GET  /api/goals/milestones     — milestone history
GET  /api/goals/capital-history — capital history for charts
"""
from __future__ import annotations

import logging
import math
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.factory import get_db
from backend.db.models import CapitalHistory, Goal, GoalMilestone

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/goals", tags=["goals"])


@router.get("")
async def get_goals(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(select(Goal).limit(1))
    goal = result.scalar_one_or_none()
    if goal is None:
        return {"goal": None, "milestones": []}

    milestones_result = await db.execute(
        select(GoalMilestone)
        .where(GoalMilestone.goal_id == goal.id)
        .order_by(GoalMilestone.target_amount)
    )
    milestones = milestones_result.scalars().all()

    # Days trading
    start = goal.start_date or date.today()
    days_trading = (date.today() - start).days
    if days_trading < 1:
        days_trading = 1

    return {
        "goal": {
            "target_amount": float(goal.target_amount),
            "start_date": start.isoformat(),
            "paper_capital": float(goal.current_paper_capital or 0),
            "live_capital": float(goal.current_live_capital or 0),
            "paper_progress_pct": _progress_pct(
                float(goal.current_paper_capital or 0),
                float(goal.target_amount),
            ),
            "live_progress_pct": _progress_pct(
                float(goal.current_live_capital or 0),
                float(goal.target_amount),
            ),
            "days_trading": days_trading,
            "daily_avg_return": goal.daily_growth_rate or 0,
            "monthly_topup": float(goal.monthly_topup or 0),
            "projected_completion_date": (
                goal.estimated_completion.isoformat()
                if goal.estimated_completion else None
            ),
        },
        "milestones": [
            {
                "amount": float(m.target_amount),
                "label": m.label,
                "achieved": m.achieved,
                "achieved_date": m.achieved_date.isoformat() if m.achieved_date else None,
            }
            for m in milestones
        ],
    }


@router.get("/projection")
async def get_projection(
    daily_return: float = Query(0.15, ge=0, le=5),
    months: int = Query(60, ge=1, le=240),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    result = await db.execute(select(Goal).limit(1))
    goal = result.scalar_one_or_none()
    initial_capital = float(goal.initial_capital or 10_000) if goal else 10_000
    monthly_topup = float(goal.monthly_topup or 0) if goal else 0

    projections = []
    conservative_rate = 0.10  # 0.10% daily
    target_rate = daily_return  # default 0.15%
    optimistic_rate = 0.20  # 0.20% daily
    trading_days_per_month = 22

    for month in range(months + 1):
        proj_date = date.today() + timedelta(days=month * 30)
        days = month * trading_days_per_month
        topup = monthly_topup * month

        con = initial_capital * ((1 + conservative_rate / 100) ** days) + topup
        tgt = initial_capital * ((1 + target_rate / 100) ** days) + topup
        opt = initial_capital * ((1 + optimistic_rate / 100) ** days) + topup

        projections.append({
            "month": month,
            "date": proj_date.isoformat(),
            "conservative": round(con, 2),
            "target": round(tgt, 2),
            "optimistic": round(opt, 2),
        })

    return projections


@router.get("/milestones")
async def get_milestones(db: AsyncSession = Depends(get_db)) -> list[dict]:
    result = await db.execute(
        select(GoalMilestone).order_by(GoalMilestone.target_amount)
    )
    return [
        {
            "amount": float(m.target_amount),
            "label": m.label,
            "achieved": m.achieved,
            "achieved_date": m.achieved_date.isoformat() if m.achieved_date else None,
        }
        for m in result.scalars().all()
    ]


@router.get("/capital-history")
async def get_capital_history(
    days: int = Query(90, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    result = await db.execute(
        select(CapitalHistory)
        .order_by(CapitalHistory.date.desc())
        .limit(days * 2)  # both modes
    )
    rows = result.scalars().all()

    # Group by date
    by_date: dict[str, dict] = {}
    for r in rows:
        d = r.date.isoformat()
        if d not in by_date:
            by_date[d] = {"date": d, "paper_capital": 0, "live_capital": 0, "combined_capital": 0}
        if r.mode == "paper":
            by_date[d]["paper_capital"] = float(r.capital)
        elif r.mode == "live":
            by_date[d]["live_capital"] = float(r.capital)
        by_date[d]["combined_capital"] = by_date[d]["paper_capital"] + by_date[d]["live_capital"]

    return sorted(by_date.values(), key=lambda x: x["date"])


def _progress_pct(current: float, target: float) -> float:
    if target <= 0:
        return 0.0
    return round((current / target) * 100, 4)
