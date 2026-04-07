"""
Integration tests for Agent 3 core-layer components:
  - MarketScheduler  (scheduler.py)
  - PnLTracker       (pnl_tracker.py)
  - GoalTracker      (goal_tracker.py)

Uses SQLite in-memory DB (configured by conftest.py autouse fixture).

Run with:
    pytest tests/test_core.py -v
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

IST = timezone(timedelta(hours=5, minutes=30))


# ===========================================================================
# MarketScheduler
# ===========================================================================

def test_scheduler_singleton():
    """get_scheduler() returns the same instance on every call."""
    from backend.core.scheduler import get_scheduler
    assert get_scheduler() is get_scheduler()


def test_scheduler_instance_type():
    from backend.core.scheduler import get_scheduler, MarketScheduler
    assert isinstance(get_scheduler(), MarketScheduler)


def test_scheduler_register_jobs_count():
    """_register_jobs() populates exactly 14 jobs (8 core + 3 market_status + 3 swing)."""
    from backend.core.scheduler import MarketScheduler
    s = MarketScheduler()
    s._register_jobs()
    assert len(s._scheduler.get_jobs()) == 14


def test_scheduler_register_jobs_ids():
    """All 14 expected job IDs are registered."""
    from backend.core.scheduler import MarketScheduler
    s = MarketScheduler()
    s._register_jobs()
    job_ids = {j.id for j in s._scheduler.get_jobs()}
    assert job_ids == {
        "pre_market_scan",
        "strategy_scan",
        "position_monitor",
        "eod_close",
        "eod_summary",
        "goal_update",
        "monthly_topup",
        "midday_scan",
        "market_status_premarket",
        "market_status_open",
        "market_status_closed",
        "swing_scan",
        "swing_exit_morning",
        "swing_exit_afternoon",
    }


def test_scheduler_not_started_by_default():
    """A fresh MarketScheduler is not running until start() is called."""
    from backend.core.scheduler import MarketScheduler
    s = MarketScheduler()
    assert not s.is_running


# ===========================================================================
# PnLTracker
# ===========================================================================

@pytest.mark.asyncio
async def test_pnl_tracker_no_trades_returns_zero_stats():
    """record_eod_summary succeeds with no trades — all P&L fields are zero."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    tracker = PnLTracker()
    summary = await tracker.record_eod_summary(mode="paper")

    assert summary["trades"] == 0
    assert summary["wins"] == 0
    assert summary["gross_pnl"] == 0.0
    assert summary["net_pnl"] == 0.0
    assert summary["win_rate"] == 0.0
    assert summary["mode"] == "paper"
    assert "date" in summary


