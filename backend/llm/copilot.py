"""
F1 — AI Trading Copilot engine.

Conversational AI that answers natural language questions about
portfolio, trades, strategies, market conditions, and performance.

Handles context retrieval (pulling relevant data from DB/cache based
on the question), then delegates to the LLM with rich context.
"""
import json
import logging
import re
from datetime import date, timedelta

from backend.llm.base import ChatResponse
from backend.llm.factory import get_llm_client
from backend.prompts.copilot import build_copilot_prompt

logger = logging.getLogger(__name__)

# Keywords that hint at which context to load
_PORTFOLIO_KEYWORDS = {"portfolio", "capital", "position", "holding", "balance", "open"}
_TRADE_KEYWORDS = {"trade", "trades", "history", "last", "recent", "closed", "won", "lost"}
_PNL_KEYWORDS = {"pnl", "p&l", "profit", "loss", "today", "week", "month", "daily"}
_STRATEGY_KEYWORDS = {"strategy", "orb", "vwap", "momentum", "win rate", "performance"}
_MARKET_KEYWORDS = {"market", "nifty", "bank nifty", "vix", "sector", "mood", "trend"}
_GOAL_KEYWORDS = {"goal", "target", "crore", "milestone", "progress", "projection"}


async def chat(
    question: str,
    mode: str = "paper",
    conversation_history: list[dict] | None = None,
) -> ChatResponse:
    """
    Answer a natural language question about the trader's data.
    """
    q_lower = question.lower()

    # Determine which context to load based on keywords
    context_data: dict = {}

    needs_portfolio = any(kw in q_lower for kw in _PORTFOLIO_KEYWORDS)
    needs_trades = any(kw in q_lower for kw in _TRADE_KEYWORDS)
    needs_pnl = any(kw in q_lower for kw in _PNL_KEYWORDS)
    needs_strategy = any(kw in q_lower for kw in _STRATEGY_KEYWORDS)
    needs_market = any(kw in q_lower for kw in _MARKET_KEYWORDS)
    needs_goal = any(kw in q_lower for kw in _GOAL_KEYWORDS)

    # If no specific keywords, load a broad context
    if not any([needs_portfolio, needs_trades, needs_pnl, needs_strategy, needs_market, needs_goal]):
        needs_portfolio = True
        needs_trades = True
        needs_pnl = True

    # Load requested context
    if needs_portfolio:
        context_data["portfolio_summary"] = await _get_portfolio_summary(mode)
        context_data["open_positions"] = await _get_open_positions(mode)

    if needs_trades:
        context_data["recent_trades"] = await _get_recent_trades(mode)

    if needs_pnl:
        context_data["daily_pnl"] = await _get_daily_pnl(mode)

    if needs_strategy:
        context_data["strategy_stats"] = await _get_strategy_stats(mode)

    if needs_market:
        context_data["market_overview"] = await _get_market_overview()

    if needs_goal:
        context_data["goal_progress"] = await _get_goal_progress()

    # Call LLM
    user_prompt, system_prompt = build_copilot_prompt(
        question=question,
        context_data=context_data,
        conversation_history=conversation_history,
    )

    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=1000,
        temperature=0.4,
    )

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {
            "reply": response.content,
            "context_used": list(context_data.keys()),
            "suggestions": [],
        }

    return ChatResponse(
        reply=parsed.get("reply", response.content),
        context_used=parsed.get("context_used", list(context_data.keys())),
        suggestions=parsed.get("suggestions", []),
    )


# ---------------------------------------------------------------------------
# Context retrieval helpers
# ---------------------------------------------------------------------------
async def _get_portfolio_summary(mode: str) -> dict:
    """Load portfolio summary from DB."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade, DailyPnl
        from sqlalchemy import select, func

        factory = get_session_factory()
        today = date.today()
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)

        async with factory() as session:
            # Open positions count
            open_count = await session.execute(
                select(func.count(Trade.id)).where(
                    Trade.mode == mode, Trade.status == "OPEN"
                )
            )

            # Today's P&L
            today_pnl = await session.execute(
                select(func.coalesce(func.sum(Trade.pnl), 0)).where(
                    Trade.mode == mode,
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    func.date(Trade.exit_time) == today,
                )
            )

            # Week P&L
            week_pnl = await session.execute(
                select(func.coalesce(func.sum(Trade.pnl), 0)).where(
                    Trade.mode == mode,
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    func.date(Trade.exit_time) >= week_start,
                )
            )

            # Month P&L
            month_pnl = await session.execute(
                select(func.coalesce(func.sum(Trade.pnl), 0)).where(
                    Trade.mode == mode,
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    func.date(Trade.exit_time) >= month_start,
                )
            )

        # Capital from settings
        from backend.db.crud.settings import get_setting
        capital_key = f"{mode}_capital"
        capital = float(await get_setting(capital_key) or 10000)

        return {
            "mode": mode,
            "capital": capital,
            "open_positions": open_count.scalar() or 0,
            "today_pnl": float(today_pnl.scalar() or 0),
            "today_pnl_pct": round(float(today_pnl.scalar() or 0) / capital * 100, 2) if capital else 0,
            "week_pnl": float(week_pnl.scalar() or 0),
            "month_pnl": float(month_pnl.scalar() or 0),
        }
    except Exception:
        logger.debug("Could not load portfolio summary", exc_info=True)
        return {"mode": mode, "capital": 0, "error": "Could not load portfolio data"}


async def _get_open_positions(mode: str) -> list[dict]:
    """Load open positions."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(Trade).where(Trade.mode == mode, Trade.status == "OPEN")
            )
            trades = result.scalars().all()

        return [
            {
                "symbol": t.symbol,
                "side": t.side,
                "quantity": t.quantity,
                "entry_price": float(t.entry_price or 0),
                "stop_loss": float(t.stop_loss or 0),
                "target": float(t.target or 0),
                "strategy": t.strategy,
                "current_price": 0,  # Would need live quote
                "unrealized_pnl": 0,
            }
            for t in trades
        ]
    except Exception:
        logger.debug("Could not load open positions", exc_info=True)
        return []


