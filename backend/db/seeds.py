"""
Seed data for the algo trading platform.

All seeds are idempotent — safe to run multiple times. Existing rows are
skipped (upsert by natural key), so you can re-run after schema changes.

Usage
-----
    import asyncio
    from backend.db.factory import get_session_factory
    from backend.db.seeds import run_seeds

    async def main():
        factory = get_session_factory()
        async with factory() as session:
            await run_seeds(session)

    asyncio.run(main())
"""
import logging
import uuid
from datetime import date, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    CapitalHistory,
    DailyPnL,
    Goal,
    GoalMilestone,
    LLMProvider,
    Setting,
    Strategy,
    Trade,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Default settings (16 entries — 13 core + 3 Telegram)
# ---------------------------------------------------------------------------
DEFAULT_SETTINGS: list[dict] = [
    {
        "key": "active_mode",
        "value": "paper",
        "type": "string",
        "description": "Active trading mode: paper or live",
    },
    {
        "key": "paper_provider",
        "value": "internal",
        "type": "string",
        "description": "Broker provider for paper trading",
    },
    {
        "key": "live_provider",
        "value": "dhan",
        "type": "string",
        "description": "Broker provider for live trading",
    },
    {
        "key": "active_llm",
        "value": "litellm",
        "type": "string",
        "description": "Active LLM provider for signal analysis and reviews",
    },
    {
        "key": "paper_capital",
        "value": "10000",
        "type": "number",
        "description": "Starting paper trading capital (INR)",
    },
    {
        "key": "live_capital",
        "value": "10000",
        "type": "number",
        "description": "Starting live trading capital (INR)",
    },
    {
        "key": "max_daily_loss_pct",
        "value": "0.5",
        "type": "number",
        "description": "Maximum daily loss % before trading halts",
    },
    {
        "key": "max_positions",
        "value": "3",
        "type": "number",
        "description": "Maximum concurrent open positions",
    },
    {
        "key": "risk_per_trade_pct",
        "value": "1.0",
        "type": "number",
        "description": "Capital risk per trade as % of available capital",
    },
    {
        "key": "min_signal_confidence",
        "value": "0.60",
        "type": "number",
        "description": "Minimum LLM signal confidence score to enter a trade",
    },
    {
        "key": "target_daily_pct",
        "value": "0.15",
        "type": "number",
        "description": "Target daily profit as % of capital",
    },
    {
        "key": "db_type",
        "value": "postgresql",
        "type": "string",
        "description": "Database backend: postgresql | sqlite | mysql",
    },
    {
        "key": "goal_target",
        "value": "10000000",
        "type": "number",
        "description": "Goal target amount in INR (default 1 Crore; set to 10 Crore = 100000000)",
    },
    # Telegram notification settings (Agent 2)
    {
        "key": "telegram_enabled",
        "value": "false",
        "type": "string",
        "description": "Enable Telegram trade alerts (set to true after configuring bot token)",
    },
    {
        "key": "telegram_bot_token",
        "value": "",
        "type": "secret",
        "description": "Telegram bot token from @BotFather",
    },
    {
        "key": "telegram_chat_id",
        "value": "",
        "type": "string",
        "description": "Telegram chat/group ID for trade alerts",
    },
]