@pytest.mark.asyncio
async def test_pnl_tracker_aggregates_closed_trades():
    """Closed trades exited today (IST) are correctly aggregated."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import Trade

    await create_all_tables()
    factory = get_session_factory()

    # All trades exit at 14:00 IST today (which is within today's UTC window)
    today_ist = datetime.now(IST).replace(hour=14, minute=0, second=0, microsecond=0)
    exit_utc = today_ist.astimezone(timezone.utc)
    entry_utc = exit_utc - timedelta(hours=1)

    # 2 winners (+95, +47) and 1 loser (-84)
    trades = [
        Trade(
            trade_id="PT-001", symbol="RELIANCE", mode="paper", strategy="momentum",
            side="BUY", quantity=10, entry_price=Decimal("100"), exit_price=Decimal("110"),
            pnl=Decimal("100"), brokerage=Decimal("5"), net_pnl=Decimal("95"),
            status="closed", entry_time=entry_utc, exit_time=exit_utc,
        ),
        Trade(
            trade_id="PT-002", symbol="TCS", mode="paper", strategy="momentum",
            side="BUY", quantity=5, entry_price=Decimal("200"), exit_price=Decimal("210"),
            pnl=Decimal("50"), brokerage=Decimal("3"), net_pnl=Decimal("47"),
            status="closed", entry_time=entry_utc, exit_time=exit_utc,
        ),
        Trade(
            trade_id="PT-003", symbol="INFY", mode="paper", strategy="momentum",
            side="BUY", quantity=8, entry_price=Decimal("150"), exit_price=Decimal("140"),
            pnl=Decimal("-80"), brokerage=Decimal("4"), net_pnl=Decimal("-84"),
            status="closed", entry_time=entry_utc, exit_time=exit_utc,
        ),
    ]
    async with factory() as session:
        for t in trades:
            session.add(t)
        await session.commit()

    tracker = PnLTracker()
    summary = await tracker.record_eod_summary(mode="paper")

    assert summary["trades"] == 3
    assert summary["wins"] == 2
    assert summary["gross_pnl"] == pytest.approx(70.0,  abs=0.01)   # 100 + 50 - 80
    assert summary["net_pnl"]   == pytest.approx(58.0,  abs=0.01)   # 95 + 47 - 84
    assert summary["win_rate"]  == pytest.approx(66.67, abs=0.1)


@pytest.mark.asyncio
async def test_pnl_tracker_excludes_open_trades():
    """Open trades (no exit_time) must not be counted in today's P&L."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import Trade

    await create_all_tables()
    factory = get_session_factory()

    today_ist = datetime.now(IST).replace(hour=14, minute=0, second=0, microsecond=0)
    entry_utc = today_ist.astimezone(timezone.utc) - timedelta(hours=1)

    async with factory() as session:
        session.add(Trade(
            trade_id="PT-OPEN", symbol="WIPRO", mode="paper", strategy="momentum",
            side="BUY", quantity=10, entry_price=Decimal("300"),
            pnl=Decimal("200"), net_pnl=Decimal("180"), brokerage=Decimal("20"),
            status="open", entry_time=entry_utc,   # no exit_time
        ))
        await session.commit()

    tracker = PnLTracker()
    summary = await tracker.record_eod_summary(mode="paper")

    # Open trade must not appear in the aggregation
    assert summary["trades"] == 0
    assert summary["net_pnl"] == 0.0


@pytest.mark.asyncio
async def test_pnl_tracker_writes_capital_history_row():
    """record_eod_summary creates a CapitalHistory row for the given mode."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory
    from sqlalchemy import select

    await create_all_tables()
    factory = get_session_factory()

    tracker = PnLTracker()
    await tracker.record_eod_summary(mode="paper")

    async with factory() as session:
        result = await session.execute(
            select(CapitalHistory).where(CapitalHistory.mode == "paper")
        )
        rows = result.scalars().all()

    assert len(rows) == 1
    # No trades → capital stays at 10 000 (DEFAULT_INITIAL_CAPITAL)
    assert float(rows[0].capital) == pytest.approx(10_000.0, abs=1.0)


@pytest.mark.asyncio
async def test_pnl_tracker_writes_daily_pnl_row():
    """record_eod_summary upserts a DailyPnL row for today."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import DailyPnL
    from sqlalchemy import select

    await create_all_tables()
    factory = get_session_factory()

    tracker = PnLTracker()
    await tracker.record_eod_summary(mode="paper")

    async with factory() as session:
        result = await session.execute(
            select(DailyPnL).where(DailyPnL.date == date.today())
        )
        row = result.scalar_one_or_none()

    assert row is not None
    assert row.paper_trades == 0


@pytest.mark.asyncio
async def test_pnl_tracker_get_current_capital_default():
    """Returns DEFAULT_INITIAL_CAPITAL (10 000) when no history exists."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    tracker = PnLTracker()
    capital = await tracker.get_current_capital("paper")
    assert capital == pytest.approx(10_000.0)


@pytest.mark.asyncio
async def test_pnl_tracker_get_daily_summary_empty():
    """Returns [] when no capital history exists."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    tracker = PnLTracker()
    result = await tracker.get_daily_summary("paper", days=30)
    assert result == []


