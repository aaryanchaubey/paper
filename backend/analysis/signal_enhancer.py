"""
F2 — AI signal confidence scoring service.

Reviews each strategy signal before execution and adjusts confidence
based on market context, recent performance, and news sentiment.
"""
import json
import logging

from backend.llm.base import SignalScore
from backend.llm.factory import get_llm_client
from backend.prompts.signal_validation import build_signal_validation_prompt

logger = logging.getLogger(__name__)


async def score_signal(signal_data: dict) -> SignalScore:
    """
    AI-enhanced signal confidence scoring.

    ``signal_data`` should contain:
        symbol, strategy, side, entry_price, stop_loss, target,
        original_confidence, timeframe
    Optionally: market_context, recent_strategy_performance,
        recent_symbol_trades, scanner_rank, gap_pct, volume_ratio
    """
    symbol = signal_data.get("symbol", "UNKNOWN")
    strategy = signal_data.get("strategy", "unknown")
    original_confidence = float(signal_data.get("original_confidence", 0.5))

    # Try to enrich with recent performance data
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select, func

        factory = get_session_factory()
        async with factory() as session:
            # Last 10 trades for this strategy
            strat_result = await session.execute(
                select(Trade)
                .where(
                    Trade.strategy == strategy,
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                )
                .order_by(Trade.exit_time.desc())
                .limit(10)
            )
            strat_trades = strat_result.scalars().all()

            # Recent trades on same symbol
            sym_result = await session.execute(
                select(Trade)
                .where(
                    Trade.symbol == symbol,
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                )
                .order_by(Trade.exit_time.desc())
                .limit(5)
            )
            sym_trades = sym_result.scalars().all()

        if strat_trades:
            wins = sum(1 for t in strat_trades if (t.pnl or 0) > 0)
            total_pnl = sum(float(t.pnl or 0) for t in strat_trades)
            signal_data["recent_strategy_performance"] = {
                "win_rate_last_10": wins / len(strat_trades) * 100,
                "pnl_last_10": total_pnl,
            }

        if sym_trades:
            signal_data["recent_symbol_trades"] = [
                {
                    "pnl": float(t.pnl or 0),
                    "exit_reason": t.exit_reason or "unknown",
                }
                for t in sym_trades
            ]
    except Exception:
        logger.debug("Could not enrich signal data from DB", exc_info=True)

    # Try to get market context
    try:
        from backend.cache.factory import get_cache

        cache = get_cache()
        vix = await cache.get("market:vix")
        nifty = await cache.get("market:nifty_change")
        if vix or nifty:
            signal_data.setdefault("market_context", {})
            if vix:
                signal_data["market_context"]["vix"] = vix
            if nifty:
                signal_data["market_context"]["nifty_change_pct"] = nifty
    except Exception:
        pass

    # Call LLM
    user_prompt, system_prompt = build_signal_validation_prompt(signal_data)
    client = get_llm_client()
    response = await client.complete(
        prompt=user_prompt,
        system=system_prompt,
        max_tokens=500,
        temperature=0.2,
    )

    try:
        parsed = json.loads(response.content)
    except json.JSONDecodeError:
        parsed = {}

    return SignalScore(
        symbol=symbol,
        strategy=strategy,
        original_confidence=original_confidence,
        ai_confidence=float(parsed.get("ai_confidence", original_confidence)),
        adjustment_reason=parsed.get("adjustment_reason", ""),
        market_context=parsed.get("market_context", ""),
        risk_factors=parsed.get("risk_factors", []),
        recommendation=parsed.get("recommendation", "PROCEED"),
    )