# ---------------------------------------------------------------------------
# Default strategies (3 entries)
# ---------------------------------------------------------------------------
DEFAULT_STRATEGIES: list[dict] = [
    {
        "name": "ORB",
        "display_name": "Opening Range Breakout",
        "description": (
            "Trades breakout from the first 15-minute candle range. "
            "Entry on breakout candle close with buffer, stop at range opposite."
        ),
        "paper_enabled": True,
        "live_enabled": False,
        "params": {
            "range_minutes": 15,
            "breakout_buffer_pct": 0.1,
            "stop_loss_pct": 0.3,
            "target_multiplier": 2.0,
            "max_trades_per_day": 3,
            "entry_window_end": "10:15",
            "allowed_symbols": ["NIFTY50", "BANKNIFTY"],
        },
    },
    {
        "name": "VWAP",
        "display_name": "VWAP Mean Reversion",
        "description": (
            "Fades extreme deviations from VWAP. "
            "Long when price dips below VWAP by threshold, short when above."
        ),
        "paper_enabled": True,
        "live_enabled": False,
        "params": {
            "deviation_threshold_pct": 0.5,
            "stop_loss_pct": 0.25,
            "target_pct": 0.3,
            "max_trades_per_day": 5,
            "min_volume_ratio": 1.5,
            "allowed_symbols": ["NIFTY50", "BANKNIFTY", "FINNIFTY"],
        },
    },
    {
        "name": "Momentum",
        "display_name": "Momentum Breakout",
        "description": (
            "Rides momentum on high-volume breakouts confirmed by RSI. "
            "Exits on RSI overbought / stop loss."
        ),
        "paper_enabled": False,
        "live_enabled": False,
        "params": {
            "rsi_entry_threshold": 60,
            "rsi_exit_threshold": 75,
            "volume_surge_multiplier": 2.0,
            "stop_loss_pct": 0.4,
            "target_pct": 0.8,
            "max_trades_per_day": 4,
            "lookback_periods": 14,
        },
    },
    # --- Swing strategies (POC 5) ---
    {
        "name": "SwingTrend",
        "display_name": "Swing Trend Following",
        "description": (
            "Multi-day trend following using EMA crossover (20/50) with ADX confirmation. "
            "Enters on pullbacks to 20 EMA. Holds 2-10 days with trailing stop."
        ),
        "paper_enabled": True,
        "live_enabled": False,
        "params": {
            "ema_fast": 20,
            "ema_slow": 50,
            "adx_threshold": 25,
            "rsi_buy_low": 40,
            "rsi_buy_high": 70,
            "pullback_threshold_pct": 1.0,
            "risk_reward": 2.0,
            "trailing_stop_pct": 3.0,
            "trail_activation_pct": 2.0,
            "max_holding_days": 10,
            "max_trades_per_day": 3,
            "capital_weight": 1.0,
        },
    },
    {
        "name": "SwingPullback",
        "display_name": "Swing Pullback Entry",
        "description": (
            "Buys pullbacks in strong uptrends (above 200 EMA). Enters near 20 EMA support "
            "with RSI bounce confirmation. Holds 3-7 days."
        ),
        "paper_enabled": True,
        "live_enabled": False,
        "params": {
            "trend_ema": 200,
            "support_ema": 20,
            "mid_ema": 50,
            "rsi_bounce_low": 35,
            "rsi_bounce_high": 55,
            "min_pullback_pct": 2.0,
            "max_pullback_pct": 8.0,
            "risk_reward": 1.5,
            "trailing_stop_pct": 2.5,
            "trail_activation_pct": 1.5,
            "max_holding_days": 7,
            "max_trades_per_day": 2,
            "capital_weight": 0.8,
        },
    },
    {
        "name": "SwingBreakout",
        "display_name": "Swing Breakout Continuation",
        "description": (
            "Catches Bollinger Band squeeze breakouts, 52-week high breakouts, and gap-up continuations. "
            "Requires 2x volume surge. Holds up to 15 days with 4% trailing stop."
        ),
        "paper_enabled": False,
        "live_enabled": False,
        "params": {
            "volume_surge": 2.0,
            "bb_squeeze_threshold": 2.0,
            "retest_tolerance_pct": 1.5,
            "near_52w_high_pct": 3.0,
            "risk_reward": 2.0,
            "trailing_stop_pct": 4.0,
            "trail_activation_pct": 3.0,
            "max_holding_days": 15,
            "max_trades_per_day": 2,
            "capital_weight": 0.7,
        },
    },
]