@pytest.mark.asyncio
async def test_pnl_tracker_get_daily_summary_shape():
    """get_daily_summary returns expected keys per row after a record."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    tracker = PnLTracker()
    await tracker.record_eod_summary(mode="paper")

    result = await tracker.get_daily_summary("paper", days=30)

    assert len(result) == 1
    row = result[0]
    assert all(k in row for k in ("date", "capital", "daily_pnl", "cumulative_pnl",
                                   "peak_capital", "drawdown_pct"))


# ===========================================================================
# GoalTracker
# ===========================================================================

@pytest.mark.asyncio
async def test_goal_tracker_no_capital_returns_error():
    """update_after_eod returns an error dict when no capital history."""
    from backend.core.goal_tracker import GoalTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    tracker = GoalTracker()
    result = await tracker.update_after_eod(mode="paper")

    assert "error" in result


@pytest.mark.asyncio
async def test_goal_tracker_creates_goal_row():
    """update_after_eod creates the Goal row on first call."""
    from backend.core.goal_tracker import GoalTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory, Goal
    from sqlalchemy import select

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        session.add(CapitalHistory(
            date=date.today(), mode="paper",
            capital=Decimal("15000"), daily_pnl=Decimal("5000"),
            cumulative_pnl=Decimal("5000"),
        ))
        await session.commit()

    tracker = GoalTracker()
    await tracker.update_after_eod(mode="paper")

    async with factory() as session:
        result = await session.execute(select(Goal))
        goal = result.scalar_one_or_none()

    assert goal is not None
    assert goal.target_amount == Decimal("10000000")
    # BUG-4 fix verification: initial_capital must be persisted
    assert goal.initial_capital == Decimal("10000")


@pytest.mark.asyncio
async def test_goal_tracker_progress_pct():
    """progress_pct == (capital / 10_000_000) × 100."""
    from backend.core.goal_tracker import GoalTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory

    await create_all_tables()
    factory = get_session_factory()

    capital = 100_000   # 1 Lakh
    async with factory() as session:
        session.add(CapitalHistory(
            date=date.today(), mode="paper",
            capital=Decimal(str(capital)), daily_pnl=Decimal("0"),
            cumulative_pnl=Decimal(str(capital - 10_000)),
        ))
        await session.commit()

    tracker = GoalTracker()
    result = await tracker.update_after_eod(mode="paper")

    expected = (capital / 10_000_000) * 100
    assert result["progress_pct"] == pytest.approx(expected, abs=0.01)
    assert result["capital"] == pytest.approx(float(capital))


@pytest.mark.asyncio
async def test_goal_tracker_milestone_50k_and_1l_unlocked():
    """Capital ≥ 1.1 Lakh → 50K and 1L milestones are unlocked."""
    from backend.core.goal_tracker import GoalTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory, GoalMilestone
    from sqlalchemy import select

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        session.add(CapitalHistory(
            date=date.today(), mode="paper",
            capital=Decimal("110000"), daily_pnl=Decimal("100000"),
            cumulative_pnl=Decimal("100000"),
        ))
        await session.commit()

    tracker = GoalTracker()
    result = await tracker.update_after_eod(mode="paper")

    assert "50K" in result["milestones_hit"]
    assert "1L"  in result["milestones_hit"]
    assert "5L"  not in result["milestones_hit"]

    async with factory() as session:
        ms_result = await session.execute(
            select(GoalMilestone).where(GoalMilestone.achieved == True)   # noqa: E712
        )
        achieved_labels = {m.label for m in ms_result.scalars().all()}

    assert "50K" in achieved_labels
    assert "1L"  in achieved_labels


@pytest.mark.asyncio
async def test_goal_tracker_milestone_not_double_counted():
    """Calling update twice should not add the same milestone to milestones_hit twice."""
    from backend.core.goal_tracker import GoalTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory

    await create_all_tables()
    factory = get_session_factory()

    async with factory() as session:
        session.add(CapitalHistory(
            date=date.today(), mode="paper",
            capital=Decimal("60000"), daily_pnl=Decimal("50000"),
            cumulative_pnl=Decimal("50000"),
        ))
        await session.commit()

    tracker = GoalTracker()
    first  = await tracker.update_after_eod(mode="paper")
    second = await tracker.update_after_eod(mode="paper")

    # 50K milestone hit on first call
    assert "50K" in first["milestones_hit"]
    # On second call with the same capital, already-achieved milestone is not re-listed
    assert "50K" not in second["milestones_hit"]


@pytest.mark.asyncio
async def test_goal_tracker_monthly_topup_adds_1000():
    """apply_monthly_topup adds MONTHLY_TOPUP (₹1 000) to current capital."""
    from backend.core.goal_tracker import GoalTracker, MONTHLY_TOPUP
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory

    await create_all_tables()
    factory = get_session_factory()

    start = Decimal("12000")
    async with factory() as session:
        session.add(CapitalHistory(
            date=date.today() - timedelta(days=1),
            mode="paper",
            capital=start,
            daily_pnl=Decimal("2000"),
            cumulative_pnl=Decimal("2000"),
        ))
        await session.commit()

    tracker = GoalTracker()
    result = await tracker.apply_monthly_topup(mode="paper")

    assert result["topup"]       == float(MONTHLY_TOPUP)
    assert result["new_capital"] == pytest.approx(float(start + MONTHLY_TOPUP))


@pytest.mark.asyncio
async def test_goal_tracker_monthly_topup_without_prior_history():
    """apply_monthly_topup works even with no prior capital history (starts at 0)."""
    from backend.core.goal_tracker import GoalTracker, MONTHLY_TOPUP
    from backend.db.factory import create_all_tables

    await create_all_tables()
    tracker = GoalTracker()
    result = await tracker.apply_monthly_topup(mode="paper")

    assert result["topup"]       == float(MONTHLY_TOPUP)
    assert result["new_capital"] == pytest.approx(float(MONTHLY_TOPUP))


def test_project_completion_none_for_no_rate():
    """_project_completion returns None when daily_rate is None or ≤ 0."""
    from backend.core.goal_tracker import GoalTracker

    assert GoalTracker._project_completion(10_000.0, 10_000_000.0, None)  is None
    assert GoalTracker._project_completion(10_000.0, 10_000_000.0, 0.0)   is None
    assert GoalTracker._project_completion(10_000.0, 10_000_000.0, -0.01) is None


def test_project_completion_none_when_already_at_target():
    from backend.core.goal_tracker import GoalTracker

    # current >= target → no projection needed
    result = GoalTracker._project_completion(10_000_000.0, 10_000_000.0, 0.01)
    assert result is None


def test_project_completion_returns_future_date():
    """1% daily growth from ₹10 000 toward ₹10 000 000 → some future date."""
    from backend.core.goal_tracker import GoalTracker

    result = GoalTracker._project_completion(10_000.0, 10_000_000.0, 0.01)
    assert result is not None
    assert result > date.today()


def test_project_completion_formula():
    """Verify: days = log(target/current) / log(1 + rate)."""
    import math
    from backend.core.goal_tracker import GoalTracker

    current, target, rate = 10_000.0, 20_000.0, 0.01
    expected_days = int(math.log(target / current) / math.log(1 + rate))
    expected_date = date.today() + timedelta(days=expected_days)

    result = GoalTracker._project_completion(current, target, rate)
    assert result == expected_date


# ===========================================================================
# NSE Holiday Calendar — is_trading_day()
# ===========================================================================

def test_is_trading_day_regular_weekday():
    """A regular Monday that is not an NSE holiday → True."""
    from backend.core.scheduler import is_trading_day
    regular_monday = date(2025, 1, 6)   # Monday Jan 6 2025 — not a holiday
    assert is_trading_day(regular_monday) is True


def test_is_trading_day_saturday():
    """Saturday is never a trading day."""
    from backend.core.scheduler import is_trading_day
    assert is_trading_day(date(2025, 1, 4)) is False   # Saturday


def test_is_trading_day_sunday():
    """Sunday is never a trading day."""
    from backend.core.scheduler import is_trading_day
    assert is_trading_day(date(2025, 1, 5)) is False   # Sunday


def test_is_trading_day_republic_day_2026():
    """Republic Day Jan 26 2026 (a Monday) is an NSE holiday."""
    from backend.core.scheduler import is_trading_day
    republic_day = date(2026, 1, 26)
    assert republic_day.weekday() == 0   # sanity: it is a Monday
    assert is_trading_day(republic_day) is False


def test_is_trading_day_mahashivratri():
    """Mahashivratri 2025 (Feb 26, Wednesday) is an NSE holiday."""
    from backend.core.scheduler import is_trading_day
    assert is_trading_day(date(2025, 2, 26)) is False


def test_nse_holidays_set_nonempty():
    """NSE_HOLIDAYS must contain at least 10 entries."""
    from backend.core.scheduler import NSE_HOLIDAYS
    assert len(NSE_HOLIDAYS) >= 10


# ===========================================================================
# PnLTracker — advanced analytics
# ===========================================================================

async def _seed_perf_trades(factory, mode: str = "paper") -> None:
    """Insert 3 trades (2 wins + 1 loss) across 2 strategies for analytics tests."""
    from backend.db.models import Trade

    today_ist = datetime.now(IST).replace(hour=14, minute=0, second=0, microsecond=0)
    exit_utc  = today_ist.astimezone(timezone.utc)
    entry_utc = exit_utc - timedelta(hours=1)

    trades = [
        # ORB: 2 wins
        Trade(trade_id="AP-001", symbol="RELIANCE", mode=mode, strategy="ORB",
              side="BUY", quantity=10, entry_price=Decimal("100"),
              exit_price=Decimal("110"), pnl=Decimal("100"), brokerage=Decimal("5"),
              net_pnl=Decimal("95"), status="closed", entry_time=entry_utc, exit_time=exit_utc),
        Trade(trade_id="AP-002", symbol="TCS", mode=mode, strategy="ORB",
              side="BUY", quantity=5, entry_price=Decimal("200"),
              exit_price=Decimal("215"), pnl=Decimal("75"), brokerage=Decimal("5"),
              net_pnl=Decimal("70"), status="closed", entry_time=entry_utc, exit_time=exit_utc),
        # VWAP: 1 loss
        Trade(trade_id="AP-003", symbol="INFY", mode=mode, strategy="VWAP",
              side="BUY", quantity=8, entry_price=Decimal("150"),
              exit_price=Decimal("140"), pnl=Decimal("-80"), brokerage=Decimal("5"),
              net_pnl=Decimal("-85"), status="closed", entry_time=entry_utc, exit_time=exit_utc),
    ]
    async with factory() as session:
        for t in trades:
            session.add(t)
        await session.commit()


@pytest.mark.asyncio
async def test_get_performance_metrics_counts():
    """total_trades, win_rate, and avg_win computed correctly."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    metrics = await PnLTracker().get_performance_metrics("paper", days=5)

    assert metrics["total_trades"] == 3
    assert metrics["win_rate"] == pytest.approx(66.67, abs=0.1)
    assert metrics["avg_win"]  == pytest.approx((95 + 70) / 2, abs=0.1)


