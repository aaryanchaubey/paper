"""
AI Insights engine — high-level API that orchestrates prompts + LLM client.

This is the service layer that the API routes call. It handles:
- Gathering context (market data, trade history) from other modules
- Calling the LLM client with the appropriate prompts
- Returning structured results
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from backend.llm.base import DailyBriefing, SentimentResult, TradeReview
from backend.llm.factory import get_llm_client

logger = logging.getLogger(__name__)


async def get_daily_briefing() -> DailyBriefing:
    """
    Generate or retrieve the cached daily market briefing.

    Gathers market context from the data layer and sends it to the LLM.
    """
    market_data: dict = {}

    # Try to pull index data from the data fetcher
    try:
        from backend.data.fetcher import MarketDataFetcher
        fetcher = MarketDataFetcher()

        nifty_quote = await fetcher.get_quote("NIFTY 50")
        if nifty_quote:
            market_data["nifty"] = nifty_quote

        bn_quote = await fetcher.get_quote("NIFTY BANK")
        if bn_quote:
            market_data["bank_nifty"] = bn_quote
    except Exception:
        logger.debug("Could not fetch index data for briefing", exc_info=True)

    # Try to pull scanner results
    try:
        from backend.data.scanner import StockScanner
        scanner = StockScanner()
        from backend.cache.factory import get_cache
        cache = get_cache()

        cached_scan = await cache.get("scanner:premarket")
        if cached_scan:
            market_data["scanner_results"] = cached_scan
    except Exception:
        logger.debug("Could not fetch scanner data for briefing", exc_info=True)

    client = get_llm_client()
    return await client.generate_briefing(market_data)


async def get_sentiment(symbol: str, news: list[str]) -> SentimentResult:
    """
    Analyze sentiment for a given symbol using provided news headlines.
    """
    client = get_llm_client()
    return await client.analyze_sentiment(symbol, news)


async def get_trade_review(trade_id: str) -> Optional[TradeReview]:
    """
    Generate an AI review for a specific closed trade.

    Loads the trade from DB, sends it to the LLM, and returns the review.
    """
    from backend.db.factory import get_session_factory
    from backend.db.models import Trade
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Trade).where(Trade.trade_id == trade_id)
        )
        trade = result.scalar_one_or_none()

    if not trade:
        return None

    trade_dict = {
        "trade_id": trade.trade_id,
        "symbol": trade.symbol,
        "strategy": trade.strategy,
        "side": trade.side,
        "quantity": trade.quantity,
        "entry_price": float(trade.entry_price) if trade.entry_price else 0,
        "exit_price": float(trade.exit_price) if trade.exit_price else 0,
        "stop_loss": float(trade.stop_loss) if trade.stop_loss else 0,
        "target": float(trade.target) if trade.target else 0,
        "pnl": float(trade.pnl) if trade.pnl else 0,
        "pnl_pct": float(trade.pnl_pct) if trade.pnl_pct else 0,
        "exit_reason": trade.exit_reason or "unknown",
        "signal_confidence": float(trade.signal_confidence) if trade.signal_confidence else 0,
    }

    client = get_llm_client()
    return await client.analyze_trade(trade_dict)


async def get_recent_trade_reviews(limit: int = 5) -> list[TradeReview]:
    """
    Generate AI reviews for the most recent closed trades.
    """
    from backend.db.factory import get_session_factory
    from backend.db.models import Trade
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(Trade)
            .where(Trade.status == "closed")
            .order_by(Trade.exit_time.desc())
            .limit(limit)
        )
        trades = result.scalars().all()

    reviews: list[TradeReview] = []
    client = get_llm_client()

    for trade in trades:
        try:
            trade_dict = {
                "trade_id": trade.trade_id,
                "symbol": trade.symbol,
                "strategy": trade.strategy,
                "side": trade.side,
                "quantity": trade.quantity,
                "entry_price": float(trade.entry_price) if trade.entry_price else 0,
                "exit_price": float(trade.exit_price) if trade.exit_price else 0,
                "stop_loss": float(trade.stop_loss) if trade.stop_loss else 0,
                "target": float(trade.target) if trade.target else 0,
                "pnl": float(trade.pnl) if trade.pnl else 0,
                "pnl_pct": float(trade.pnl_pct) if trade.pnl_pct else 0,
                "exit_reason": trade.exit_reason or "unknown",
                "signal_confidence": float(trade.signal_confidence) if trade.signal_confidence else 0,
            }
            review = await client.analyze_trade(trade_dict)
            reviews.append(review)
        except Exception:
            logger.warning("Failed to review trade %s", trade.trade_id, exc_info=True)

    return reviews


async def get_llm_usage() -> dict:
    """
    Return LLM usage statistics (today, this month, all time).
    """
    from backend.db.factory import get_session_factory
    from backend.db.models import LLMLog
    from sqlalchemy import func, select

    factory = get_session_factory()
    today = date.today()
    month_start = today.replace(day=1)

    async with factory() as session:
        # Today's usage
        today_result = await session.execute(
            select(
                func.count(LLMLog.id).label("calls"),
                func.coalesce(func.sum(LLMLog.total_tokens), 0).label("tokens"),
                func.coalesce(func.sum(LLMLog.cost_usd), 0).label("cost"),
            ).where(
                func.date(LLMLog.created_at) == today
            )
        )
        today_row = today_result.one()

        # This month
        month_result = await session.execute(
            select(
                func.count(LLMLog.id).label("calls"),
                func.coalesce(func.sum(LLMLog.total_tokens), 0).label("tokens"),
                func.coalesce(func.sum(LLMLog.cost_usd), 0).label("cost"),
            ).where(
                func.date(LLMLog.created_at) >= month_start
            )
        )
        month_row = month_result.one()

        # Provider breakdown (this month)
        provider_result = await session.execute(
            select(
                LLMLog.provider,
                func.count(LLMLog.id).label("calls"),
                func.coalesce(func.sum(LLMLog.total_tokens), 0).label("tokens"),
                func.coalesce(func.sum(LLMLog.cost_usd), 0).label("cost"),
            )
            .where(func.date(LLMLog.created_at) >= month_start)
            .group_by(LLMLog.provider)
        )
        providers = [
            {
                "provider": row.provider,
                "calls": row.calls,
                "tokens": int(row.tokens),
                "cost_usd": float(row.cost),
            }
            for row in provider_result.all()
        ]

    return {
        "today": {
            "calls": today_row.calls,
            "tokens": int(today_row.tokens),
            "cost_usd": float(today_row.cost),
        },
        "this_month": {
            "calls": month_row.calls,
            "tokens": int(month_row.tokens),
            "cost_usd": float(month_row.cost),
        },
        "providers": providers,
    }