# ---------------------------------------------------------------------------
# Goal milestones (9 entries — 50K → 10Cr)
# ---------------------------------------------------------------------------
DEFAULT_MILESTONES: list[dict] = [
    {"label": "50K",  "target_amount": Decimal("50000")},
    {"label": "1L",   "target_amount": Decimal("100000")},
    {"label": "5L",   "target_amount": Decimal("500000")},
    {"label": "10L",  "target_amount": Decimal("1000000")},
    {"label": "25L",  "target_amount": Decimal("2500000")},
    {"label": "50L",  "target_amount": Decimal("5000000")},
    {"label": "1Cr",  "target_amount": Decimal("10000000")},
    {"label": "5Cr",  "target_amount": Decimal("50000000")},
    {"label": "10Cr", "target_amount": Decimal("100000000")},
]

# ---------------------------------------------------------------------------
# LLM providers (6 entries)
# ---------------------------------------------------------------------------
DEFAULT_LLM_PROVIDERS: list[dict] = [
    {
        "name": "litellm",
        "display_name": "LiteLLM (Proxy)",
        "default_model": "gpt-4o-mini",
        "base_url": "http://localhost:4000",
        "fallback_order": 1,
        "is_active": True,
    },
    {
        "name": "claude",
        "display_name": "Anthropic Claude",
        "default_model": "claude-3-5-sonnet-20241022",
        "fallback_order": 2,
        "is_active": False,
    },
    {
        "name": "gpt",
        "display_name": "OpenAI GPT",
        "default_model": "gpt-4o",
        "fallback_order": 3,
        "is_active": False,
    },
    {
        "name": "deepseek",
        "display_name": "DeepSeek",
        "default_model": "deepseek-chat",
        "fallback_order": 4,
        "is_active": False,
    },
    {
        "name": "gemini",
        "display_name": "Google Gemini",
        "default_model": "gemini-1.5-pro",
        "fallback_order": 5,
        "is_active": False,
    },
    {
        "name": "mistral",
        "display_name": "Mistral AI",
        "default_model": "mistral-large-latest",
        "fallback_order": 6,
        "is_active": False,
    },
]