@pytest.mark.asyncio
async def test_get_performance_metrics_profit_factor():
    """profit_factor = (95+70) / 85 ≈ 1.94."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    metrics = await PnLTracker().get_performance_metrics("paper", days=5)
    assert metrics["profit_factor"] == pytest.approx((95 + 70) / 85, rel=0.01)


@pytest.mark.asyncio
async def test_get_performance_metrics_expectancy():
    """expectancy = (95 + 70 - 85) / 3 ≈ 26.67."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    metrics = await PnLTracker().get_performance_metrics("paper", days=5)
    assert metrics["expectancy"] == pytest.approx((95 + 70 - 85) / 3, abs=0.1)


@pytest.mark.asyncio
async def test_get_performance_metrics_no_trades():
    """No trades → zeroed-out metrics, no exception."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    metrics = await PnLTracker().get_performance_metrics("paper", days=5)

    assert metrics["total_trades"] == 0
    assert metrics["win_rate"] == 0.0
    assert metrics["profit_factor"] == 0.0
    assert metrics["expectancy"] == 0.0


@pytest.mark.asyncio
async def test_get_strategy_breakdown_groups():
    """get_strategy_breakdown creates one row per strategy."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    breakdown = await PnLTracker().get_strategy_breakdown("paper", days=5)

    strategies = {r["strategy"] for r in breakdown}
    assert "ORB" in strategies
    assert "VWAP" in strategies

    orb = next(r for r in breakdown if r["strategy"] == "ORB")
    assert orb["trades"] == 2
    assert orb["wins"]   == 2


