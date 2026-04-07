"""
Strategy Execution Engine — the core trading loop.

Called by the scheduler every 5 minutes during market hours.
Orchestrates: strategy scan → risk validation → order execution → DB persist → WS broadcast.

This is the file scheduler.py imports as:
    from backend.strategies.engine import run_all_strategies
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from backend.brokers.factory import get_broker
from backend.core.events import event_bus
from backend.core.order_manager import OrderManager
from backend.core.risk_manager import RiskManager
from backend.db.factory import get_session_factory
from backend.db.models import Setting, Strategy as StrategyModel, Trade
from backend.strategies.base import BaseStrategy
from backend.strategies.registry import get_strategy_class

logger = logging.getLogger(__name__)

# Cache instantiated strategies so params persist across ticks
_strategy_instances: dict[str, BaseStrategy] = {}


def _get_strategy_instance(name: str, params: dict | None) -> BaseStrategy:
    """Return a cached strategy instance, recreating if params changed."""
    if name not in _strategy_instances:
        cls = get_strategy_class(name)
        _strategy_instances[name] = cls(params)
    return _strategy_instances[name]


def reset_strategy_instance(name: str) -> None:
    """Force re-creation on next tick (called when params are updated via API)."""
    _strategy_instances.pop(name, None)


# ---------------------------------------------------------------------------
# Main entry point (called by scheduler)
# ---------------------------------------------------------------------------

async def run_all_strategies() -> None:
    """
    Execute all enabled strategies for both paper and live modes.

    Flow per mode:
    1. Load enabled strategies from DB
    2. Fetch market data for watchlist symbols
    3. Run each strategy's scan()
    4. Validate signals through RiskManager
    5. Execute approved signals via OrderManager
    6. Broadcast events via WebSocket
    """
    factory = get_session_factory()

    pnl_snapshot: dict = {}
    for mode in ("paper", "live"):
        try:
            async with factory() as session:
                await _run_strategies_for_mode(mode, session)
                await session.commit()

            # Collect P&L for broadcast
            try:
                broker = get_broker(mode)
                pnl_data = await broker.get_pnl()
                pnl_snapshot[f"{mode}_pnl"] = pnl_data.get("total_pnl", 0)
                pnl_snapshot[f"{mode}_pnl_pct"] = 0.0
                pnl_snapshot[f"{mode}_capital"] = pnl_data.get("capital", 0)
                initial = pnl_data.get("initial_capital", 0)
                if initial > 0:
                    pnl_snapshot[f"{mode}_pnl_pct"] = round(
                        (pnl_data.get("total_pnl", 0) / initial) * 100, 2
                    )
            except Exception:
                pass
        except Exception:
            logger.exception("Strategy engine failed for mode=%s", mode)

    # Broadcast pnl_update to all connected WebSocket clients
    if pnl_snapshot:
        await event_bus.publish("pnl_update", {
            "_event": "pnl_update",
            "paper_pnl": pnl_snapshot.get("paper_pnl", 0),
            "paper_pnl_pct": pnl_snapshot.get("paper_pnl_pct", 0),
            "paper_capital": pnl_snapshot.get("paper_capital", 0),
            "live_pnl": pnl_snapshot.get("live_pnl", 0),
            "live_pnl_pct": pnl_snapshot.get("live_pnl_pct", 0),
            "live_capital": pnl_snapshot.get("live_capital", 0),
        })


async def _run_strategies_for_mode(mode: str, session) -> None:
    """Run all enabled strategies for a single mode."""
    # 1. Load enabled strategies
    enabled_field = (
        StrategyModel.paper_enabled if mode == "paper" else StrategyModel.live_enabled
    )
    result = await session.execute(
        select(StrategyModel).where(enabled_field == True)  # noqa: E712
    )
    strategies = list(result.scalars().all())
    if not strategies:
        return

    # 2. Load risk settings from DB
    risk_manager = await _build_risk_manager(session, mode)

    # 3. Get broker
    try:
        broker = get_broker(mode)
    except Exception:
        logger.warning("No broker available for mode=%s, skipping", mode)
        return

    # 4. Update risk manager with current broker state
    try:
        pnl_data = await broker.get_pnl()
        risk_manager.update_capital(pnl_data.get("capital", risk_manager.capital))
    except Exception:
        pass

    # 4b. Run Capital Allocator (POC 3) — compute per-strategy allocation
    allocation_plan = None
    try:
        from backend.core.capital_allocator import (
            CapitalAllocator,
            build_market_context,
            build_strategy_performances,
            get_current_drawdown,
        )
        market_ctx = await build_market_context()
        strat_perfs = await build_strategy_performances(mode)
        drawdown = await get_current_drawdown(mode)
        positions = await broker.get_positions()

        allocator = CapitalAllocator(
            total_capital=risk_manager.capital,
            mode=mode,
        )
        allocation_plan = await allocator.compute_allocation(
            strategies=strat_perfs,
            market_context=market_ctx,
            current_drawdown_pct=drawdown,
            open_position_count=len(positions),
        )
        # Apply allocation: update risk manager with regime-adjusted limits
        if allocation_plan.drawdown_scale < 1.0:
            risk_manager.max_capital_per_trade_pct *= allocation_plan.drawdown_scale
        logger.debug(
            "Capital allocation [%s]: regime=%s, available=%.0f, scale=%.2f, method=%s",
            mode, allocation_plan.regime, allocation_plan.available_capital,
            allocation_plan.drawdown_scale, allocation_plan.sizing_method,
        )
    except Exception:
        logger.debug("Capital allocator skipped for mode=%s", mode, exc_info=True)

    positions = await broker.get_positions()
    risk_manager.update_positions(len(positions))

    # 5. Fetch market data for all relevant symbols
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    all_symbols = set()
    for strat_row in strategies:
        params = strat_row.params or {}
        allowed = params.get("allowed_symbols", [])
        if allowed:
            all_symbols.update(allowed)

    # If no symbols configured, use scanner cache
    if not all_symbols:
        from backend.cache.factory import get_cache
        cache = get_cache()
        cached_candidates = await cache.get("scanner:premarket_candidates")
        if cached_candidates:
            all_symbols = {c["symbol"] for c in cached_candidates[:20]}
        else:
            logger.debug("No symbols to scan for mode=%s", mode)
            return

    market_data = await _fetch_market_data(fetcher, list(all_symbols))

    # 6. Run each strategy
    order_manager = OrderManager(broker=broker, risk_manager=risk_manager, mode=mode)

    for strat_row in strategies:
        try:
            instance = _get_strategy_instance(strat_row.name, strat_row.params)
            params = strat_row.params or {}
            symbols = params.get("allowed_symbols", list(all_symbols))

            signals = await instance.scan(symbols, market_data)

            for signal in signals:
                # AI signal enhancement — adjust confidence if LLM is available
                try:
                    from backend.analysis.signal_enhancer import score_signal
                    score_data = {
                        "symbol": signal.symbol,
                        "strategy": signal.strategy,
                        "side": signal.action,
                        "entry_price": signal.price,
                        "stop_loss": signal.stop_loss or 0,
                        "target": signal.target or 0,
                        "original_confidence": signal.confidence,
                    }
                    ai_score = await score_signal(score_data)
                    if ai_score and hasattr(ai_score, 'ai_confidence'):
                        signal.confidence = ai_score.ai_confidence
                        logger.debug(
                            "AI enhanced confidence for %s %s: %.2f -> %.2f (%s)",
                            signal.action, signal.symbol,
                            score_data["original_confidence"], signal.confidence,
                            ai_score.recommendation,
                        )
                except Exception:
                    pass  # AI enhancement is best-effort; original confidence used

                # Publish signal_generated event (WS + signal cache via event bus)
                signal_dict = {
                    "_event": "signal_generated",
                    "id": uuid.uuid4().hex[:12],
                    "time": signal.timestamp.isoformat(),
                    "symbol": signal.symbol,
                    "strategy": signal.strategy,
                    "action": signal.action,
                    "price": signal.price,
                    "confidence": signal.confidence,
                    "reason": signal.reason,
                    "stop_loss": signal.stop_loss,
                    "target": signal.target,
                    "mode": mode,
                }
                await event_bus.publish("signal_generated", signal_dict)

                # Execute through order manager (it publishes trade_opened via event bus)
                trade_result = await order_manager.execute_signal(signal, session)

                if trade_result:
                    logger.info(
                        "Signal executed [%s]: %s %s %s @ %.2f (conf=%.2f)",
                        mode, signal.action, signal.symbol,
                        strat_row.name, signal.price, signal.confidence,
                    )
                else:
                    # Publish signal_rejected event
                    risk_result = risk_manager.validate_signal(signal)
                    severity = "warning" if signal.confidence >= 0.5 else "info"
                    if "circuit breaker" in (risk_result.reason or "").lower():
                        severity = "critical"
                    await event_bus.publish("signal_rejected", {
                        "_event": "risk_alert",
                        "type": "signal_rejected",
                        "message": f"{signal.action} {signal.symbol} rejected: {risk_result.reason}",
                        "severity": severity,
                    })
                    logger.debug(
                        "Signal rejected [%s]: %s %s %s (conf=%.2f)",
                        mode, signal.action, signal.symbol,
                        strat_row.name, signal.confidence,
                    )

        except Exception:
            logger.exception("Strategy %s scan failed for mode=%s", strat_row.name, mode)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _build_risk_manager(session, mode: str) -> RiskManager:
    """Build a RiskManager with settings loaded from the DB."""
    settings: dict[str, str] = {}
    result = await session.execute(select(Setting))
    for s in result.scalars().all():
        settings[s.key] = s.value or ""

    capital_key = f"{mode}_capital"
    capital = float(settings.get(capital_key, "10000"))

    return RiskManager(
        max_daily_loss_pct=float(settings.get("max_daily_loss_pct", "0.5")),
        max_positions=int(float(settings.get("max_positions", "3"))),
        max_capital_per_trade_pct=20.0,
        risk_per_trade_pct=float(settings.get("risk_per_trade_pct", "1.0")),
        min_signal_confidence=float(settings.get("min_signal_confidence", "0.60")),
        capital=capital,
        initial_capital=capital,
    )


async def _fetch_market_data(
    fetcher, symbols: list[str]
) -> dict[str, dict]:
    """Fetch quotes + OHLCV for all symbols and build the market_data dict."""
    import asyncio

    market_data: dict[str, dict] = {}

    async def _fetch_one(symbol: str) -> None:
        try:
            quote = await fetcher.get_quote(symbol)
            candles_15m = await fetcher.get_ohlcv(symbol, "15m", 5)

            ltp = quote.get("price", 0)
            prev_close = quote.get("prev_close", 0)
            volume = quote.get("volume", 0)

            # Build opening range from first 15m candle if available
            opening_range_high = 0.0
            opening_range_low = 0.0
            if candles_15m:
                first_candle = candles_15m[0]
                opening_range_high = first_candle.get("high", 0)
                opening_range_low = first_candle.get("low", 0)

            # Approximate VWAP from available candles
            vwap = ltp  # simplified; full VWAP requires tick data
            if candles_15m and len(candles_15m) >= 2:
                total_pv = sum(
                    c.get("close", 0) * c.get("volume", 1) for c in candles_15m
                )
                total_v = sum(c.get("volume", 1) for c in candles_15m)
                if total_v > 0:
                    vwap = total_pv / total_v

            # Avg volume (20-day)
            avg_volume = volume  # fallback
            candles_1d = await fetcher.get_ohlcv(symbol, "1d", 25)
            if candles_1d and len(candles_1d) >= 5:
                vols = [c["volume"] for c in candles_1d[:-1] if c["volume"] > 0]
                if vols:
                    avg_volume = sum(vols[-20:]) / len(vols[-20:])

            market_data[symbol] = {
                "ltp": ltp,
                "price": ltp,
                "open": candles_15m[0].get("open", ltp) if candles_15m else ltp,
                "prev_close": prev_close,
                "close": prev_close,
                "volume": volume,
                "avg_volume": avg_volume,
                "vwap": round(vwap, 2),
                "opening_range_high": opening_range_high,
                "opening_range_low": opening_range_low,
                "rsi": 50.0,  # placeholder — full RSI requires indicators module
            }

            # Compute RSI if we have enough daily data
            if candles_1d and len(candles_1d) >= 16:
                try:
                    import pandas as pd
                    from backend.data.indicators import TechnicalIndicators

                    df = pd.DataFrame(candles_1d)
                    df.columns = [c.lower() for c in df.columns]
                    rsi_series = TechnicalIndicators.rsi(df["close"], period=14)
                    rsi_val = float(rsi_series.iloc[-1])
                    if not pd.isna(rsi_val) and rsi_val > 0:
                        market_data[symbol]["rsi"] = round(rsi_val, 2)
                except Exception:
                    pass

        except Exception as exc:
            logger.debug("Failed to fetch market data for %s: %s", symbol, exc)

    # Fetch concurrently with a semaphore
    sem = asyncio.Semaphore(10)

    async def _guarded(sym: str) -> None:
        async with sem:
            await _fetch_one(sym)

    await asyncio.gather(*[_guarded(s) for s in symbols], return_exceptions=True)
    return market_data