# ---------------------------------------------------------------------------
# Demo trade data — 10 paper trades over the last 5 trading days
# ---------------------------------------------------------------------------
def _build_demo_trades(base_date: date) -> list[dict]:
    """Generate 10 realistic paper trades across 5 trading days."""
    from datetime import datetime as dt

    def _ts(d: date, h: int, m: int) -> "dt":
        return dt(d.year, d.month, d.day, h, m, tzinfo=timezone.utc)

    # 5 trading days ending on base_date (skip weekends)
    days: list[date] = []
    d = base_date
    while len(days) < 5:
        if d.weekday() < 5:  # Mon-Fri
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()  # oldest first

    return [
        # Day 1 — 2 trades (ORB)
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "NIFTY50", "strategy": "ORB",
            "side": "BUY", "quantity": 50,
            "entry_price": Decimal("22450.00"), "exit_price": Decimal("22520.00"),
            "stop_loss": Decimal("22400.00"), "target": Decimal("22590.00"),
            "entry_time": _ts(days[0], 9, 20), "exit_time": _ts(days[0], 10, 45),
            "status": "closed", "pnl": Decimal("3500.00"), "pnl_pct": 0.31,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("3460.00"),
            "signal_confidence": 0.78, "exit_reason": "target_hit",
        },
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "BANKNIFTY", "strategy": "ORB",
            "side": "SELL", "quantity": 25,
            "entry_price": Decimal("48200.00"), "exit_price": Decimal("48350.00"),
            "stop_loss": Decimal("48400.00"), "target": Decimal("47900.00"),
            "entry_time": _ts(days[0], 9, 25), "exit_time": _ts(days[0], 11, 30),
            "status": "closed", "pnl": Decimal("-3750.00"), "pnl_pct": -0.31,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("-3790.00"),
            "signal_confidence": 0.65, "exit_reason": "stop_loss",
        },
        # Day 2 — 2 trades (VWAP + ORB)
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "NIFTY50", "strategy": "VWAP",
            "side": "BUY", "quantity": 50,
            "entry_price": Decimal("22380.00"), "exit_price": Decimal("22430.00"),
            "stop_loss": Decimal("22340.00"), "target": Decimal("22470.00"),
            "entry_time": _ts(days[1], 10, 5), "exit_time": _ts(days[1], 12, 0),
            "status": "closed", "pnl": Decimal("2500.00"), "pnl_pct": 0.22,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("2460.00"),
            "signal_confidence": 0.82, "exit_reason": "target_hit",
        },
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "BANKNIFTY", "strategy": "ORB",
            "side": "BUY", "quantity": 25,
            "entry_price": Decimal("48050.00"), "exit_price": Decimal("48180.00"),
            "stop_loss": Decimal("47950.00"), "target": Decimal("48300.00"),
            "entry_time": _ts(days[1], 9, 20), "exit_time": _ts(days[1], 10, 50),
            "status": "closed", "pnl": Decimal("3250.00"), "pnl_pct": 0.27,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("3210.00"),
            "signal_confidence": 0.71, "exit_reason": "target_hit",
        },
        # Day 3 — 2 trades (ORB + VWAP)
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "NIFTY50", "strategy": "ORB",
            "side": "SELL", "quantity": 50,
            "entry_price": Decimal("22550.00"), "exit_price": Decimal("22490.00"),
            "stop_loss": Decimal("22610.00"), "target": Decimal("22430.00"),
            "entry_time": _ts(days[2], 9, 18), "exit_time": _ts(days[2], 11, 15),
            "status": "closed", "pnl": Decimal("3000.00"), "pnl_pct": 0.27,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("2960.00"),
            "signal_confidence": 0.75, "exit_reason": "target_hit",
        },
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "FINNIFTY", "strategy": "VWAP",
            "side": "BUY", "quantity": 40,
            "entry_price": Decimal("21200.00"), "exit_price": Decimal("21150.00"),
            "stop_loss": Decimal("21100.00"), "target": Decimal("21300.00"),
            "entry_time": _ts(days[2], 10, 30), "exit_time": _ts(days[2], 13, 0),
            "status": "closed", "pnl": Decimal("-2000.00"), "pnl_pct": -0.24,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("-2040.00"),
            "signal_confidence": 0.62, "exit_reason": "stop_loss",
        },
        # Day 4 — 2 trades (VWAP + ORB)
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "BANKNIFTY", "strategy": "VWAP",
            "side": "SELL", "quantity": 25,
            "entry_price": Decimal("48500.00"), "exit_price": Decimal("48380.00"),
            "stop_loss": Decimal("48600.00"), "target": Decimal("48200.00"),
            "entry_time": _ts(days[3], 10, 10), "exit_time": _ts(days[3], 12, 45),
            "status": "closed", "pnl": Decimal("3000.00"), "pnl_pct": 0.25,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("2960.00"),
            "signal_confidence": 0.80, "exit_reason": "target_hit",
        },
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "NIFTY50", "strategy": "ORB",
            "side": "BUY", "quantity": 50,
            "entry_price": Decimal("22600.00"), "exit_price": Decimal("22680.00"),
            "stop_loss": Decimal("22550.00"), "target": Decimal("22750.00"),
            "entry_time": _ts(days[3], 9, 22), "exit_time": _ts(days[3], 10, 55),
            "status": "closed", "pnl": Decimal("4000.00"), "pnl_pct": 0.35,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("3960.00"),
            "signal_confidence": 0.85, "exit_reason": "target_hit",
        },
        # Day 5 — 2 trades (1 closed, 1 open)
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "NIFTY50", "strategy": "VWAP",
            "side": "BUY", "quantity": 50,
            "entry_price": Decimal("22700.00"), "exit_price": Decimal("22770.00"),
            "stop_loss": Decimal("22650.00"), "target": Decimal("22820.00"),
            "entry_time": _ts(days[4], 10, 0), "exit_time": _ts(days[4], 13, 15),
            "status": "closed", "pnl": Decimal("3500.00"), "pnl_pct": 0.31,
            "brokerage": Decimal("40.00"), "net_pnl": Decimal("3460.00"),
            "signal_confidence": 0.77, "exit_reason": "target_hit",
        },
        {
            "trade_id": f"SEED-{uuid.uuid4().hex[:8]}",
            "mode": "paper", "symbol": "BANKNIFTY", "strategy": "ORB",
            "side": "BUY", "quantity": 25,
            "entry_price": Decimal("48600.00"), "exit_price": None,
            "stop_loss": Decimal("48500.00"), "target": Decimal("48800.00"),
            "entry_time": _ts(days[4], 9, 20), "exit_time": None,
            "status": "open", "pnl": None, "pnl_pct": None,
            "brokerage": Decimal("0"), "net_pnl": None,
            "signal_confidence": 0.73, "exit_reason": None,
        },
    ]


