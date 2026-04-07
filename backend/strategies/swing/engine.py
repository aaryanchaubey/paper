"""
Swing Strategy Execution Engine — runs daily (not every 5 minutes like intraday).

Called by scheduler at specific times:
- 15:35 IST (after market close) — scan for next-day entries
- 09:20 IST (at market open) — execute pending swing entries

Differences from intraday engine:
- Uses daily candle data (not 5m/15m)
- Computes EMA, RSI, ADX, BB, ATR on daily timeframe
- Positions are NOT auto-closed at EOD
- Uses delivery brokerage (not intraday)
"""
from __future__ import annotations

import asyncio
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
from backend.strategies.swing.base import BaseSwingStrategy
from backend.strategies.swing.trend_following import TrendFollowingStrategy
from backend.strategies.swing.pullback import PullbackStrategy
from backend.strategies.swing.breakout import BreakoutContinuationStrategy

logger = logging.getLogger(__name__)

SWING_STRATEGIES: dict[str, type[BaseSwingStrategy]] = {
    "swingtrend": TrendFollowingStrategy,
    "swingpullback": PullbackStrategy,
    "swingbreakout": BreakoutContinuationStrategy,
}


async def run_swing_scan() -> None:
    """
    Run all enabled swing strategies. Called daily after market close.

    Scans Nifty 100 stocks on daily timeframe for swing setups.
    """
    factory = get_session_factory()

    for mode in ("paper", "live"):
        try:
            async with factory() as session:
                await _scan_swing_for_mode(mode, session)
                await session.commit()
        except Exception:
            logger.exception("Swing scan failed for mode=%s", mode)


async def _scan_swing_for_mode(mode: str, session) -> None:
    """Run swing strategy scan for a single mode."""
    # Load enabled swing strategies from DB
    result = await session.execute(select(StrategyModel))
    all_strategies = list(result.scalars().all())

    enabled = []
    for s in all_strategies:
        name_lower = s.name.lower()
        if name_lower in SWING_STRATEGIES:
            is_enabled = s.paper_enabled if mode == "paper" else s.live_enabled
            if is_enabled:
                enabled.append(s)

    if not enabled:
        logger.debug("No enabled swing strategies for mode=%s", mode)
        return

    # Build risk manager
    settings: dict[str, str] = {}
    result = await session.execute(select(Setting))
    for s in result.scalars().all():
        settings[s.key] = s.value or ""

    capital_key = f"{mode}_capital"
    capital = float(settings.get(capital_key, "10000"))

    risk_manager = RiskManager(
        max_daily_loss_pct=float(settings.get("max_daily_loss_pct", "0.5")),
        max_positions=int(float(settings.get("max_positions", "3"))),
        max_capital_per_trade_pct=20.0,
        risk_per_trade_pct=float(settings.get("risk_per_trade_pct", "1.0")),
        min_signal_confidence=float(settings.get("min_signal_confidence", "0.60")),
        capital=capital,
        initial_capital=capital,
    )

    # Get broker
    try:
        broker = get_broker(mode)
        pnl_data = await broker.get_pnl()
        risk_manager.update_capital(pnl_data.get("capital", capital))
    except Exception:
        pass

    positions = await broker.get_positions() if broker else []
    risk_manager.update_positions(len(positions))

    # Fetch daily market data for all Nifty 100 symbols
    market_data = await _fetch_daily_market_data()

    order_manager = OrderManager(broker=broker, risk_manager=risk_manager, mode=mode)

    for strat_row in enabled:
        try:
            cls = SWING_STRATEGIES.get(strat_row.name.lower())
            if cls is None:
                continue
            instance = cls(strat_row.params)

            symbols = list(market_data.keys())
            signals = await instance.scan(symbols, market_data)

            for signal in signals:
                # Publish signal
                await event_bus.publish("signal_generated", {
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
                })

                # Execute
                trade_result = await order_manager.execute_signal(signal, session)
                if trade_result:
                    logger.info(
                        "Swing signal executed [%s]: %s %s %s @ %.2f",
                        mode, signal.action, signal.symbol,
                        strat_row.name, signal.price,
                    )

        except Exception:
            logger.exception("Swing strategy %s failed for mode=%s", strat_row.name, mode)


async def check_swing_exits() -> None:
    """
    Check all open swing positions for exit conditions.
    Called daily (or multiple times per day for trailing stop updates).

    Unlike intraday, does NOT auto-close at EOD.
    """
    factory = get_session_factory()

    for mode in ("paper", "live"):
        try:
            async with factory() as session:
                result = await session.execute(
                    select(Trade).where(
                        Trade.mode == mode,
                        Trade.status == "open",
                        Trade.strategy.in_(list(SWING_STRATEGIES.keys()) + [s.title() for s in SWING_STRATEGIES]),
                    )
                )
                open_trades = list(result.scalars().all())

                if not open_trades:
                    continue

                try:
                    broker = get_broker(mode)
                except Exception:
                    continue

                rm = RiskManager()
                order_mgr = OrderManager(broker=broker, risk_manager=rm, mode=mode)

                from backend.data.fetcher import MarketDataFetcher
                fetcher = MarketDataFetcher()

                for trade in open_trades:
                    try:
                        quote = await fetcher.get_quote(trade.symbol)
                        price = quote.get("price", 0)
                        if price <= 0:
                            continue

                        # Get the strategy instance for exit logic
                        cls = SWING_STRATEGIES.get(trade.strategy.lower() if trade.strategy else "")
                        if cls is None:
                            # Try to match by prefix
                            for key, strategy_cls in SWING_STRATEGIES.items():
                                if trade.strategy and trade.strategy.lower().startswith("swing"):
                                    cls = strategy_cls
                                    break
                        if cls is None:
                            continue

                        instance = cls()
                        position = {
                            "symbol": trade.symbol,
                            "side": trade.side,
                            "entry_price": float(trade.entry_price or 0),
                            "stop_loss": float(trade.stop_loss or 0),
                            "target": float(trade.target or 0),
                            "quantity": trade.quantity,
                            "entry_time": trade.entry_time.isoformat() if trade.entry_time else "",
                        }

                        should_exit, reason = await instance.should_exit(position, price)
                        if should_exit:
                            exit_reason = reason.split(" at ")[0].lower().replace(" ", "_") if reason else "swing_exit"
                            closed = await order_mgr.close_trade(
                                trade_id=trade.trade_id,
                                exit_price=price,
                                exit_reason=exit_reason,
                                db=session,
                            )
                            if closed:
                                logger.info(
                                    "Swing exit [%s]: %s %s @ %.2f (%s) pnl=%.2f",
                                    mode, trade.trade_id, trade.symbol, price,
                                    reason, closed.get("net_pnl", 0),
                                )

                    except Exception as exc:
                        logger.warning("Swing exit check error %s: %s", trade.symbol, exc)

                await session.commit()
        except Exception:
            logger.exception("Swing exit check failed for mode=%s", mode)


