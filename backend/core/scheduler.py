"""
Market Scheduler — APScheduler-based cron engine for IST market hours.

All jobs run in the asyncio event loop via AsyncIOScheduler.
NO Celery. NO Redis required (uses the pluggable cache layer).

Job table (IST)
───────────────────────────────────────────────────────────────────────
 Job                │ Trigger                  │ Action
────────────────────┼──────────────────────────┼──────────────────────
 pre_market_scan    │ cron  09:00              │ StockScanner.scan_premarket()
 strategy_scan      │ every 5 min  09:30–15:15 │ Run enabled strategies
 position_monitor   │ every 1 min  09:30–15:15 │ Check SL / Target
 eod_close          │ cron  15:15              │ Square off open positions
 eod_summary        │ cron  15:30              │ Record P&L, update capital_history
 goal_update        │ cron  15:35              │ Update goal progress + milestones
 monthly_topup      │ cron  1st of month 06:00 │ Add ₹1 000 top-up to paper capital
───────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timezone, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from backend.cache.factory import get_cache
from backend.core.constants import IST_PYTZ as IST
from backend.core.goal_tracker import GoalTracker
from backend.core.pnl_tracker import PnLTracker
from backend.data.scanner import StockScanner

logger = logging.getLogger(__name__)

# Modes tracked by the scheduler
MODES: list[str] = ["paper", "live"]

# ---------------------------------------------------------------------------
# NSE Holiday Calendar
# ---------------------------------------------------------------------------
# Official NSE market holidays (weekday closures only — weekends are already
# excluded by the weekday() check).  Update this set annually.
# Source: https://www.nseindia.com/resources/exchange-communication-holidays
# ---------------------------------------------------------------------------
NSE_HOLIDAYS: frozenset[date] = frozenset([
    # ── 2025 ────────────────────────────────────────────────────────────────
    date(2025, 2, 26),   # Mahashivratri
    date(2025, 3, 14),   # Holi
    date(2025, 4, 14),   # Dr. Babasaheb Ambedkar Jayanti
    date(2025, 4, 18),   # Good Friday
    date(2025, 5,  1),   # Maharashtra Day
    date(2025, 8, 15),   # Independence Day
    date(2025, 10,  2),  # Gandhi Jayanti
    date(2025, 10, 24),  # Diwali — Laxmi Puja
    date(2025, 11,  5),  # Gurunanak Jayanti (Prakash Utsav)
    date(2025, 12, 25),  # Christmas
    # ── 2026 ────────────────────────────────────────────────────────────────
    date(2026, 1, 26),   # Republic Day
    date(2026, 3,  3),   # Holi (approximate — confirm with NSE)
    date(2026, 4,  3),   # Good Friday (approximate — confirm with NSE)
    date(2026, 4, 14),   # Dr. Babasaheb Ambedkar Jayanti
    date(2026, 5,  1),   # Maharashtra Day
    date(2026, 10,  2),  # Gandhi Jayanti
    date(2026, 12, 25),  # Christmas
])


def is_trading_day(d: date | None = None) -> bool:
    """
    Return True if `d` (defaults to today IST) is an NSE trading day.

    A trading day is a weekday (Mon–Fri) that is NOT in NSE_HOLIDAYS.
    """
    if d is None:
        d = datetime.now(IST).date()
    if d.weekday() >= 5:   # Saturday=5, Sunday=6
        return False
    return d not in NSE_HOLIDAYS


class MarketScheduler:
    """
    Singleton-friendly scheduler wrapper.

    Usage:
        scheduler = MarketScheduler()
        scheduler.start()           # call once at app startup
        await scheduler.shutdown()  # call at app shutdown
    """

    def __init__(self) -> None:
        self._scheduler = AsyncIOScheduler(timezone=IST)
        self._scanner      = StockScanner()
        self._pnl_tracker  = PnLTracker()
        self._goal_tracker = GoalTracker()
        self._cache        = get_cache()
        self._running      = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Register all jobs and start the scheduler."""
        if self._running:
            logger.warning("MarketScheduler is already running — ignoring start()")
            return

        self._register_jobs()
        self._scheduler.start()
        self._running = True
        logger.info("MarketScheduler started (timezone=IST)")

    async def shutdown(self) -> None:
        """Gracefully stop the scheduler."""
        if not self._running:
            return
        self._scheduler.shutdown(wait=False)
        self._running = False
        logger.info("MarketScheduler stopped")

    @property
    def is_running(self) -> bool:
        return self._running

    def get_jobs(self) -> list[dict]:
        """Return a summary of registered jobs (for the /scheduler/status API)."""
        jobs = []
        for job in self._scheduler.get_jobs():
            next_run = job.next_run_time
            jobs.append({
                "id":       job.id,
                "name":     job.name,
                "next_run": next_run.isoformat() if next_run else None,
            })
        return jobs

    # ------------------------------------------------------------------
    # Job registration
    # ------------------------------------------------------------------

    def _register_jobs(self) -> None:
        add = self._scheduler.add_job

        # 1. Pre-market scan — 09:00 IST every weekday
        add(
            self._job_premarket_scan,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=9, minute=0, second=0,
                timezone=IST,
            ),
            id="pre_market_scan",
            name="Pre-market Stock Scanner",
            replace_existing=True,
            misfire_grace_time=300,
        )

        # 2. Strategy scan — every 5 min, Mon–Fri, 09:30–15:15 IST
        add(
            self._job_strategy_scan,
            trigger=IntervalTrigger(
                minutes=5,
                start_date=self._next_market_time(9, 30),
                end_date=None,           # filtered in job body
                timezone=IST,
            ),
            id="strategy_scan",
            name="Strategy Signal Scanner",
            replace_existing=True,
            misfire_grace_time=60,
        )

        # 3. Position monitor — every 1 min, Mon–Fri, 09:30–15:30 IST
        add(
            self._job_position_monitor,
            trigger=IntervalTrigger(
                minutes=1,
                start_date=self._next_market_time(9, 30),
                timezone=IST,
            ),
            id="position_monitor",
            name="Position SL/Target Monitor",
            replace_existing=True,
            misfire_grace_time=30,
        )

        # 4. EOD close — 15:15 IST (square off all open positions)
        add(
            self._job_eod_close,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=15, minute=15, second=0,
                timezone=IST,
            ),
            id="eod_close",
            name="EOD Position Close",
            replace_existing=True,
            misfire_grace_time=120,
        )

        # 5. EOD summary — 15:30 IST
        add(
            self._job_eod_summary,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=15, minute=30, second=0,
                timezone=IST,
            ),
            id="eod_summary",
            name="EOD P&L Summary",
            replace_existing=True,
            misfire_grace_time=300,
        )

        # 6. Goal tracker update — 15:35 IST
        add(
            self._job_goal_update,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=15, minute=35, second=0,
                timezone=IST,
            ),
            id="goal_update",
            name="Goal Progress Update",
            replace_existing=True,
            misfire_grace_time=300,
        )

        # 7. Monthly top-up — 1st of every month at 06:00 IST
        add(
            self._job_monthly_topup,
            trigger=CronTrigger(
                day=1, hour=6, minute=0, second=0,
                timezone=IST,
            ),
            id="monthly_topup",
            name="Monthly Capital Top-up",
            replace_existing=True,
            misfire_grace_time=3_600,
        )

        # 8. Mid-day scan — 11:30 IST every weekday
        add(
            self._job_midday_scan,
            trigger=CronTrigger(
                day_of_week="mon-fri",
                hour=11, minute=30, second=0,
                timezone=IST,
            ),
            id="midday_scan",
            name="Mid-day Stock & Index Scanner",
            replace_existing=True,
            misfire_grace_time=300,
        )

        # 9. Market status broadcasts — pre-market (9:00), open (9:15), close (15:30)
        add(
            self._job_market_status_premarket,
            trigger=CronTrigger(day_of_week="mon-fri", hour=9, minute=0, timezone=IST),
            id="market_status_premarket", name="Market Status: Pre-market",
            replace_existing=True, misfire_grace_time=60,
        )
        add(
            self._job_market_status_open,
            trigger=CronTrigger(day_of_week="mon-fri", hour=9, minute=15, timezone=IST),
            id="market_status_open", name="Market Status: Open",
            replace_existing=True, misfire_grace_time=60,
        )
        add(
            self._job_market_status_closed,
            trigger=CronTrigger(day_of_week="mon-fri", hour=15, minute=30, timezone=IST),
            id="market_status_closed", name="Market Status: Closed",
            replace_existing=True, misfire_grace_time=60,
        )

        # 10. Swing scan — 15:40 IST daily (after EOD close, scan for next-day entries)
        add(
            self._job_swing_scan,
            trigger=CronTrigger(day_of_week="mon-fri", hour=15, minute=40, timezone=IST),
            id="swing_scan", name="Swing Strategy Scanner",
            replace_existing=True, misfire_grace_time=300,
        )

        # 11. Swing exit check — 09:20 IST + 14:00 IST (check trailing stops, max hold)
        add(
            self._job_swing_exit_check,
            trigger=CronTrigger(day_of_week="mon-fri", hour=9, minute=20, timezone=IST),
            id="swing_exit_morning", name="Swing Exit Check (Morning)",
            replace_existing=True, misfire_grace_time=120,
        )
        add(
            self._job_swing_exit_check,
            trigger=CronTrigger(day_of_week="mon-fri", hour=14, minute=0, timezone=IST),
            id="swing_exit_afternoon", name="Swing Exit Check (Afternoon)",
            replace_existing=True, misfire_grace_time=120,
        )

        logger.info("MarketScheduler: %d jobs registered", len(self._scheduler.get_jobs()))

    # ------------------------------------------------------------------
    # Job handlers
    # ------------------------------------------------------------------

    async def _job_market_status_premarket(self) -> None:
        """09:00 — Broadcast pre-market status + auto-generate daily briefing."""
        if not is_trading_day():
            return
        from backend.core.events import event_bus
        await event_bus.publish("market_status", {
            "_event": "market_status",
            "status": "pre-market",
            "time": datetime.now(IST).isoformat(),
        })
        # Auto-generate daily LLM briefing (cached for 24h)
        try:
            from backend.analysis.ai_insights import get_daily_briefing
            briefing = await get_daily_briefing()
            logger.info("[JOB] Daily briefing generated: mood=%s", briefing.mood)
        except Exception:
            logger.warning("[JOB] Daily briefing generation failed", exc_info=True)

    async def _job_market_status_open(self) -> None:
        """09:15 — Broadcast market open."""
        if not is_trading_day():
            return
        from backend.core.events import event_bus
        await event_bus.publish("market_status", {
            "_event": "market_status",
            "status": "open",
            "time": datetime.now(IST).isoformat(),
        })

    async def _job_market_status_closed(self) -> None:
        """15:30 — Broadcast market closed."""
        if not is_trading_day():
            return
        from backend.core.events import event_bus
        await event_bus.publish("market_status", {
            "_event": "market_status",
            "status": "closed",
            "time": datetime.now(IST).isoformat(),
        })

    async def _job_premarket_scan(self) -> None:
        """09:00 — Run pre-market scan and cache the top-20 candidates."""
        if not is_trading_day():
            logger.info("[JOB] pre_market_scan skipped — NSE holiday")
            return
        logger.info("[JOB] pre_market_scan starting")
        try:
            candidates = await self._scanner.scan_premarket()
            logger.info(
                "[JOB] pre_market_scan complete: %d candidates | top=%s score=%.1f",
                len(candidates),
                candidates[0]["symbol"] if candidates else "N/A",
                candidates[0]["score"]  if candidates else 0,
            )
        except Exception:
            logger.exception("[JOB] pre_market_scan FAILED")

    async def _job_strategy_scan(self) -> None:
        """
        Every 5 min (09:30–15:15) — Run all enabled strategy signal generators.

        Delegates to the strategy engine (Agent 2).  If it isn't available yet,
        the job exits silently.
        """
        if not self._is_market_hours(9, 30, 15, 15):
            return

        logger.debug("[JOB] strategy_scan tick")
        try:
            from backend.strategies.engine import run_all_strategies  # type: ignore[import]
            await run_all_strategies()
        except ImportError:
            logger.debug("[JOB] strategy_scan: strategy engine not yet available")
        except Exception:
            logger.exception("[JOB] strategy_scan FAILED")

    async def _job_position_monitor(self) -> None:
        """
        Every 1 min (09:30–15:30) — Check SL and Target on all open positions.

        Delegates to the order manager (Agent 2).
        """
        if not self._is_market_hours(9, 30, 15, 30):
            return

        logger.debug("[JOB] position_monitor tick")
        try:
            from backend.core.order_manager import OrderManager  # type: ignore[import]
            from backend.db.factory import get_session_factory

            factory = get_session_factory()
            # Monitor both modes
            for mode in MODES:
                async with factory() as session:
                    try:
                        await self._monitor_positions_for_mode(mode, session)
                        await session.commit()
                    except Exception:
                        await session.rollback()
                        logger.exception("[JOB] position_monitor FAILED for mode=%s", mode)
        except ImportError:
            logger.debug("[JOB] position_monitor: order_manager not yet available")
        except Exception:
            logger.exception("[JOB] position_monitor FAILED")

    async def _job_eod_close(self) -> None:
        """15:15 — Square off ALL open positions for both paper and live."""
        if not is_trading_day():
            logger.info("[JOB] eod_close skipped — NSE holiday")
            return
        logger.info("[JOB] eod_close: squaring off all open positions")
        try:
            from backend.db.factory import get_session_factory
            from backend.db.models import Trade
            from sqlalchemy import select

            factory = get_session_factory()
            for mode in MODES:
                async with factory() as session:
                    result = await session.execute(
                        select(Trade).where(
                            Trade.mode == mode,
                            Trade.status == "open",
                        )
                    )
                    open_trades = list(result.scalars().all())

                    if not open_trades:
                        logger.info("[JOB] eod_close [%s]: no open positions", mode)
                        continue

                    logger.info(
                        "[JOB] eod_close [%s]: closing %d position(s)",
                        mode, len(open_trades),
                    )
                    await self._force_close_trades(session, open_trades, mode)
                    await session.commit()

        except Exception:
            logger.exception("[JOB] eod_close FAILED")

    async def _job_eod_summary(self) -> None:
        """15:30 — Compute and persist daily P&L for paper + live. Send EOD Telegram + LLM summary."""
        if not is_trading_day():
            logger.info("[JOB] eod_summary skipped — NSE holiday")
            return
        logger.info("[JOB] eod_summary starting")
        try:
            for mode in MODES:
                summary = await self._pnl_tracker.record_eod_summary(mode=mode)
                logger.info(
                    "[JOB] eod_summary [%s]: net=%.2f  capital=%.2f  trades=%d",
                    mode,
                    summary.get("net_pnl", 0),
                    summary.get("eod_capital", 0),
                    summary.get("trades", 0),
                )
                # Send EOD Telegram notification
                try:
                    from backend.core.notifier import get_notifier
                    notifier = await get_notifier()
                    if notifier.enabled:
                        await notifier.send_eod_summary(summary)
                except Exception:
                    logger.debug("EOD Telegram notification failed for %s", mode)

            # Generate LLM market mood and update daily_pnl record
            try:
                from backend.analysis.ai_insights import get_daily_briefing
                from backend.db.factory import get_session_factory
                from backend.db.models import DailyPnL
                from sqlalchemy import select
                from datetime import date

                briefing = await get_daily_briefing()
                factory = get_session_factory()
                async with factory() as session:
                    result = await session.execute(
                        select(DailyPnL).where(DailyPnL.date == date.today())
                    )
                    daily = result.scalar_one_or_none()
                    if daily:
                        daily.market_mood = briefing.mood
                        daily.llm_summary = briefing.summary[:500]
                        await session.commit()
                        logger.info("[JOB] EOD LLM summary: mood=%s", briefing.mood)
            except Exception:
                logger.debug("EOD LLM summary failed", exc_info=True)

        except Exception:
            logger.exception("[JOB] eod_summary FAILED")

    async def _job_goal_update(self) -> None:
        """15:35 — Update goal progress and milestone status for paper + live."""
        if not is_trading_day():
            logger.info("[JOB] goal_update skipped — NSE holiday")
            return
        logger.info("[JOB] goal_update starting")
        try:
            for mode in MODES:
                result = await self._goal_tracker.update_after_eod(mode=mode)
                logger.info(
                    "[JOB] goal_update [%s]: progress=%.2f%%  est=%s  milestones=%s",
                    mode,
                    result.get("progress_pct", 0),
                    result.get("est_completion", "N/A"),
                    result.get("milestones_hit", []),
                )
        except Exception:
            logger.exception("[JOB] goal_update FAILED")

    async def _job_monthly_topup(self) -> None:
        """1st of month 06:00 — Apply ₹1 000 top-up to paper capital."""
        logger.info("[JOB] monthly_topup: applying ₹1000 top-up to paper capital")
        try:
            result = await self._goal_tracker.apply_monthly_topup(mode="paper")
            logger.info(
                "[JOB] monthly_topup: %.2f → %.2f",
                result.get("topup", 0),
                result.get("new_capital", 0),
            )
        except Exception:
            logger.exception("[JOB] monthly_topup FAILED")

    async def _job_swing_scan(self) -> None:
        """15:40 — Scan for swing trade entries on daily timeframe."""
        if not is_trading_day():
            return
        logger.info("[JOB] swing_scan starting")
        try:
            from backend.strategies.swing.engine import run_swing_scan
            await run_swing_scan()
            logger.info("[JOB] swing_scan completed")
        except Exception:
            logger.exception("[JOB] swing_scan FAILED")

    async def _job_swing_exit_check(self) -> None:
        """09:20 + 14:00 — Check swing positions for trailing stop / max hold exits."""
        if not is_trading_day():
            return
        logger.debug("[JOB] swing_exit_check tick")
        try:
            from backend.strategies.swing.engine import check_swing_exits
            await check_swing_exits()
        except Exception:
            logger.exception("[JOB] swing_exit_check FAILED")

    async def _job_midday_scan(self) -> None:
        """
        11:30 IST — Mid-day refresh scan.

        Runs RSI extremes and volume spike scans to surface intraday
        opportunities, and fetches a snapshot of sector index quotes.
        Results are cached so the API can serve them without re-fetching.
        """
        if not is_trading_day():
            logger.info("[JOB] midday_scan skipped — NSE holiday")
            return
        logger.info("[JOB] midday_scan starting")
        try:
            from backend.data.fetcher import MarketDataFetcher

            fetcher  = MarketDataFetcher()

            # Invalidate stale pre-market scan cache so consumers get fresh data
            await self._cache.delete("scan:premarket")

            # Run mid-day scans concurrently
            rsi_task   = self._scanner.scan_rsi_extremes()
            vol_task   = self._scanner.scan_volume_spike()
            idx_task   = fetcher.get_index_quotes_batch()

            rsi_hits, vol_hits, index_quotes = await asyncio.gather(
                rsi_task, vol_task, idx_task, return_exceptions=True
            )

            if isinstance(rsi_hits, Exception):
                logger.warning("[JOB] midday_scan RSI scan error: %s", rsi_hits)
                rsi_hits = []
            if isinstance(vol_hits, Exception):
                logger.warning("[JOB] midday_scan volume scan error: %s", vol_hits)
                vol_hits = []
            if isinstance(index_quotes, Exception):
                logger.warning("[JOB] midday_scan index quotes error: %s", index_quotes)
                index_quotes = {}

            # Cache combined results for API consumption (TTL = 10 minutes)
            midday_payload = {
                "rsi_extremes":  rsi_hits,
                "volume_spikes": vol_hits,
                "index_quotes":  index_quotes,
            }
            await self._cache.set("scan:midday", midday_payload, ttl=600)

            logger.info(
                "[JOB] midday_scan complete: rsi=%d  vol=%d  indices=%d",
                len(rsi_hits) if isinstance(rsi_hits, list) else 0,
                len(vol_hits) if isinstance(vol_hits, list) else 0,
                len(index_quotes),
            )
        except Exception:
            logger.exception("[JOB] midday_scan FAILED")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_market_hours(
        start_h: int, start_m: int,
        end_h: int, end_m: int,
    ) -> bool:
        """
        Return True if the current IST time is within the given window,
        today is a weekday (Mon–Fri), AND today is not an NSE holiday.
        """
        now_ist = datetime.now(IST)
        if not is_trading_day(now_ist.date()):
            return False
        t = (now_ist.hour, now_ist.minute)
        return (start_h, start_m) <= t <= (end_h, end_m)

    @staticmethod
    def _next_market_time(hour: int, minute: int) -> datetime:
        """
        Return the next occurrence of HH:MM IST on a weekday.
        Used as IntervalTrigger.start_date so the trigger aligns to 09:30.
        """
        now = datetime.now(IST)
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        # Skip to next weekday if needed
        while candidate.weekday() >= 5:
            candidate += timedelta(days=1)
        return candidate

    @staticmethod
    async def _monitor_positions_for_mode(mode: str, session) -> None:
        """
        Check all open positions for SL / target breach.

        Delegates trade closure to OrderManager to ensure consistent
        brokerage accounting, WS broadcasts, and Telegram notifications.
        """
        from backend.data.fetcher import MarketDataFetcher
        from backend.brokers.factory import get_broker
        from backend.core.order_manager import OrderManager
        from backend.core.risk_manager import RiskManager
        from backend.core.events import event_bus
        from backend.strategies.registry import get_strategy_class
        from backend.db.models import Trade
        from sqlalchemy import select

        fetcher = MarketDataFetcher()
        result = await session.execute(
            select(Trade).where(Trade.mode == mode, Trade.status == "open")
        )
        open_trades = list(result.scalars().all())

        if not open_trades:
            return

        try:
            broker = get_broker(mode)
        except Exception:
            logger.warning("Position monitor [%s]: broker not available", mode)
            return

        rm = RiskManager()
        order_mgr = OrderManager(broker=broker, risk_manager=rm, mode=mode)

        for trade in open_trades:
            try:
                quote = await fetcher.get_quote(trade.symbol)
                price = quote.get("price", 0)
                if price == 0:
                    continue

                # Use strategy's should_exit if available, else do basic SL/target check
                position = {
                    "symbol": trade.symbol,
                    "side": trade.side,
                    "entry_price": float(trade.entry_price or 0),
                    "stop_loss": float(trade.stop_loss or 0),
                    "target": float(trade.target or 0),
                    "quantity": trade.quantity,
                }

                try:
                    strategy_cls = get_strategy_class(trade.strategy or "orb")
                    strategy = strategy_cls()
                    should_exit, reason = await strategy.should_exit(position, price)
                except Exception:
                    # Fallback: basic SL/target check from BaseStrategy
                    from backend.strategies.base import BaseStrategy as _BS
                    _base = type("_Tmp", (_BS,), {"name": "tmp"})()
                    _base.scan = lambda *a, **k: []  # type: ignore
                    should_exit, reason = await _base.should_exit(position, price)

                if should_exit:
                    # Delegate to OrderManager for consistent accounting
                    closed = await order_mgr.close_trade(
                        trade_id=trade.trade_id,
                        exit_price=price,
                        exit_reason=reason.split(" at ")[0].lower().replace(" ", "_") if reason else "monitor",
                        db=session,
                    )
                    if closed:
                        logger.info(
                            "Position monitor [%s]: closed %s %s @ %.2f (%s) pnl=%.2f",
                            mode, trade.trade_id, trade.symbol, price,
                            closed.get("exit_reason", ""), closed.get("net_pnl", 0),
                        )
                else:
                    # Broadcast live position update for real-time frontend display
                    entry = float(trade.entry_price or 0)
                    pnl = (price - entry) * trade.quantity if trade.side == "BUY" else (entry - price) * trade.quantity
                    pnl_pct = (pnl / (entry * trade.quantity)) * 100 if entry > 0 else 0
                    await event_bus.publish("pnl_update", {
                        "_event": "position_update",
                        "symbol": trade.symbol,
                        "mode": mode,
                        "current_price": price,
                        "entry_price": entry,
                        "pnl": round(pnl, 2),
                        "pnl_pct": round(pnl_pct, 2),
                    })

            except Exception as exc:
                logger.warning(
                    "Position monitor [%s]: error on %s — %s",
                    mode, trade.symbol, exc,
                )

    @staticmethod
    async def _force_close_trades(session, trades: list, mode: str) -> None:
        """
        EOD force-close: delegate each trade closure to OrderManager.
        Falls back to entry_price if quote is unavailable.
        """
        from backend.data.fetcher import MarketDataFetcher
        from backend.brokers.factory import get_broker
        from backend.core.order_manager import OrderManager
        from backend.core.risk_manager import RiskManager

        fetcher = MarketDataFetcher()
        try:
            broker = get_broker(mode)
        except Exception:
            logger.warning("EOD close [%s]: broker not available", mode)
            return

        rm = RiskManager()
        order_mgr = OrderManager(broker=broker, risk_manager=rm, mode=mode)

        for trade in trades:
            try:
                quote = await fetcher.get_quote(trade.symbol)
                price = quote.get("price", 0) or float(trade.entry_price or 0)
            except Exception:
                price = float(trade.entry_price or 0)

            closed = await order_mgr.close_trade(
                trade_id=trade.trade_id,
                exit_price=price,
                exit_reason="eod_squareoff",
                db=session,
            )
            if closed:
                logger.info(
                    "EOD close [%s]: %s %s @ %.2f pnl=%.2f",
                    mode, trade.trade_id, trade.symbol, price, closed.get("net_pnl", 0),
                )


# ---------------------------------------------------------------------------
# Module-level singleton — imported by main.py
# ---------------------------------------------------------------------------
_scheduler_instance: MarketScheduler | None = None


def get_scheduler() -> MarketScheduler:
    """Return the process-wide MarketScheduler singleton."""
    global _scheduler_instance
    if _scheduler_instance is None:
        _scheduler_instance = MarketScheduler()
    return _scheduler_instance
