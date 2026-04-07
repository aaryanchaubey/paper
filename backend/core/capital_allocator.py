"""
Capital Allocator — intelligent capital distribution across strategies.

POC 3 in the platform roadmap. Depends only on POC 1 (Market Intelligence).

Responsibilities:
1. Per-strategy capital allocation with configurable weights
2. Multiple position sizing methods (fixed fraction, Kelly, volatility-adjusted)
3. Regime-aware capital limits (reduce exposure in high-vol)
4. Portfolio heat tracking (total risk exposure across all positions)
5. Drawdown-adjusted sizing (scale down during drawdowns)
6. Dynamic rebalancing based on strategy performance

Architecture:
    CapitalAllocator runs BEFORE strategy scans in the engine loop.
    It produces an AllocationPlan that the RiskManager uses for position sizing.

Usage:
    allocator = CapitalAllocator(capital=100_000, mode="paper")
    plan = await allocator.compute_allocation(strategies, market_context)
    # plan.strategy_allocations = {"ORB": 40000, "VWAP": 35000, "Momentum": 25000}
    # plan.sizing_method = "volatility_adjusted"
    # plan.position_scale = 0.8  (80% of normal size due to drawdown)
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Position Sizing Methods
# ---------------------------------------------------------------------------
class SizingMethod:
    FIXED_FRACTION = "fixed_fraction"
    KELLY = "kelly"
    VOLATILITY_ADJUSTED = "volatility_adjusted"
    EQUAL_WEIGHT = "equal_weight"
    HALF_KELLY = "half_kelly"


# ---------------------------------------------------------------------------
# Data Classes
# ---------------------------------------------------------------------------
@dataclass
class StrategyAllocation:
    """Capital allocation for a single strategy."""
    strategy_name: str
    allocated_capital: float
    weight: float  # 0.0 - 1.0
    max_positions: int
    position_scale: float  # multiplier (0.5 = half size, 1.0 = normal)
    sizing_method: str
    reason: str = ""


@dataclass
class AllocationPlan:
    """Complete capital allocation plan for a trading session."""
    total_capital: float
    available_capital: float  # after reserving safety buffer
    safety_buffer_pct: float
    safety_buffer_amount: float
    strategy_allocations: dict[str, StrategyAllocation]
    portfolio_heat: float  # total risk % across all open positions
    max_portfolio_heat: float
    regime: str  # trending_up, trending_down, range_bound, volatile
    regime_confidence: float
    drawdown_pct: float
    drawdown_scale: float  # 1.0 = normal, 0.5 = halved due to drawdown
    sizing_method: str
    timestamp: str

    def to_dict(self) -> dict:
        return {
            "total_capital": self.total_capital,
            "available_capital": self.available_capital,
            "safety_buffer_pct": self.safety_buffer_pct,
            "safety_buffer_amount": self.safety_buffer_amount,
            "strategy_allocations": {
                k: {
                    "strategy_name": v.strategy_name,
                    "allocated_capital": v.allocated_capital,
                    "weight": v.weight,
                    "max_positions": v.max_positions,
                    "position_scale": v.position_scale,
                    "sizing_method": v.sizing_method,
                    "reason": v.reason,
                }
                for k, v in self.strategy_allocations.items()
            },
            "portfolio_heat": self.portfolio_heat,
            "max_portfolio_heat": self.max_portfolio_heat,
            "regime": self.regime,
            "regime_confidence": self.regime_confidence,
            "drawdown_pct": self.drawdown_pct,
            "drawdown_scale": self.drawdown_scale,
            "sizing_method": self.sizing_method,
            "timestamp": self.timestamp,
        }


@dataclass
class MarketContext:
    """Market conditions used for allocation decisions."""
    nifty_atr_pct: float = 0.0  # ATR as % of price
    nifty_adx: float = 0.0  # ADX trend strength (0-100)
    nifty_rsi: float = 50.0  # RSI (0-100)
    vix_level: float = 15.0  # India VIX equivalent (ATR proxy)
    breadth_ratio: float = 0.5  # advance/decline ratio (0-1)

    @property
    def regime(self) -> str:
        """Classify market regime from indicators."""
        if self.nifty_adx >= 25:
            if self.nifty_rsi > 60:
                return "trending_up"
            elif self.nifty_rsi < 40:
                return "trending_down"
            else:
                return "trending_neutral"
        elif self.vix_level > 25:
            return "volatile"
        else:
            return "range_bound"

    @property
    def regime_confidence(self) -> float:
        """How confident are we in the regime classification."""
        if self.nifty_adx >= 30:
            return min(0.5 + (self.nifty_adx - 20) * 0.02, 0.95)
        return max(0.3, 0.5 - (20 - self.nifty_adx) * 0.02)


# ---------------------------------------------------------------------------
# Strategy Performance Snapshot
# ---------------------------------------------------------------------------
@dataclass
class StrategyPerformance:
    """Performance stats for allocation decisions."""
    name: str
    win_rate: float = 0.5
    profit_factor: float = 1.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    total_trades: int = 0
    recent_pnl: float = 0.0  # last 20 trades net P&L
    sharpe: float = 0.0
    max_drawdown_pct: float = 0.0
    config_weight: float = 1.0  # user-configured weight (0-1)


# ---------------------------------------------------------------------------
# Capital Allocator
# ---------------------------------------------------------------------------
class CapitalAllocator:
    """
    Intelligent capital distribution engine.

    Runs before each strategy scan cycle to determine:
    - How much capital each strategy gets
    - What position sizing method to use
    - What scale factor to apply (drawdown adjustment)
    """

    def __init__(
        self,
        total_capital: float = 10_000,
        mode: str = "paper",
        safety_buffer_pct: float = 10.0,
        max_portfolio_heat_pct: float = 6.0,
        drawdown_threshold_pct: float = 3.0,
        drawdown_scale_factor: float = 0.5,
    ) -> None:
        self.total_capital = total_capital
        self.mode = mode
        self.safety_buffer_pct = safety_buffer_pct
        self.max_portfolio_heat_pct = max_portfolio_heat_pct
        self.drawdown_threshold_pct = drawdown_threshold_pct
        self.drawdown_scale_factor = drawdown_scale_factor

    async def compute_allocation(
        self,
        strategies: list[StrategyPerformance],
        market_context: MarketContext | None = None,
        current_drawdown_pct: float = 0.0,
        open_position_count: int = 0,
        open_position_risk_pct: float = 0.0,
    ) -> AllocationPlan:
        """
        Compute the capital allocation plan for this scan cycle.

        Args:
            strategies: Performance stats for each enabled strategy
            market_context: Current market regime/volatility data
            current_drawdown_pct: Current peak-to-trough drawdown
            open_position_count: Number of currently open positions
            open_position_risk_pct: Total risk % of open positions
        """
        ctx = market_context or MarketContext()

        # 1. Reserve safety buffer
        buffer = self.total_capital * (self.safety_buffer_pct / 100)
        available = self.total_capital - buffer

        # 2. Drawdown adjustment — scale down during drawdowns
        drawdown_scale = 1.0
        if current_drawdown_pct >= self.drawdown_threshold_pct:
            # Linear scale-down: at threshold = scale_factor, at 2x threshold = scale_factor^2
            severity = current_drawdown_pct / self.drawdown_threshold_pct
            drawdown_scale = max(
                self.drawdown_scale_factor ** severity,
                0.25,  # never go below 25% of normal
            )
            available *= drawdown_scale

        # 3. Regime adjustment — reduce capital in volatile/unclear regimes
        regime = ctx.regime
        regime_multiplier = _regime_capital_multiplier(regime)
        available *= regime_multiplier

        # 4. Compute strategy weights
        weights = _compute_strategy_weights(strategies, regime)

        # 5. Determine sizing method per strategy
        sizing_method = _select_sizing_method(ctx, current_drawdown_pct)

        # 6. Build allocation plan
        allocations: dict[str, StrategyAllocation] = {}
        for strat in strategies:
            weight = weights.get(strat.name, 0.0)
            alloc_capital = available * weight

            # Max positions per strategy based on allocation
            max_pos = max(1, int(weight * 5))  # scale 0-5 positions by weight

            # Position scale based on strategy performance
            perf_scale = _performance_scale(strat)

            allocations[strat.name] = StrategyAllocation(
                strategy_name=strat.name,
                allocated_capital=round(alloc_capital, 2),
                weight=round(weight, 3),
                max_positions=max_pos,
                position_scale=round(drawdown_scale * perf_scale * regime_multiplier, 2),
                sizing_method=sizing_method,
                reason=_build_reason(strat, regime, drawdown_scale, perf_scale),
            )

        return AllocationPlan(
            total_capital=self.total_capital,
            available_capital=round(available, 2),
            safety_buffer_pct=self.safety_buffer_pct,
            safety_buffer_amount=round(buffer, 2),
            strategy_allocations=allocations,
            portfolio_heat=open_position_risk_pct,
            max_portfolio_heat=self.max_portfolio_heat_pct,
            regime=regime,
            regime_confidence=round(ctx.regime_confidence, 2),
            drawdown_pct=current_drawdown_pct,
            drawdown_scale=round(drawdown_scale, 2),
            sizing_method=sizing_method,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def kelly_quantity(
        self,
        win_rate: float,
        avg_win: float,
        avg_loss: float,
        entry_price: float,
        stop_loss: float,
        capital: float,
        fraction: float = 0.5,  # half-Kelly by default
    ) -> int:
        """
        Kelly Criterion position sizing.

        Full Kelly: f* = (bp - q) / b
        where b = avg_win/avg_loss, p = win_rate, q = 1 - p

        We use half-Kelly by default for safety.
        """
        if avg_loss <= 0 or entry_price <= 0:
            return 0

        b = avg_win / avg_loss if avg_loss > 0 else 1.0
        p = win_rate
        q = 1 - p

        kelly_fraction = (b * p - q) / b
        if kelly_fraction <= 0:
            return 0  # Kelly says don't bet

        # Apply fraction (half-Kelly, quarter-Kelly, etc.)
        adjusted = kelly_fraction * fraction

        # Convert to quantity
        risk_per_share = abs(entry_price - stop_loss) if stop_loss > 0 else entry_price * 0.01
        risk_amount = capital * adjusted
        quantity = int(risk_amount / risk_per_share) if risk_per_share > 0 else 0

        return max(quantity, 0)

    def volatility_adjusted_quantity(
        self,
        entry_price: float,
        stop_loss: float,
        atr: float,
        capital: float,
        risk_pct: float = 1.0,
        atr_multiplier: float = 2.0,
    ) -> int:
        """
        Volatility-adjusted position sizing using ATR.

        Wider ATR = smaller position (inverse relationship).
        quantity = (capital * risk_pct) / (atr * atr_multiplier)
        """
        if atr <= 0 or entry_price <= 0:
            return 0

        risk_amount = capital * (risk_pct / 100)
        vol_risk = atr * atr_multiplier
        quantity = int(risk_amount / vol_risk) if vol_risk > 0 else 0

        # Also cap by stop loss distance
        if stop_loss > 0:
            sl_risk = abs(entry_price - stop_loss)
            if sl_risk > 0:
                sl_qty = int(risk_amount / sl_risk)
                quantity = min(quantity, sl_qty)

        return max(quantity, 0)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _regime_capital_multiplier(regime: str) -> float:
    """Capital multiplier based on market regime."""
    return {
        "trending_up": 1.0,       # full capital in uptrend
        "trending_down": 0.7,     # reduce in downtrend
        "trending_neutral": 0.85, # slight reduction
        "range_bound": 0.8,       # reduce in chop
        "volatile": 0.5,          # significantly reduce in high vol
    }.get(regime, 0.8)


def _compute_strategy_weights(
    strategies: list[StrategyPerformance],
    regime: str,
) -> dict[str, float]:
    """
    Compute capital weight for each strategy.

    Uses a combination of:
    1. User-configured weight (config_weight)
    2. Historical performance (Sharpe ratio)
    3. Regime suitability
    """
    if not strategies:
        return {}

    # Regime-strategy suitability multipliers
    regime_suitability = {
        "trending_up": {"ORB": 1.2, "Momentum": 1.3, "VWAP": 0.7},
        "trending_down": {"ORB": 1.0, "Momentum": 0.8, "VWAP": 0.9},
        "range_bound": {"ORB": 0.6, "Momentum": 0.5, "VWAP": 1.4},
        "volatile": {"ORB": 0.8, "Momentum": 0.7, "VWAP": 1.1},
        "trending_neutral": {"ORB": 1.0, "Momentum": 1.0, "VWAP": 1.0},
    }

    suitability = regime_suitability.get(regime, {})

    raw_weights: dict[str, float] = {}
    for s in strategies:
        # Base weight from config
        base = s.config_weight

        # Performance adjustment: boost strategies with better Sharpe
        perf_bonus = 1.0
        if s.total_trades >= 10:
            perf_bonus = max(0.5, min(1.5, 0.5 + s.sharpe * 0.5))

        # Regime suitability
        regime_mult = suitability.get(s.name, 1.0)

        raw_weights[s.name] = base * perf_bonus * regime_mult

    # Normalize to sum to 1.0
    total = sum(raw_weights.values())
    if total <= 0:
        equal = 1.0 / len(strategies) if strategies else 0
        return {s.name: equal for s in strategies}

    return {name: w / total for name, w in raw_weights.items()}


def _select_sizing_method(ctx: MarketContext, drawdown_pct: float) -> str:
    """Select the best sizing method for current conditions."""
    if drawdown_pct >= 5.0:
        return SizingMethod.EQUAL_WEIGHT  # conservative during deep drawdown
    if ctx.vix_level > 20:
        return SizingMethod.VOLATILITY_ADJUSTED
    if ctx.nifty_adx >= 25:
        return SizingMethod.HALF_KELLY  # trending = use Kelly
    return SizingMethod.FIXED_FRACTION  # default


def _performance_scale(strat: StrategyPerformance) -> float:
    """Scale position size based on recent strategy performance."""
    if strat.total_trades < 5:
        return 0.7  # new strategy — start cautious

    if strat.win_rate >= 0.6 and strat.profit_factor >= 1.5:
        return 1.2  # performing well — slight increase
    elif strat.win_rate < 0.4 or strat.profit_factor < 0.8:
        return 0.6  # underperforming — reduce
    elif strat.max_drawdown_pct > 10:
        return 0.5  # high drawdown history — reduce
    return 1.0


def _build_reason(
    strat: StrategyPerformance,
    regime: str,
    drawdown_scale: float,
    perf_scale: float,
) -> str:
    """Build human-readable allocation reason."""
    parts = []
    if drawdown_scale < 1.0:
        parts.append(f"drawdown adjusted ({drawdown_scale:.0%})")
    if perf_scale > 1.0:
        parts.append(f"performance boost ({perf_scale:.0%})")
    elif perf_scale < 1.0:
        parts.append(f"underperformance reduction ({perf_scale:.0%})")
    parts.append(f"regime: {regime}")
    if strat.total_trades < 5:
        parts.append("new strategy — cautious sizing")
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# Fetch helpers — build context from existing modules
# ---------------------------------------------------------------------------

async def build_market_context() -> MarketContext:
    """Build MarketContext from the data layer (POC 1)."""
    ctx = MarketContext()
    try:
        from backend.data.fetcher import MarketDataFetcher
        from backend.data.indicators import TechnicalIndicators
        import pandas as pd

        fetcher = MarketDataFetcher()

        # Get Nifty 50 data
        nifty_candles = await fetcher.get_ohlcv("NIFTY 50", "1d", 30)
        if nifty_candles and len(nifty_candles) >= 15:
            df = pd.DataFrame(nifty_candles)
            df.columns = [c.lower() for c in df.columns]

            # ATR as % of price
            atr_series = TechnicalIndicators.atr(df, period=14)
            if hasattr(atr_series, 'iloc'):
                atr_val = float(atr_series.iloc[-1])
            else:
                atr_val = float(atr_series) if atr_series else 0
            last_close = float(df["close"].iloc[-1])
            ctx.nifty_atr_pct = (atr_val / last_close * 100) if last_close > 0 else 0

            # VIX proxy = ATR% * 16 (rough annualization)
            ctx.vix_level = ctx.nifty_atr_pct * 16

            # RSI
            rsi_series = TechnicalIndicators.rsi(df["close"], period=14)
            if hasattr(rsi_series, 'iloc'):
                ctx.nifty_rsi = float(rsi_series.iloc[-1])

            # ADX
            adx_data = TechnicalIndicators.adx(df, period=14)
            if isinstance(adx_data, dict) and "adx" in adx_data:
                adx_series = adx_data["adx"]
                if hasattr(adx_series, 'iloc'):
                    ctx.nifty_adx = float(adx_series.iloc[-1])

    except Exception as exc:
        logger.debug("Failed to build market context: %s", exc)

    return ctx


async def build_strategy_performances(mode: str) -> list[StrategyPerformance]:
    """Load strategy performance stats from DB."""
    perfs: list[StrategyPerformance] = []
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Strategy as StrategyModel
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(select(StrategyModel))
            for s in result.scalars().all():
                enabled = s.paper_enabled if mode == "paper" else s.live_enabled
                if not enabled:
                    continue

                # Get user-configured weight from params (default 1.0)
                params = s.params or {}
                config_weight = float(params.get("capital_weight", 1.0))

                perfs.append(StrategyPerformance(
                    name=s.name,
                    win_rate=(s.win_rate or 0) / 100 if (s.win_rate or 0) > 1 else (s.win_rate or 0.5),
                    profit_factor=1.0,  # would need historical trades to compute
                    avg_win=float(s.avg_pnl or 0) if (s.avg_pnl or 0) > 0 else 100,
                    avg_loss=abs(float(s.avg_pnl or 0)) if (s.avg_pnl or 0) < 0 else 50,
                    total_trades=s.total_trades or 0,
                    recent_pnl=float(s.total_pnl or 0),
                    sharpe=0.0,
                    max_drawdown_pct=0.0,
                    config_weight=config_weight,
                ))
    except Exception as exc:
        logger.debug("Failed to load strategy performances: %s", exc)

    return perfs


async def get_current_drawdown(mode: str) -> float:
    """Get current drawdown % from capital history."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import CapitalHistory
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(CapitalHistory.drawdown_pct)
                .where(CapitalHistory.mode == mode)
                .order_by(CapitalHistory.date.desc())
                .limit(1)
            )
            dd = result.scalar_one_or_none()
            return float(dd) if dd else 0.0
    except Exception:
        return 0.0
