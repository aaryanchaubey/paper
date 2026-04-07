"""
Goal Tracker — monitors progress toward the ₹10 Crore target.

Responsibilities
────────────────
• Update Goal row (progress_pct, current capital, estimated_completion)
• Unlock milestones as they are crossed (50K → 1L → … → 10Cr)
• Calculate required daily growth rate to hit target on time
• Project estimated completion date based on recent daily growth
• Respect monthly top-up of ₹1 000 added to paper capital

Called by the scheduler after each EOD summary job.
"""
from __future__ import annotations

import logging
import math
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.factory import get_session_factory
from backend.db.models import CapitalHistory, Goal, GoalMilestone

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Milestone definitions  (label → target amount in ₹)
# ---------------------------------------------------------------------------
MILESTONES: list[tuple[str, int]] = [
    ("50K",  50_000),
    ("1L",   1_00_000),
    ("5L",   5_00_000),
    ("10L",  10_00_000),
    ("25L",  25_00_000),
    ("50L",  50_00_000),
    ("1Cr",  1_00_00_000),
    ("5Cr",  5_00_00_000),
    ("10Cr", 10_00_00_000),
]

TARGET_AMOUNT           = Decimal("10000000")   # ₹10 Crore
MONTHLY_TOPUP           = Decimal("1000")       # ₹1 000 / month (10 % of 10K principal)
DEFAULT_INITIAL_CAPITAL = Decimal("10000")      # ₹10 000 starting paper capital
TRADING_DAYS_PER_YEAR   = 250


