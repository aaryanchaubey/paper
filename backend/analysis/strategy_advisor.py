"""
F5 — AI strategy insights and optimization service.

Analyzes per-strategy performance and generates optimization suggestions.
"""
import json
import logging
from collections import defaultdict
from datetime import date, timedelta

from backend.llm.base import StrategyInsight
from backend.llm.factory import get_llm_client
from backend.prompts.strategy_insight import build_strategy_insight_prompt

logger = logging.getLogger(__name__)


async def get_strategy_insights(
    strategy_name: str | None = None,
    period: str = "last_30_days",
    mode: str = "paper",
) -> list[StrategyInsight]:
    """
    Generate AI insights for one or all strategies.
    """
    from backend.db.factory import get_session_factory
    from backend.db.models import Trade, Strategy
    from sqlalchemy import select, func

    today = date.today()
    if period == "last_7_days":
        start_date = today - timedelta(days=7)
    elif period == "last_30_days":
        start_date = today - timedelta(days=30)
    elif period == "this_month":
        start_date = today.replace(day=1)
    else:
        start_date = date(2020, 1, 1)

    factory = get_session_factory()
    async with factory() as session:
        # Load strategies config
        strat_q = select(Strategy)
        if strategy_name:
            strat_q = strat_q.where(Strategy.name == strategy_name)
        strat_result = await session.execute(strat_q)
        strategies = strat_result.scalars().all()

        # Load trades
        trade_q = (
            select(Trade)
            .where(
                Trade.mode == mode,
                Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                func.date(Trade.exit_time) >= start_date,
            )
            .order_by(Trade.exit_time.asc())
        )
        if strategy_name:
            trade_q = trade_q.where(Trade.strategy == strategy_name)
        trade_result = await session.execute(trade_q)
        all_trades = trade_result.scalars().all()

    # Group trades by strategy
    trades_by_strat: dict[str, list] = defaultdict(list)
    for t in all_trades:
        trades_by_strat[t.strategy or "unknown"].append(t)

    client = get_llm_client()
    insights: list[StrategyInsight] = []

    for strat in strategies:
        trades = trades_by_strat.get(strat.name, [])
        if not trades:
            insights.append(StrategyInsight(
                strategy_name=strat.name,
                period=period,
                verdict="REVIEW",
                summary=f"No closed trades for {strat.name} in this period.",
            ))
            continue

        wins = [t for t in trades if (t.pnl or 0) > 0]
        losses = [t for t in trades if (t.pnl or 0) <= 0]
        pnls = [float(t.pnl or 0) for t in trades]
        win_pnls = [float(t.pnl or 0) for t in wins]
        loss_pnls = [float(t.pnl or 0) for t in losses]

        # Recent streak (last 10)
        recent = trades[-10:]
        recent_streak = [
            {"pnl": float(t.pnl or 0), "symbol": t.symbol}
            for t in recent
        ]

        # Max drawdown (simplified)
        cumulative = 0.0
        peak = 0.0
        max_dd = 0.0
        for p in pnls:
            cumulative += p
            peak = max(peak, cumulative)
            dd = (peak - cumulative) / max(peak, 1) * 100
            max_dd = max(max_dd, dd)

        data = {
            "strategy_name": strat.name,
            "params": strat.params if hasattr(strat, "params") and strat.params else {},
            "period": period,
            "total_trades": len(trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": (len(wins) / len(trades) * 100) if trades else 0,
            "total_pnl": sum(pnls),
            "avg_pnl": sum(pnls) / len(pnls) if pnls else 0,
            "avg_winner": sum(win_pnls) / len(win_pnls) if win_pnls else 0,
            "avg_loser": sum(loss_pnls) / len(loss_pnls) if loss_pnls else 0,
            "max_drawdown_pct": max_dd,
            "recent_streak": recent_streak,
        }

        try:
            user_prompt, system_prompt = build_strategy_insight_prompt(data)
            response = await client.complete(
                prompt=user_prompt,
                system=system_prompt,
                max_tokens=1000,
                temperature=0.3,
            )

            parsed = json.loads(response.content)

            insights.append(StrategyInsight(
                strategy_name=strat.name,
                period=period,
                trades_analyzed=len(trades),
                win_rate=data["win_rate"],
                avg_pnl=data["avg_pnl"],
                best_conditions=parsed.get("best_conditions", ""),
                worst_conditions=parsed.get("worst_conditions", ""),
                parameter_suggestions=parsed.get("parameter_suggestions", []),
                regime_suitability=parsed.get("regime_suitability", ""),
                verdict=parsed.get("verdict", "CONTINUE"),
                summary=parsed.get("summary", ""),
            ))
        except Exception:
            logger.warning("Strategy insight failed for %s", strat.name, exc_info=True)
            insights.append(StrategyInsight(
                strategy_name=strat.name,
                period=period,
                trades_analyzed=len(trades),
                win_rate=data["win_rate"],
                avg_pnl=data["avg_pnl"],
                verdict="REVIEW",
                summary=f"AI analysis failed for {strat.name}.",
            ))

    return insights