async def _fetch_daily_market_data() -> dict[str, dict]:
    """Fetch daily OHLCV + indicators for all Nifty 100 symbols."""
    from backend.data.fetcher import MarketDataFetcher
    from backend.data.scanner import NIFTY_100

    fetcher = MarketDataFetcher()
    market_data: dict[str, dict] = {}
    sem = asyncio.Semaphore(10)

    async def _fetch_one(symbol: str) -> None:
        async with sem:
            try:
                # Get quote
                quote = await fetcher.get_quote(symbol)
                ltp = quote.get("price", 0)
                if ltp <= 0:
                    return

                # Get daily candles for indicators
                candles = await fetcher.get_ohlcv(symbol, "1d", 60)
                if not candles or len(candles) < 30:
                    return

                import pandas as pd
                from backend.data.indicators import TechnicalIndicators

                df = pd.DataFrame(candles)
                df.columns = [c.lower() for c in df.columns]

                # Compute indicators
                ema_20 = TechnicalIndicators.ema(df["close"], period=20)
                ema_50 = TechnicalIndicators.ema(df["close"], period=50)
                ema_200 = TechnicalIndicators.ema(df["close"], period=200) if len(df) >= 200 else pd.Series([0])
                rsi = TechnicalIndicators.rsi(df["close"], period=14)
                atr_series = TechnicalIndicators.atr(df, period=14)
                adx_data = TechnicalIndicators.adx(df, period=14)
                bb = TechnicalIndicators.bollinger_bands(df["close"], period=20, std_dev=2)

                # Extract latest values
                adx_val = 0
                if isinstance(adx_data, dict) and "adx" in adx_data:
                    adx_series = adx_data["adx"]
                    adx_val = float(adx_series.iloc[-1]) if hasattr(adx_series, 'iloc') else 0

                atr_val = float(atr_series.iloc[-1]) if hasattr(atr_series, 'iloc') else (float(atr_series) if atr_series else 0)

                # Volume average
                vols = [c["volume"] for c in candles[:-1] if c.get("volume", 0) > 0]
                avg_vol = sum(vols[-20:]) / len(vols[-20:]) if vols else 1

                # Recent highs/lows
                recent_highs = [c["high"] for c in candles[-20:]]
                recent_lows = [c["low"] for c in candles[-5:]]

                market_data[symbol] = {
                    "ltp": ltp,
                    "close": ltp,
                    "open": quote.get("open", candles[-1].get("open", ltp)),
                    "prev_close": quote.get("prev_close", 0),
                    "volume": quote.get("volume", 0),
                    "avg_volume": avg_vol,
                    "high": candles[-1].get("high", ltp),
                    "low": candles[-1].get("low", ltp),
                    "prev_high": candles[-2].get("high", ltp) if len(candles) >= 2 else ltp,
                    "prev_low": candles[-2].get("low", ltp) if len(candles) >= 2 else ltp,
                    "high_20d": max(recent_highs) if recent_highs else ltp,
                    "low_5d": min(recent_lows) if recent_lows else ltp,
                    "high_52w": quote.get("high_52w", max(c["high"] for c in candles)),
                    "rsi": float(rsi.iloc[-1]) if hasattr(rsi, 'iloc') and not pd.isna(rsi.iloc[-1]) else 50,
                    "adx": adx_val,
                    "atr": atr_val,
                    "ema_20": float(ema_20.iloc[-1]) if hasattr(ema_20, 'iloc') else 0,
                    "ema_50": float(ema_50.iloc[-1]) if hasattr(ema_50, 'iloc') else 0,
                    "ema_200": float(ema_200.iloc[-1]) if hasattr(ema_200, 'iloc') and len(ema_200) > 0 else 0,
                    "ema_fast": float(ema_20.iloc[-1]) if hasattr(ema_20, 'iloc') else 0,
                    "ema_slow": float(ema_50.iloc[-1]) if hasattr(ema_50, 'iloc') else 0,
                    "bb_upper": float(bb["upper"].iloc[-1]) if isinstance(bb, dict) and hasattr(bb.get("upper", 0), 'iloc') else 0,
                    "bb_lower": float(bb["lower"].iloc[-1]) if isinstance(bb, dict) and hasattr(bb.get("lower", 0), 'iloc') else 0,
                    "bb_middle": float(bb["middle"].iloc[-1]) if isinstance(bb, dict) and hasattr(bb.get("middle", 0), 'iloc') else 0,
                }
            except Exception:
                pass

    await asyncio.gather(*[_fetch_one(s) for s in NIFTY_100[:50]], return_exceptions=True)
    return market_data