def _build_demo_daily_pnl(base_date: date) -> list[dict]:
    """Generate 5 days of aggregated P&L data matching the demo trades."""
    days: list[date] = []
    d = base_date
    while len(days) < 5:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()

    # Net P&L per day (matching trades above, after brokerage)
    daily_nets = [
        Decimal("-330.00"),    # Day 1: 3460 - 3790
        Decimal("5670.00"),   # Day 2: 2460 + 3210
        Decimal("920.00"),    # Day 3: 2960 - 2040
        Decimal("6920.00"),   # Day 4: 2960 + 3960
        Decimal("3460.00"),   # Day 5: 3460 (open trade not counted)
    ]

    return [
        {
            "date": days[i],
            "paper_pnl": daily_nets[i],
            "paper_pnl_pct": float(daily_nets[i] / Decimal("10000") * 100),
            "paper_trades": 2,
            "paper_wins": 1 if i == 0 else 2 if daily_nets[i] > 0 else 1,
            "paper_capital_eod": Decimal("10000") + sum(daily_nets[: i + 1]),
            "live_pnl": Decimal("0"),
            "live_pnl_pct": 0.0,
            "live_trades": 0,
            "live_wins": 0,
            "market_mood": ["bearish", "bullish", "neutral", "bullish", "bullish"][i],
        }
        for i in range(5)
    ]


def _build_demo_capital_history(base_date: date) -> list[dict]:
    """Generate 5 days of capital history matching the demo trades."""
    days: list[date] = []
    d = base_date
    while len(days) < 5:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()

    daily_nets = [
        Decimal("-330.00"),
        Decimal("5670.00"),
        Decimal("920.00"),
        Decimal("6920.00"),
        Decimal("3460.00"),
    ]

    capital = Decimal("10000.00")
    peak = capital
    records = []
    cumulative = Decimal("0")

    for i in range(5):
        cumulative += daily_nets[i]
        capital += daily_nets[i]
        if capital > peak:
            peak = capital
        dd_pct = float((peak - capital) / peak * 100) if peak > 0 else 0.0

        records.append({
            "date": days[i],
            "mode": "paper",
            "capital": capital,
            "daily_pnl": daily_nets[i],
            "cumulative_pnl": cumulative,
            "peak_capital": peak,
            "drawdown_pct": dd_pct,
        })

    return records


# ---------------------------------------------------------------------------
# Individual seed functions
# ---------------------------------------------------------------------------
async def seed_settings(session: AsyncSession) -> int:
    added = 0
    for item in DEFAULT_SETTINGS:
        result = await session.execute(select(Setting).where(Setting.key == item["key"]))
        if result.scalar_one_or_none() is None:
            session.add(Setting(**item))
            added += 1
    await session.flush()
    logger.info("Settings: %d new row(s) inserted.", added)
    return added


