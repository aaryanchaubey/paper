"""
F3 — Multi-trade performance insights service.

Aggregates trade data over a period and sends it to the LLM for
pattern detection, strengths/weaknesses analysis, and actionable tips.
"""
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from backend.llm.base import PerformanceReview
from backend.llm.factory import get_llm_client
from backend.prompts.performance_review import build_performance_review_prompt

logger = logging.getLogger(__name__)


async def get_performance_review(
    period: str = "last_7_days",
    mode: str = "paper",
) -> PerformanceReview:
    """
    Generate an AI performance review for the given period.

    ``period``: 'last_7_days', 'last_30_days', 'this_month', 'all_time'
    ``mode``: 'paper' or 'live'
    """
    from backend.db.factory import get_session_factory
    from backend.db.models import Trade
    from sqlalchemy import select, func

    # Determine date range
    today = date.today()
    if period == "last_7_days":
        start_date = today - timedelta(days=7)
    elif period == "last_30_days":
        start_date = today - timedelta(days=30)
    elif period == "this_month":
        start_date = today.replace(day=1)
    else:
        start_date = date(2020, 1, 1)  # all time

    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Trade)
            .where(
                Trade.mode == mode,
                Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                func.date(Trade.exit_time) >= start_date,
            )
            .order_by(Trade.exit_time.asc())
        )
        trades = result.scalars().all()

    if not trades:
        return PerformanceReview(
            period=period,
            summary="No closed trades found for this period.",
        )

    # Aggregate stats
    wins = [t for t in trades if (t.pnl or 0) > 0]
    losses = [t for t in trades if (t.pnl or 0) <= 0]
    pnls = [float(t.pnl or 0) for t in trades]
    win_pnls = [float(t.pnl or 0) for t in wins]
    loss_pnls = [float(t.pnl or 0) for t in losses]

    # Strategy breakdown
    strat_map: dict[str, dict] = defaultdict(
        lambda: {"trades": 0, "wins": 0, "pnl": 0.0}
    )
    for t in trades:
        s = strat_map[t.strategy or "unknown"]
        s["trades"] += 1
        if (t.pnl or 0) > 0:
            s["wins"] += 1
        s["pnl"] += float(t.pnl or 0)

    strategy_breakdown = [
        {
            "strategy": name,
            "trades": d["trades"],
            "wins": d["wins"],
            "win_rate": (d["wins"] / d["trades"] * 100) if d["trades"] else 0,
            "pnl": d["pnl"],
        }
        for name, d in strat_map.items()
    ]

    # By hour
    hour_map: dict[int, dict] = defaultdict(
        lambda: {"trades": 0, "wins": 0, "pnl": 0.0}
    )
    for t in trades:
        if t.entry_time:
            h = t.entry_time.hour
            hour_map[h]["trades"] += 1
            if (t.pnl or 0) > 0:
                hour_map[h]["wins"] += 1
            hour_map[h]["pnl"] += float(t.pnl or 0)

    by_hour = sorted(
        [
            {
                "hour": h,
                "trades": d["trades"],
                "win_rate": (d["wins"] / d["trades"] * 100) if d["trades"] else 0,
                "pnl": d["pnl"],
            }
            for h, d in hour_map.items()
        ],
        key=lambda x: x["hour"],
    )

    # By day of week
    dow_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    dow_map: dict[int, dict] = defaultdict(
        lambda: {"trades": 0, "wins": 0, "pnl": 0.0}
    )
    for t in trades:
        if t.entry_time:
            d = t.entry_time.weekday()
            dow_map[d]["trades"] += 1
            if (t.pnl or 0) > 0:
                dow_map[d]["wins"] += 1
            dow_map[d]["pnl"] += float(t.pnl or 0)

    by_day_of_week = [
        {
            "day": dow_names[d],
            "trades": info["trades"],
            "win_rate": (info["wins"] / info["trades"] * 100) if info["trades"] else 0,
            "pnl": info["pnl"],
        }
        for d, info in sorted(dow_map.items())
    ]

    # Post-loss trade counting
    trades_after_loss = 0
    for i in range(1, len(trades)):
        if (trades[i - 1].pnl or 0) < 0:
            trades_after_loss += 1

    # Consecutive losses
    max_consec_loss = 0
    current_streak = 0
    for t in trades:
        if (t.pnl or 0) <= 0:
            current_streak += 1
            max_consec_loss = max(max_consec_loss, current_streak)
        else:
            current_streak = 0

    # Daily P&L for best/worst day
    daily_pnl: dict[str, float] = defaultdict(float)
    for t in trades:
        if t.exit_time:
            day_key = t.exit_time.strftime("%Y-%m-%d")
            daily_pnl[day_key] += float(t.pnl or 0)
    best_day = max(daily_pnl.values()) if daily_pnl else 0
    worst_day = min(daily_pnl.values()) if daily_pnl else 0

    # Hold time
    hold_times = []
    for t in trades:
        if t.entry_time and t.exit_time:
            delta = (t.exit_time - t.entry_time).total_seconds() / 60
            hold_times.append(delta)

    stats = {
        "period": period,
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": (len(wins) / len(trades) * 100) if trades else 0,
        "total_pnl": sum(pnls),
        "avg_winner": (sum(win_pnls) / len(win_pnls)) if win_pnls else 0,
        "avg_loser": (sum(loss_pnls) / len(loss_pnls)) if loss_pnls else 0,
        "largest_win": max(pnls) if pnls else 0,
        "largest_loss": min(pnls) if pnls else 0,
        "best_day_pnl": best_day,
        "worst_day_pnl": worst_day,
        "consecutive_losses_max": max_consec_loss,
        "avg_hold_time_minutes": (
            sum(hold_times) / len(hold_times) if hold_times else 0
        ),
        "trades_after_loss_count": trades_after_loss,
        "strategy_breakdown": strategy_breakdown,
        "by_hour": by_hour,
        "by_day_of_week": by_day_of_week,
    }

    # Call LLM
    user_prompt, system_prompt = build_performance_review_prompt(stats)
    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=1500,
        temperature=0.3,
    )

    # Parse response
    import json

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {}

    return PerformanceReview(
        period=period,
        total_trades=len(trades),
        win_rate=stats["win_rate"],
        total_pnl=stats["total_pnl"],
        best_strategy=parsed.get("best_strategy", ""),
        worst_strategy=parsed.get("worst_strategy", ""),
        strengths=parsed.get("strengths", []),
        weaknesses=parsed.get("weaknesses", []),
        patterns_detected=parsed.get("patterns_detected", []),
        actionable_tips=parsed.get("actionable_tips", []),
        summary=parsed.get("summary", response.content[:500]),
        score=float(parsed.get("score", 5.0)),
    )