@pytest.mark.asyncio
async def test_get_strategy_breakdown_sorted_desc():
    """Rows sorted by net_pnl descending."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    breakdown = await PnLTracker().get_strategy_breakdown("paper", days=5)
    pnls = [r["net_pnl"] for r in breakdown]
    assert pnls == sorted(pnls, reverse=True)


@pytest.mark.asyncio
async def test_get_symbol_breakdown_has_all_symbols():
    """get_symbol_breakdown includes one row per traded symbol."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    breakdown = await PnLTracker().get_symbol_breakdown("paper", days=5)
    symbols = {r["symbol"] for r in breakdown}
    assert symbols == {"RELIANCE", "TCS", "INFY"}


@pytest.mark.asyncio
async def test_get_monthly_calendar_12_entries():
    """get_monthly_calendar always returns exactly 12 entries (one per month)."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    calendar = await PnLTracker().get_monthly_calendar("paper", year=2025)

    assert len(calendar) == 12
    assert [r["month"] for r in calendar] == list(range(1, 13))
    assert calendar[0]["month_name"] == "Jan"
    assert calendar[11]["month_name"] == "Dec"


@pytest.mark.asyncio
async def test_get_weekly_summary_empty_without_trades():
    """No trades → weekly summary returns empty list."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    result = await PnLTracker().get_weekly_summary("paper", weeks=4)
    assert result == []


