"""
P&L Tracker — aggregates daily trade results and updates the DB.

Responsibilities
────────────────
• Calculate daily P&L (gross, net, win-rate) for paper and live modes
• Upsert the daily_pnl table after EOD
• Upsert the capital_history table with EOD capital snapshot
• Track peak capital and max drawdown per mode
• Provide summary dicts for the scheduler / WebSocket broadcast

Called by the scheduler at 15:30 IST after all positions are squared off.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.constants import IST
from backend.db.factory import get_session_factory
from backend.db.models import CapitalHistory, DailyPnL, Trade

logger = logging.getLogger(__name__)

# Initial capital per mode (overridable via DB settings in a future iteration)
DEFAULT_INITIAL_CAPITAL = Decimal("10000")   # ₹10 000


class PnLTracker:
    """
    Computes and persists daily P&L statistics.

    Usage (called by scheduler):
        tracker = PnLTracker()
        summary = await tracker.record_eod_summary(mode="paper")
    """

    def __init__(self) -> None:
        self._session_factory = get_session_factory()

    # ------------------------------------------------------------------
    # Main EOD entry point
    # ------------------------------------------------------------------

    async def record_eod_summary(self, mode: str = "paper") -> dict:
        """
        Aggregate today's closed trades and write to daily_pnl + capital_history.

        Returns a summary dict.
        """
        today = date.today()

        async with self._session_factory() as session:
            # 1. Aggregate today's closed trades for this mode
            stats = await self._aggregate_trades(session, mode, today)

            # 2. Fetch previous EOD capital (for cumulative calc)
            prev_capital = await self._prev_capital(session, mode, today)
            eod_capital  = prev_capital + Decimal(str(stats["net_pnl"]))

            # 3. Compute peak capital & drawdown
            peak = await self._peak_capital(session, mode, eod_capital)
            drawdown_pct = (
                float((peak - eod_capital) / peak * 100)
                if peak > 0
                else 0.0
            )

            # 4. Upsert daily_pnl row (pass prev_capital to avoid a second DB round-trip)
            await self._upsert_daily_pnl(session, mode, today, stats, eod_capital, prev_capital)

            # 5. Upsert capital_history row
            cumulative_pnl = eod_capital - DEFAULT_INITIAL_CAPITAL
            await self._upsert_capital_history(
                session, mode, today,
                eod_capital, Decimal(str(stats["net_pnl"])),
                cumulative_pnl, peak, drawdown_pct,
            )

            await session.commit()

        summary = {
            "mode":          mode,
            "date":          today.isoformat(),
            "gross_pnl":     stats["gross_pnl"],
            "net_pnl":       stats["net_pnl"],
            "trades":        stats["total_trades"],
            "wins":          stats["wins"],
            "win_rate":      stats["win_rate"],
            "eod_capital":   float(eod_capital),
            "peak_capital":  float(peak),
            "drawdown_pct":  round(drawdown_pct, 2),
        }
        logger.info(
            "PnLTracker EOD [%s] %s: net=%.2f  capital=%.2f  drawdown=%.1f%%",
            mode, today, stats["net_pnl"], float(eod_capital), drawdown_pct,
        )
        return summary

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    async def _aggregate_trades(
        self,
        session: AsyncSession,
        mode: str,
        day: date,
    ) -> dict:
        """
        Aggregate all closed trades for `mode` on `day`.

        Returns: total_trades, wins, gross_pnl, brokerage, net_pnl, win_rate.
        """
        # Build date range in UTC (trades stored with UTC timestamps)
        ist_start = datetime(day.year, day.month, day.day, tzinfo=IST)
        utc_start = ist_start.astimezone(timezone.utc)
        utc_end   = utc_start + timedelta(days=1)

        result = await session.execute(
            select(Trade).where(
                Trade.mode == mode,
                Trade.status == "closed",
                Trade.exit_time >= utc_start,
                Trade.exit_time <  utc_end,
            )
        )
        trades = list(result.scalars().all())

        total   = len(trades)
        wins    = sum(1 for t in trades if (t.net_pnl or 0) > 0)
        gross   = sum(float(t.pnl     or 0) for t in trades)
        brok    = sum(float(t.brokerage or 0) for t in trades)
        net     = sum(float(t.net_pnl  or 0) for t in trades)
        rate    = (wins / total * 100) if total > 0 else 0.0

        return {
            "total_trades": total,
            "wins":         wins,
            "gross_pnl":    round(gross, 2),
            "brokerage":    round(brok, 2),
            "net_pnl":      round(net, 2),
            "win_rate":     round(rate, 2),
        }

    async def _prev_capital(
        self,
        session: AsyncSession,
        mode: str,
        today: date,
    ) -> Decimal:
        """
        Most recent capital value before today.
        Falls back to DEFAULT_INITIAL_CAPITAL if no history exists.
        """
        result = await session.execute(
            select(CapitalHistory.capital)
            .where(
                CapitalHistory.mode == mode,
                CapitalHistory.date < today,
            )
            .order_by(CapitalHistory.date.desc())
            .limit(1)
        )
        row = result.scalar_one_or_none()
        return Decimal(str(row)) if row is not None else DEFAULT_INITIAL_CAPITAL

    async def _peak_capital(
        self,
        session: AsyncSession,
        mode: str,
        current: Decimal,
    ) -> Decimal:
        """Return the all-time peak capital (including today's value)."""
        result = await session.execute(
            select(func.max(CapitalHistory.capital))
            .where(CapitalHistory.mode == mode)
        )
        db_peak = result.scalar_one_or_none()
        if db_peak is None:
            return current
        return max(Decimal(str(db_peak)), current)

    # ------------------------------------------------------------------
    # Upsert helpers
    # ------------------------------------------------------------------

    async def _upsert_daily_pnl(
        self,
        session: AsyncSession,
        mode: str,
        day: date,
        stats: dict,
        eod_capital: Decimal,
        prev_capital: Decimal,         # passed in — avoids a second DB round-trip
    ) -> None:
        """Insert or update the daily_pnl row for today."""
        result = await session.execute(
            select(DailyPnL).where(DailyPnL.date == day)
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = DailyPnL(date=day)
            session.add(row)

        pnl_pct = (
            float(stats["net_pnl"] / float(prev_capital) * 100)
            if float(prev_capital) > 0
            else 0.0
        )

        if mode == "paper":
            row.paper_pnl         = Decimal(str(stats["net_pnl"]))
            row.paper_pnl_pct     = round(pnl_pct, 4)
            row.paper_trades      = stats["total_trades"]
            row.paper_wins        = stats["wins"]
            row.paper_capital_eod = eod_capital
        else:
            row.live_pnl         = Decimal(str(stats["net_pnl"]))
            row.live_pnl_pct     = round(pnl_pct, 4)
            row.live_trades      = stats["total_trades"]
            row.live_wins        = stats["wins"]
            row.live_capital_eod = eod_capital

    async def _upsert_capital_history(
        self,
        session: AsyncSession,
        mode: str,
        day: date,
        capital: Decimal,
        daily_pnl: Decimal,
        cumulative_pnl: Decimal,
        peak: Decimal,
        drawdown_pct: float,
    ) -> None:
        """Insert or update the capital_history row for today."""
        result = await session.execute(
            select(CapitalHistory).where(
                CapitalHistory.date == day,
                CapitalHistory.mode == mode,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = CapitalHistory(date=day, mode=mode)
            session.add(row)

        row.capital        = capital
        row.daily_pnl      = daily_pnl
        row.cumulative_pnl = cumulative_pnl
        row.peak_capital   = peak
        row.drawdown_pct   = round(drawdown_pct, 4)

    # ------------------------------------------------------------------
    # Read-only queries (used by API routes)
    # ------------------------------------------------------------------

    async def get_daily_summary(self, mode: str, days: int = 30) -> list[dict]:
        """
        Return the last `days` rows from capital_history for `mode`.

        Useful for equity-curve charts.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(CapitalHistory)
                .where(CapitalHistory.mode == mode)
                .order_by(CapitalHistory.date.desc())
                .limit(days)
            )
            rows = list(result.scalars().all())

        return [
            {
                "date":           r.date.isoformat(),
                "capital":        float(r.capital),
                "daily_pnl":      float(r.daily_pnl or 0),
                "cumulative_pnl": float(r.cumulative_pnl or 0),
                "peak_capital":   float(r.peak_capital or 0),
                "drawdown_pct":   float(r.drawdown_pct or 0),
            }
            for r in reversed(rows)
        ]

    async def get_current_capital(self, mode: str) -> float:
        """Return the most recent capital figure for the given mode."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(CapitalHistory.capital)
                .where(CapitalHistory.mode == mode)
                .order_by(CapitalHistory.date.desc())
                .limit(1)
            )
            row = result.scalar_one_or_none()
        return float(row) if row is not None else float(DEFAULT_INITIAL_CAPITAL)

    # ------------------------------------------------------------------
    # Advanced analytics (industry-standard metrics)
    # ------------------------------------------------------------------

    async def get_performance_metrics(self, mode: str, days: int = 90) -> dict:
        """
        Compute risk-adjusted performance metrics over the last `days` trading days.

        Returns:
            sharpe_ratio      – annualised Sharpe (daily returns, risk-free=0)
            sortino_ratio     – annualised Sortino (downside deviation only)
            max_drawdown_pct  – maximum peak-to-trough drawdown (%)
            profit_factor     – gross profit / gross loss (≥1 = profitable)
            expectancy        – avg P&L per trade in ₹
            win_rate          – % of profitable trades
            avg_win           – average winning trade P&L
            avg_loss          – average losing trade P&L (negative)
            win_streak        – current consecutive wins
            loss_streak       – current consecutive losses
            total_trades      – total closed trades in window
        """
        import math

        async with self._session_factory() as session:
            # Fetch capital history for Sharpe/Sortino/drawdown
            result = await session.execute(
                select(CapitalHistory)
                .where(CapitalHistory.mode == mode)
                .order_by(CapitalHistory.date.asc())
                .limit(days)
            )
            cap_rows = list(result.scalars().all())

            # Fetch all closed trades in the window
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            result2 = await session.execute(
                select(Trade).where(
                    Trade.mode == mode,
                    Trade.status == "closed",
                    Trade.exit_time >= cutoff,
                )
            )
            trades = list(result2.scalars().all())

        # --- Daily returns from capital history ---
        capitals = [float(r.capital) for r in cap_rows]
        daily_returns: list[float] = []
        peak = capitals[0] if capitals else float(DEFAULT_INITIAL_CAPITAL)
        max_dd = 0.0

        for i in range(1, len(capitals)):
            prev = capitals[i - 1]
            curr = capitals[i]
            ret  = (curr - prev) / prev if prev > 0 else 0.0
            daily_returns.append(ret)
            peak  = max(peak, curr)
            dd    = (peak - curr) / peak * 100 if peak > 0 else 0.0
            max_dd = max(max_dd, dd)

        # Sharpe ratio (annualised, risk-free = 0)
        sharpe = 0.0
        if len(daily_returns) >= 2:
            import statistics
            mean_r = statistics.mean(daily_returns)
            std_r  = statistics.stdev(daily_returns)
            if std_r > 0:
                sharpe = round(mean_r / std_r * math.sqrt(252), 4)

        # Sortino ratio (downside deviation)
        sortino = 0.0
        if len(daily_returns) >= 2:
            neg = [r for r in daily_returns if r < 0]
            if neg:
                down_dev = math.sqrt(sum(r ** 2 for r in neg) / len(neg))
                mean_r   = statistics.mean(daily_returns) if daily_returns else 0.0
                if down_dev > 0:
                    sortino = round(mean_r / down_dev * math.sqrt(252), 4)

        # Trade-level stats
        total  = len(trades)
        pnls   = [float(t.net_pnl or 0) for t in trades]
        wins   = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]

        win_rate     = round(len(wins) / total * 100, 2) if total > 0 else 0.0
        avg_win      = round(sum(wins)   / len(wins),   2) if wins   else 0.0
        avg_loss     = round(sum(losses) / len(losses), 2) if losses else 0.0
        profit_factor = round(sum(wins) / abs(sum(losses)), 4) if losses else float("inf") if wins else 0.0
        expectancy   = round(sum(pnls) / total, 2) if total > 0 else 0.0

        # Win / loss streak (chronological order)
        sorted_trades = sorted(trades, key=lambda t: t.exit_time or datetime.min.replace(tzinfo=timezone.utc))
        win_streak = loss_streak = 0
        cur_win = cur_loss = 0
        for t in sorted_trades:
            if float(t.net_pnl or 0) > 0:
                cur_win  += 1
                cur_loss  = 0
            else:
                cur_loss += 1
                cur_win   = 0
            win_streak  = max(win_streak, cur_win)
            loss_streak = max(loss_streak, cur_loss)

        # Average holding period in minutes
        holding_minutes: list[float] = []
        for t in trades:
            if t.entry_time and t.exit_time:
                delta = (t.exit_time - t.entry_time).total_seconds() / 60
                if delta > 0:
                    holding_minutes.append(delta)
        avg_holding_minutes = round(sum(holding_minutes) / len(holding_minutes), 1) if holding_minutes else 0.0

        return {
            "mode":                 mode,
            "period_days":          days,
            "total_trades":         total,
            "win_rate":             win_rate,
            "avg_win":              avg_win,
            "avg_loss":             avg_loss,
            "profit_factor":        profit_factor,
            "expectancy":           expectancy,
            "sharpe_ratio":         sharpe,
            "sortino_ratio":        sortino,
            "max_drawdown_pct":     round(max_dd, 2),
            "win_streak":           win_streak,
            "loss_streak":          loss_streak,
            "avg_holding_minutes":  avg_holding_minutes,
        }

    async def get_strategy_breakdown(self, mode: str, days: int = 90) -> list[dict]:
        """
        P&L breakdown grouped by strategy name.

        Returns list of dicts sorted by net_pnl desc:
            strategy, trades, wins, win_rate, gross_pnl, net_pnl, avg_pnl
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        async with self._session_factory() as session:
            result = await session.execute(
                select(Trade).where(
                    Trade.mode == mode,
                    Trade.status == "closed",
                    Trade.exit_time >= cutoff,
                )
            )
            trades = list(result.scalars().all())

        by_strategy: dict[str, list] = {}
        for t in trades:
            key = t.strategy or "unknown"
            by_strategy.setdefault(key, []).append(t)

        rows = []
        for strat, group in by_strategy.items():
            total  = len(group)
            wins   = sum(1 for t in group if float(t.net_pnl or 0) > 0)
            gross  = sum(float(t.pnl     or 0) for t in group)
            net    = sum(float(t.net_pnl  or 0) for t in group)
            rows.append({
                "strategy": strat,
                "trades":   total,
                "wins":     wins,
                "win_rate": round(wins / total * 100, 2) if total > 0 else 0.0,
                "gross_pnl": round(gross, 2),
                "net_pnl":   round(net, 2),
                "avg_pnl":   round(net / total, 2) if total > 0 else 0.0,
            })

        return sorted(rows, key=lambda x: x["net_pnl"], reverse=True)

    async def get_symbol_breakdown(self, mode: str, days: int = 90) -> list[dict]:
        """
        P&L breakdown grouped by symbol.

        Returns list of dicts sorted by net_pnl desc:
            symbol, trades, wins, win_rate, net_pnl, avg_pnl
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        async with self._session_factory() as session:
            result = await session.execute(
                select(Trade).where(
                    Trade.mode == mode,
                    Trade.status == "closed",
                    Trade.exit_time >= cutoff,
                )
            )
            trades = list(result.scalars().all())

        by_symbol: dict[str, list] = {}
        for t in trades:
            by_symbol.setdefault(t.symbol, []).append(t)

        rows = []
        for symbol, group in by_symbol.items():
            total = len(group)
            wins  = sum(1 for t in group if float(t.net_pnl or 0) > 0)
            net   = sum(float(t.net_pnl or 0) for t in group)
            rows.append({
                "symbol":   symbol,
                "trades":   total,
                "wins":     wins,
                "win_rate": round(wins / total * 100, 2) if total > 0 else 0.0,
                "net_pnl":  round(net, 2),
                "avg_pnl":  round(net / total, 2) if total > 0 else 0.0,
            })

        return sorted(rows, key=lambda x: x["net_pnl"], reverse=True)

    async def get_monthly_calendar(self, mode: str, year: Optional[int] = None) -> list[dict]:
        """
        P&L grouped by calendar month for the given year (defaults to current year).

        Returns list of 12 dicts (one per month):
            year, month, month_name, trades, net_pnl, win_rate, trading_days
        """
        import calendar

        target_year = year or date.today().year
        start = datetime(target_year, 1, 1, tzinfo=timezone.utc)
        end   = datetime(target_year + 1, 1, 1, tzinfo=timezone.utc)

        async with self._session_factory() as session:
            result = await session.execute(
                select(Trade).where(
                    Trade.mode == mode,
                    Trade.status == "closed",
                    Trade.exit_time >= start,
                    Trade.exit_time < end,
                )
            )
            trades = list(result.scalars().all())

        by_month: dict[int, list] = {m: [] for m in range(1, 13)}
        for t in trades:
            if t.exit_time:
                m = t.exit_time.month
                by_month[m].append(t)

        rows = []
        for month_num in range(1, 13):
            group = by_month[month_num]
            total = len(group)
            wins  = sum(1 for t in group if float(t.net_pnl or 0) > 0)
            net   = sum(float(t.net_pnl or 0) for t in group)
            # Count distinct trading days in this month
            trading_days = len({t.exit_time.date() for t in group if t.exit_time})
            rows.append({
                "year":         target_year,
                "month":        month_num,
                "month_name":   calendar.month_abbr[month_num],
                "trades":       total,
                "net_pnl":      round(net, 2),
                "win_rate":     round(wins / total * 100, 2) if total > 0 else 0.0,
                "trading_days": trading_days,
            })

        return rows

    async def get_benchmark_comparison(
        self,
        mode: str,
        days: int = 90,
        benchmark_symbol: str = "^NSEI",
    ) -> dict:
        """
        Compare strategy cumulative return vs a benchmark index over `days`.

        Strategy return is derived from CapitalHistory (first → last capital).
        Benchmark return is fetched via yfinance for the same calendar period.

        Returns:
            strategy_return_pct   – strategy cumulative return (%)
            benchmark_return_pct  – benchmark cumulative return (%)
            alpha                 – strategy_return_pct − benchmark_return_pct
            benchmark_symbol      – ticker used (default ^NSEI / Nifty 50)
            period_days           – window in calendar days
            data_points           – number of capital_history rows used
        """
        import asyncio
        import yfinance as yf

        async with self._session_factory() as session:
            result = await session.execute(
                select(CapitalHistory)
                .where(CapitalHistory.mode == mode)
                .order_by(CapitalHistory.date.asc())
                .limit(days)
            )
            cap_rows = list(result.scalars().all())

        if len(cap_rows) < 2:
            return {
                "strategy_return_pct":   0.0,
                "benchmark_return_pct":  0.0,
                "alpha":                 0.0,
                "benchmark_symbol":      benchmark_symbol,
                "period_days":           days,
                "data_points":           len(cap_rows),
            }

        first_cap = float(cap_rows[0].capital)
        last_cap  = float(cap_rows[-1].capital)
        strategy_return = ((last_cap - first_cap) / first_cap * 100) if first_cap > 0 else 0.0

        start_date = cap_rows[0].date
        end_date   = cap_rows[-1].date

        def _fetch_benchmark() -> float:
            try:
                ticker = yf.Ticker(benchmark_symbol)
                hist = ticker.history(start=start_date.isoformat(), end=end_date.isoformat(), interval="1d")
                if hist.empty or len(hist) < 2:
                    return 0.0
                p0 = float(hist["Close"].iloc[0])
                p1 = float(hist["Close"].iloc[-1])
                return ((p1 - p0) / p0 * 100) if p0 > 0 else 0.0
            except Exception:
                return 0.0

        benchmark_return = await asyncio.to_thread(_fetch_benchmark)

        alpha = round(strategy_return - benchmark_return, 4)

        return {
            "strategy_return_pct":   round(strategy_return, 4),
            "benchmark_return_pct":  round(benchmark_return, 4),
            "alpha":                 alpha,
            "benchmark_symbol":      benchmark_symbol,
            "period_days":           days,
            "data_points":           len(cap_rows),
        }

    async def get_weekly_summary(self, mode: str, weeks: int = 12) -> list[dict]:
        """
        P&L grouped by ISO week for the last `weeks` weeks.

        Returns list of dicts (chronological):
            year, week, week_start, trades, net_pnl, win_rate
        """
        cutoff = datetime.now(timezone.utc) - timedelta(weeks=weeks)
        async with self._session_factory() as session:
            result = await session.execute(
                select(Trade).where(
                    Trade.mode == mode,
                    Trade.status == "closed",
                    Trade.exit_time >= cutoff,
                )
            )
            trades = list(result.scalars().all())

        by_week: dict[tuple, list] = {}
        for t in trades:
            if t.exit_time:
                iso = t.exit_time.isocalendar()
                key = (iso.year, iso.week)
                by_week.setdefault(key, []).append(t)

        rows = []
        for (yr, wk), group in sorted(by_week.items()):
            total = len(group)
            wins  = sum(1 for t in group if float(t.net_pnl or 0) > 0)
            net   = sum(float(t.net_pnl or 0) for t in group)
            # ISO week start = Monday
            from datetime import timedelta as td
            week_start = date.fromisocalendar(yr, wk, 1)
            rows.append({
                "year":       yr,
                "week":       wk,
                "week_start": week_start.isoformat(),
                "trades":     total,
                "net_pnl":    round(net, 2),
                "win_rate":   round(wins / total * 100, 2) if total > 0 else 0.0,
            })

        return rows