async def seed_strategies(session: AsyncSession) -> int:
    added = 0
    for item in DEFAULT_STRATEGIES:
        result = await session.execute(select(Strategy).where(Strategy.name == item["name"]))
        if result.scalar_one_or_none() is None:
            session.add(Strategy(**item))
            added += 1
    await session.flush()
    logger.info("Strategies: %d new row(s) inserted.", added)
    return added


async def seed_goal_and_milestones(session: AsyncSession) -> None:
    # Filter by name to avoid crash when multiple goals exist
    result = await session.execute(
        select(Goal).where(Goal.name == "10 Crore Journey")
    )
    if result.scalar_one_or_none() is not None:
        logger.info("Goal already exists — skipping.")
        return

    goal = Goal(
        name="10 Crore Journey",
        target_amount=Decimal("100000000"),  # 10 Crore
        initial_capital=Decimal("10000"),
        start_date=date.today(),
        daily_growth_rate=0.5,
        monthly_topup=Decimal("0"),
    )
    session.add(goal)
    await session.flush()  # populate goal.id

    for item in DEFAULT_MILESTONES:
        session.add(GoalMilestone(goal_id=goal.id, **item))
    await session.flush()
    logger.info("Goal and %d milestones seeded.", len(DEFAULT_MILESTONES))


async def seed_llm_providers(session: AsyncSession) -> int:
    added = 0
    for item in DEFAULT_LLM_PROVIDERS:
        result = await session.execute(select(LLMProvider).where(LLMProvider.name == item["name"]))
        if result.scalar_one_or_none() is None:
            session.add(LLMProvider(**item))
            added += 1
    await session.flush()
    logger.info("LLM providers: %d new row(s) inserted.", added)
    return added


async def seed_demo_trades(session: AsyncSession) -> int:
    """Seed 10 demo paper trades so the frontend has data to render."""
    # Check if any seed trades already exist
    result = await session.execute(
        select(Trade).where(Trade.trade_id.like("SEED-%")).limit(1)
    )
    if result.scalar_one_or_none() is not None:
        logger.info("Demo trades already exist — skipping.")
        return 0

    trades = _build_demo_trades(date.today())
    for t in trades:
        session.add(Trade(**t))
    await session.flush()
    logger.info("Demo trades: %d row(s) inserted.", len(trades))
    return len(trades)


async def seed_demo_daily_pnl(session: AsyncSession) -> int:
    """Seed 5 days of aggregated P&L data."""
    records = _build_demo_daily_pnl(date.today())
    added = 0
    for rec in records:
        result = await session.execute(
            select(DailyPnL).where(DailyPnL.date == rec["date"])
        )
        if result.scalar_one_or_none() is None:
            session.add(DailyPnL(**rec))
            added += 1
    await session.flush()
    logger.info("Daily P&L: %d new row(s) inserted.", added)
    return added


async def seed_demo_capital_history(session: AsyncSession) -> int:
    """Seed 5 days of capital history."""
    records = _build_demo_capital_history(date.today())
    added = 0
    for rec in records:
        result = await session.execute(
            select(CapitalHistory).where(
                CapitalHistory.date == rec["date"],
                CapitalHistory.mode == rec["mode"],
            )
        )
        if result.scalar_one_or_none() is None:
            session.add(CapitalHistory(**rec))
            added += 1
    await session.flush()
    logger.info("Capital history: %d new row(s) inserted.", added)
    return added


# ---------------------------------------------------------------------------
# Master entry point
# ---------------------------------------------------------------------------
async def run_seeds(session: AsyncSession) -> None:
    """
    Run all seeds inside a single transaction.

    Idempotent — skips rows that already exist.
    Rolls back everything if any seed fails.
    """
    try:
        await seed_settings(session)
        await seed_strategies(session)
        await seed_goal_and_milestones(session)
        await seed_llm_providers(session)
        await seed_demo_trades(session)
        await seed_demo_daily_pnl(session)
        await seed_demo_capital_history(session)
        await session.commit()
        logger.info("All seeds completed successfully.")
    except Exception:
        await session.rollback()
        logger.exception("Seed transaction rolled back due to error.")
        raise