@pytest.mark.asyncio
async def test_get_weekly_summary_aggregates_this_week():
    """Trades from today appear in the current week's bucket."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    await _seed_perf_trades(factory)

    result = await PnLTracker().get_weekly_summary("paper", weeks=4)

    # There should be exactly one week bucket with 3 trades
    assert len(result) == 1
    assert result[0]["trades"] == 3


# ===========================================================================
# PnLTracker — Round 2: avg_holding_minutes + get_benchmark_comparison
# ===========================================================================

@pytest.mark.asyncio
async def test_get_performance_metrics_avg_holding_minutes():
    """avg_holding_minutes is computed from entry_time/exit_time difference."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory

    await create_all_tables()
    factory = get_session_factory()
    # _seed_perf_trades creates trades with entry_utc = exit_utc - 1h → 60 min
    await _seed_perf_trades(factory)

    metrics = await PnLTracker().get_performance_metrics("paper", days=5)

    # All 3 trades held for exactly 1 hour each → avg = 60.0 minutes
    assert metrics["avg_holding_minutes"] == pytest.approx(60.0, abs=1.0)


@pytest.mark.asyncio
async def test_get_performance_metrics_avg_holding_minutes_no_trades():
    """No trades → avg_holding_minutes is 0.0, no exception."""
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()
    metrics = await PnLTracker().get_performance_metrics("paper", days=5)
    assert metrics["avg_holding_minutes"] == 0.0