class GoalTracker:
    """
    Updates goal progress after each trading day.

    Usage (called by scheduler):
        tracker = GoalTracker()
        await tracker.update_after_eod(mode="paper")
        await tracker.update_after_eod(mode="live")
    """

    def __init__(self) -> None:
        self._session_factory = get_session_factory()

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def update_after_eod(self, mode: str = "paper") -> dict:
        """
        Recalculate goal progress for the given mode and persist results.

        Returns a summary dict suitable for logging / WebSocket broadcast.
        """
        async with self._session_factory() as session:
            goal = await self._get_or_create_goal(session)
            capital = await self._latest_capital(session, mode)

            if capital is None:
                logger.warning("GoalTracker: no capital history found for mode=%s", mode)
                return {"error": "no capital history"}

            # Update capital on the goal row
            if mode == "paper":
                goal.current_paper_capital = capital
            else:
                goal.current_live_capital = capital

            # Combined capital for progress (higher of paper/live)
            combined = max(
                float(goal.current_paper_capital or 0),
                float(goal.current_live_capital or 0),
            )

            progress_pct = (combined / float(TARGET_AMOUNT)) * 100
            goal.progress_pct = round(progress_pct, 4)

            # Daily growth rate (CAGR-style from start)
            growth_rate = await self._calc_daily_growth_rate(session, mode, combined)
            if growth_rate is not None:
                goal.daily_growth_rate = growth_rate

            # Project completion date
            est_date = self._project_completion(combined, float(TARGET_AMOUNT), growth_rate)
            goal.estimated_completion = est_date

            # Check and unlock milestones
            newly_unlocked = await self._check_milestones(session, goal, combined, mode)

            await session.commit()

            summary = {
                "mode":          mode,
                "capital":       combined,
                "progress_pct":  round(progress_pct, 2),
                "target":        float(TARGET_AMOUNT),
                "daily_growth":  round((growth_rate or 0) * 100, 4),
                "est_completion": est_date.isoformat() if est_date else None,
                "milestones_hit": newly_unlocked,
            }
            logger.info(
                "GoalTracker [%s]: capital=%.2f  progress=%.2f%%  est=%s",
                mode, combined, progress_pct,
                est_date.isoformat() if est_date else "N/A",
            )
            return summary

    # ------------------------------------------------------------------
    # Monthly top-up (called by scheduler on 1st of each month)
    # ------------------------------------------------------------------

    async def apply_monthly_topup(self, mode: str = "paper") -> dict:
        """
        Add ₹1 000 to current capital for the given mode.
        Records a new CapitalHistory row with the top-up applied.
        """
        async with self._session_factory() as session:
            capital = await self._latest_capital(session, mode) or Decimal("0")
            new_capital = capital + MONTHLY_TOPUP
            today = date.today()

            entry = CapitalHistory(
                date=today,
                mode=mode,
                capital=new_capital,
                daily_pnl=MONTHLY_TOPUP,
                cumulative_pnl=Decimal("0"),
            )
            session.add(entry)
            await session.commit()

            logger.info(
                "GoalTracker: monthly top-up applied [%s] %.2f → %.2f",
                mode, float(capital), float(new_capital),
            )
            return {
                "mode":        mode,
                "topup":       float(MONTHLY_TOPUP),
                "new_capital": float(new_capital),
                "date":        today.isoformat(),
            }

    # ------------------------------------------------------------------
    # Milestone management
    # ------------------------------------------------------------------

    async def _check_milestones(
        self,
        session: AsyncSession,
        goal: Goal,
        current_capital: float,
        mode: str,
    ) -> list[str]:
        """Unlock any milestones crossed today. Returns labels of newly hit ones."""
        result = await session.execute(
            select(GoalMilestone).where(GoalMilestone.goal_id == goal.id)
        )
        existing = {m.label: m for m in result.scalars().all()}

        newly_unlocked: list[str] = []

        for label, target in MILESTONES:
            if current_capital >= target:
                if label in existing:
                    ms = existing[label]
                    if not ms.achieved:
                        ms.achieved          = True
                        ms.achieved_date     = date.today()
                        ms.achieved_capital  = Decimal(str(round(current_capital, 2)))
                        ms.mode              = mode
                        newly_unlocked.append(label)
                        logger.info("MILESTONE HIT [%s]: %s at ₹%.0f", mode, label, current_capital)
                else:
                    ms = GoalMilestone(
                        goal_id=goal.id,
                        label=label,
                        target_amount=Decimal(str(target)),
                        achieved=True,
                        achieved_date=date.today(),
                        achieved_capital=Decimal(str(round(current_capital, 2))),
                        mode=mode,
                    )
                    session.add(ms)
                    newly_unlocked.append(label)
                    logger.info("MILESTONE HIT [%s]: %s at ₹%.0f", mode, label, current_capital)
            else:
                # Ensure the milestone row exists (not yet achieved)
                if label not in existing:
                    ms = GoalMilestone(
                        goal_id=goal.id,
                        label=label,
                        target_amount=Decimal(str(target)),
                        achieved=False,
                        mode=None,
                    )
                    session.add(ms)

        return newly_unlocked

    # ------------------------------------------------------------------
    # Projection math
    # ------------------------------------------------------------------

    async def _calc_daily_growth_rate(
        self,
        session: AsyncSession,
        mode: str,
        current_capital: float,
    ) -> Optional[float]:
        """
        Compute empirical daily growth rate from capital history.

        growth_rate = (C_now / C_start) ^ (1 / N_days) - 1
        """
        result = await session.execute(
            select(CapitalHistory)
            .where(CapitalHistory.mode == mode)
            .order_by(CapitalHistory.date.asc())
            .limit(1)
        )
        oldest = result.scalar_one_or_none()
        if oldest is None or float(oldest.capital) == 0:
            return None

        start_capital = float(oldest.capital)
        days_elapsed  = (date.today() - oldest.date).days
        if days_elapsed <= 0 or current_capital <= 0:
            return None

        try:
            rate = (current_capital / start_capital) ** (1 / days_elapsed) - 1
            return rate
        except (ValueError, ZeroDivisionError):
            return None

    @staticmethod
    def _project_completion(
        current: float,
        target: float,
        daily_rate: Optional[float],
    ) -> Optional[date]:
        """
        Estimate the date when current capital reaches target at daily_rate.

        days_needed = log(target / current) / log(1 + rate)
        """
        if daily_rate is None or daily_rate <= 0 or current <= 0 or current >= target:
            return None
        try:
            days = math.log(target / current) / math.log(1 + daily_rate)
            return date.today() + timedelta(days=int(days))
        except (ValueError, ZeroDivisionError):
            return None

    # ------------------------------------------------------------------
    # DB helpers
    # ------------------------------------------------------------------

    async def _get_or_create_goal(self, session: AsyncSession) -> Goal:
        """Return the primary goal row, creating it if it doesn't exist."""
        result = await session.execute(select(Goal).order_by(Goal.id.asc()).limit(1))
        goal = result.scalar_one_or_none()
        if goal is None:
            goal = Goal(
                name="10 Crore Goal",
                target_amount=TARGET_AMOUNT,
                initial_capital=DEFAULT_INITIAL_CAPITAL,   # persist starting capital
                monthly_topup=MONTHLY_TOPUP,
                start_date=date.today(),
            )
            session.add(goal)
            await session.flush()
            logger.info("GoalTracker: created default 10-Crore goal (id=%d)", goal.id)
        elif goal.initial_capital is None:
            # Back-fill for rows created before this fix
            goal.initial_capital = DEFAULT_INITIAL_CAPITAL
        return goal

    async def _latest_capital(
        self, session: AsyncSession, mode: str
    ) -> Optional[Decimal]:
        """Return the most recent capital value for the given mode."""
        result = await session.execute(
            select(CapitalHistory.capital)
            .where(CapitalHistory.mode == mode)
            .order_by(CapitalHistory.date.desc())
            .limit(1)
        )
        row = result.scalar_one_or_none()
        return Decimal(str(row)) if row is not None else None