async def _get_recent_trades(mode: str, limit: int = 10) -> list[dict]:
    """Load recent closed trades."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(Trade)
                .where(
                    Trade.mode == mode,
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                )
                .order_by(Trade.exit_time.desc())
                .limit(limit)
            )
            trades = result.scalars().all()

        return [
            {
                "trade_id": t.trade_id,
                "symbol": t.symbol,
                "strategy": t.strategy,
                "side": t.side,
                "entry_time": str(t.entry_time) if t.entry_time else "?",
                "pnl": float(t.pnl or 0),
                "pnl_pct": float(t.pnl_pct or 0),
                "exit_reason": t.exit_reason or "unknown",
            }
            for t in trades
        ]
    except Exception:
        logger.debug("Could not load recent trades", exc_info=True)
        return []


async def _get_daily_pnl(mode: str, days: int = 7) -> list[dict]:
    """Load daily P&L history."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import DailyPnl
        from sqlalchemy import select

        factory = get_session_factory()
        start = date.today() - timedelta(days=days)

        async with factory() as session:
            result = await session.execute(
                select(DailyPnl)
                .where(DailyPnl.date >= start)
                .order_by(DailyPnl.date.desc())
            )
            rows = result.scalars().all()

        pnl_field = "paper_pnl" if mode == "paper" else "live_pnl"
        trades_field = "paper_trades" if mode == "paper" else "live_trades"
        wins_field = "paper_wins" if mode == "paper" else "live_wins"

        return [
            {
                "date": str(r.date),
                "pnl": float(getattr(r, pnl_field, 0) or 0),
                "trades": getattr(r, trades_field, 0) or 0,
                "wins": getattr(r, wins_field, 0) or 0,
                "losses": (getattr(r, trades_field, 0) or 0) - (getattr(r, wins_field, 0) or 0),
            }
            for r in rows
        ]
    except Exception:
        logger.debug("Could not load daily P&L", exc_info=True)
        return []


async def _get_strategy_stats(mode: str) -> list[dict]:
    """Load per-strategy statistics."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Strategy, Trade
        from sqlalchemy import select, func

        factory = get_session_factory()
        async with factory() as session:
            strats = await session.execute(select(Strategy))
            strategies = strats.scalars().all()

            results = []
            for s in strategies:
                stat = await session.execute(
                    select(
                        func.count(Trade.id).label("total"),
                        func.sum(
                            func.case((Trade.pnl > 0, 1), else_=0)
                        ).label("wins"),
                        func.coalesce(func.sum(Trade.pnl), 0).label("pnl"),
                    ).where(
                        Trade.strategy == s.name,
                        Trade.mode == mode,
                        Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    )
                )
                row = stat.one()
                total = row.total or 0
                wins = int(row.wins or 0)
                results.append({
                    "name": s.name,
                    "total_trades": total,
                    "win_rate": (wins / total * 100) if total else 0,
                    "total_pnl": float(row.pnl or 0),
                    "enabled": (
                        s.paper_enabled if mode == "paper" else s.live_enabled
                    ) if hasattr(s, "paper_enabled") else True,
                })

        return results
    except Exception:
        logger.debug("Could not load strategy stats", exc_info=True)
        return []


async def _get_market_overview() -> dict:
    """Load current market snapshot."""
    try:
        from backend.data.fetcher import MarketDataFetcher

        fetcher = MarketDataFetcher()
        nifty = await fetcher.get_quote("NIFTY 50")
        bn = await fetcher.get_quote("NIFTY BANK")

        overview = {
            "nifty": nifty.get("close", "N/A") if nifty else "N/A",
            "nifty_change": nifty.get("change_pct", "N/A") if nifty else "N/A",
            "bank_nifty": bn.get("close", "N/A") if bn else "N/A",
            "bank_nifty_change": bn.get("change_pct", "N/A") if bn else "N/A",
        }

        vix = await fetcher.get_quote("INDIA VIX")
        if vix:
            overview["vix"] = vix.get("close", "N/A")

        # Check for cached briefing mood
        from backend.cache.factory import get_cache
        cache = get_cache()
        mood = await cache.get(f"llm:briefing:{date.today()}")
        if mood and isinstance(mood, dict):
            overview["mood"] = mood.get("mood", "N/A")

        return overview
    except Exception:
        logger.debug("Could not load market overview", exc_info=True)
        return {}


async def _get_goal_progress() -> dict:
    """Load goal tracking data."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Goal
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(Goal).order_by(Goal.id.desc()).limit(1)
            )
            goal = result.scalar_one_or_none()

        if not goal:
            return {}

        return {
            "target": float(goal.target_amount or 0),
            "current": float(goal.current_paper_capital or 0),
            "progress_pct": float(goal.progress_pct or 0),
            "estimated_completion": str(goal.estimated_completion) if goal.estimated_completion else "N/A",
        }
    except Exception:
        logger.debug("Could not load goal progress", exc_info=True)
        return {}