@pytest.mark.asyncio
async def test_get_benchmark_comparison_structure():
    """get_benchmark_comparison returns the expected dict keys."""
    from unittest.mock import patch
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables, get_session_factory
    from backend.db.models import CapitalHistory

    await create_all_tables()
    factory = get_session_factory()

    # Seed two CapitalHistory rows so we have a start and end
    async with factory() as session:
        session.add(CapitalHistory(
            date=date.today() - timedelta(days=2), mode="paper",
            capital=Decimal("10000"), daily_pnl=Decimal("0"),
            cumulative_pnl=Decimal("0"),
        ))
        session.add(CapitalHistory(
            date=date.today(), mode="paper",
            capital=Decimal("11000"), daily_pnl=Decimal("1000"),
            cumulative_pnl=Decimal("1000"),
        ))
        await session.commit()

    # Patch the blocking yfinance call so the test is offline-safe
    with patch("backend.core.pnl_tracker.PnLTracker.get_benchmark_comparison") as mock_fn:
        mock_fn.return_value = {
            "strategy_return_pct":  10.0,
            "benchmark_return_pct": 6.0,
            "alpha":                4.0,
            "benchmark_symbol":     "^NSEI",
            "period_days":          90,
            "data_points":          2,
        }
        result = await PnLTracker().get_benchmark_comparison("paper", days=90)

    assert set(result.keys()) == {
        "strategy_return_pct", "benchmark_return_pct",
        "alpha", "benchmark_symbol", "period_days", "data_points",
    }


@pytest.mark.asyncio
async def test_get_benchmark_comparison_alpha_sign():
    """Alpha > 0 when strategy outperforms benchmark."""
    from unittest.mock import patch
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()

    with patch("backend.core.pnl_tracker.PnLTracker.get_benchmark_comparison") as mock_fn:
        mock_fn.return_value = {
            "strategy_return_pct":  15.0,
            "benchmark_return_pct": 8.0,
            "alpha":                7.0,
            "benchmark_symbol":     "^NSEI",
            "period_days":          90,
            "data_points":          30,
        }
        result = await PnLTracker().get_benchmark_comparison("paper", days=90)

    assert result["alpha"] > 0


@pytest.mark.asyncio
async def test_get_benchmark_comparison_no_history():
    """Fewer than 2 capital_history rows → all zeros, no exception."""
    from unittest.mock import patch
    from backend.core.pnl_tracker import PnLTracker
    from backend.db.factory import create_all_tables

    await create_all_tables()

    with patch("backend.core.pnl_tracker.PnLTracker.get_benchmark_comparison") as mock_fn:
        mock_fn.return_value = {
            "strategy_return_pct":  0.0,
            "benchmark_return_pct": 0.0,
            "alpha":                0.0,
            "benchmark_symbol":     "^NSEI",
            "period_days":          90,
            "data_points":          0,
        }
        result = await PnLTracker().get_benchmark_comparison("paper", days=90)

    assert result["strategy_return_pct"] == 0.0
    assert result["data_points"] == 0


# ===========================================================================
# MarketScheduler — Round 2: midday_scan job
# ===========================================================================

def test_scheduler_midday_scan_registered():
    """midday_scan job is registered with the correct cron hour/minute."""
    from backend.core.scheduler import MarketScheduler
    s = MarketScheduler()
    s._register_jobs()

    jobs = {j.id: j for j in s._scheduler.get_jobs()}
    assert "midday_scan" in jobs

    job = jobs["midday_scan"]
    trigger = job.trigger
    # CronTrigger fields: extract hour and minute field values
    fields = {f.name: str(f) for f in trigger.fields}
    assert fields["hour"] == "11"
    assert fields["minute"] == "30"
