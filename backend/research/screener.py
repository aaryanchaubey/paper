"""
Multi-Criteria Stock Screener — filter Nifty 100 stocks by fundamentals + technicals.

Supports filtering by:
- Valuation: PE, PB, dividend yield
- Quality: ROE, margins, debt
- Growth: revenue growth, earnings growth
- Technicals: RSI, 52W position, EMA alignment, volume
- Sector: filter by sector
- Market cap: large / mid / small

Results are scored and ranked for easy comparison.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

SCREENER_CACHE_TTL = 1800  # 30 minutes


@dataclass
class ScreenerCriteria:
    """Screening filter criteria."""
    # Valuation
    max_pe: Optional[float] = None
    max_pb: Optional[float] = None
    min_dividend_yield: Optional[float] = None

    # Quality
    min_roe: Optional[float] = None
    min_net_margin: Optional[float] = None
    max_debt_to_equity: Optional[float] = None

    # Growth
    min_revenue_growth: Optional[float] = None
    min_earnings_growth: Optional[float] = None

    # Technicals
    rsi_min: Optional[float] = None
    rsi_max: Optional[float] = None
    near_52w_high_pct: Optional[float] = None  # within X% of 52W high
    above_ema_200: Optional[bool] = None

    # Sector
    sectors: Optional[list[str]] = None

    # Market cap
    market_cap_category: Optional[str] = None  # large / mid / small

    # Scoring weights
    sort_by: str = "composite_score"  # composite_score, value_score, quality_score, growth_score


@dataclass
class ScreenerResult:
    """Single stock screening result."""
    symbol: str
    name: str = ""
    sector: str = ""
    market_cap_category: str = ""
    price: float = 0
    pe_ratio: float = 0
    roe: float = 0
    net_margin: float = 0
    revenue_growth: float = 0
    dividend_yield: float = 0
    rsi: float = 50
    from_52w_high_pct: float = 0
    value_score: float = 0
    quality_score: float = 0
    growth_score: float = 0
    composite_score: float = 0
    passes_criteria: bool = True
    fail_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


async def run_screener(
    criteria: ScreenerCriteria,
    symbols: list[str] | None = None,
) -> list[ScreenerResult]:
    """
    Screen stocks against given criteria.

    Args:
        criteria: Filter and sort criteria
        symbols: Optional symbol list (defaults to Nifty 100)

    Returns:
        Filtered and sorted list of ScreenerResult
    """
    from backend.research.fundamentals import get_fundamentals_batch
    from backend.data.scanner import NIFTY_100

    target_symbols = symbols or NIFTY_100[:50]  # top 50 for speed

    # Fetch fundamentals
    fundamentals = await get_fundamentals_batch(target_symbols)

    # Fetch technicals (RSI, EMA alignment)
    technicals = await _fetch_technicals_batch(target_symbols)

    # Build results
    results: list[ScreenerResult] = []
    for f in fundamentals:
        tech = technicals.get(f.symbol, {})
        result = ScreenerResult(
            symbol=f.symbol,
            name=f.name,
            sector=f.sector,
            market_cap_category=f.market_cap_category,
            price=f.price,
            pe_ratio=f.pe_ratio,
            roe=f.roe,
            net_margin=f.net_margin,
            revenue_growth=f.revenue_growth_yoy,
            dividend_yield=f.dividend_yield,
            rsi=tech.get("rsi", 50),
            from_52w_high_pct=f.from_52w_high_pct,
            value_score=f.value_score,
            quality_score=f.quality_score,
            growth_score=f.growth_score,
            composite_score=f.composite_score,
        )

        # Apply filters
        fails = []
        if criteria.max_pe and f.pe_ratio > criteria.max_pe:
            fails.append(f"PE {f.pe_ratio:.1f} > {criteria.max_pe}")
        if criteria.max_pb and f.pb_ratio > criteria.max_pb:
            fails.append(f"PB {f.pb_ratio:.1f} > {criteria.max_pb}")
        if criteria.min_dividend_yield and f.dividend_yield < criteria.min_dividend_yield:
            fails.append(f"Div yield {f.dividend_yield:.1f}% < {criteria.min_dividend_yield}%")
        if criteria.min_roe and f.roe < criteria.min_roe:
            fails.append(f"ROE {f.roe:.1f}% < {criteria.min_roe}%")
        if criteria.min_net_margin and f.net_margin < criteria.min_net_margin:
            fails.append(f"Margin {f.net_margin:.1f}% < {criteria.min_net_margin}%")
        if criteria.max_debt_to_equity and f.debt_to_equity > criteria.max_debt_to_equity:
            fails.append(f"D/E {f.debt_to_equity:.1f} > {criteria.max_debt_to_equity}")
        if criteria.min_revenue_growth and f.revenue_growth_yoy < criteria.min_revenue_growth:
            fails.append(f"Rev growth {f.revenue_growth_yoy:.1f}% < {criteria.min_revenue_growth}%")
        if criteria.min_earnings_growth and f.earnings_growth_yoy < criteria.min_earnings_growth:
            fails.append(f"Earnings growth {f.earnings_growth_yoy:.1f}% < {criteria.min_earnings_growth}%")
        if criteria.rsi_min and result.rsi < criteria.rsi_min:
            fails.append(f"RSI {result.rsi:.0f} < {criteria.rsi_min}")
        if criteria.rsi_max and result.rsi > criteria.rsi_max:
            fails.append(f"RSI {result.rsi:.0f} > {criteria.rsi_max}")
        if criteria.near_52w_high_pct and f.from_52w_high_pct > criteria.near_52w_high_pct:
            fails.append(f"{f.from_52w_high_pct:.1f}% from 52W high > {criteria.near_52w_high_pct}%")
        if criteria.sectors and f.sector and f.sector not in criteria.sectors:
            fails.append(f"Sector {f.sector} not in {criteria.sectors}")
        if criteria.market_cap_category and f.market_cap_category != criteria.market_cap_category:
            fails.append(f"Cap {f.market_cap_category} != {criteria.market_cap_category}")
        if criteria.above_ema_200 and not tech.get("above_ema_200", True):
            fails.append("Below 200 EMA")

        result.passes_criteria = len(fails) == 0
        result.fail_reasons = fails
        results.append(result)

    # Filter to only passing stocks (unless no criteria applied)
    has_criteria = any([
        criteria.max_pe, criteria.max_pb, criteria.min_dividend_yield,
        criteria.min_roe, criteria.min_net_margin, criteria.max_debt_to_equity,
        criteria.min_revenue_growth, criteria.min_earnings_growth,
        criteria.rsi_min, criteria.rsi_max, criteria.near_52w_high_pct,
        criteria.sectors, criteria.market_cap_category, criteria.above_ema_200,
    ])

    if has_criteria:
        results = [r for r in results if r.passes_criteria]

    # Sort
    sort_key = criteria.sort_by or "composite_score"
    results.sort(key=lambda x: getattr(x, sort_key, 0), reverse=True)

    return results


async def _fetch_technicals_batch(symbols: list[str]) -> dict[str, dict]:
    """Fetch RSI and EMA alignment for multiple stocks."""
    from backend.data.fetcher import MarketDataFetcher

    fetcher = MarketDataFetcher()
    technicals: dict[str, dict] = {}
    sem = asyncio.Semaphore(10)

    async def _fetch(sym: str) -> None:
        async with sem:
            try:
                candles = await fetcher.get_ohlcv(sym, "1d", 30)
                if not candles or len(candles) < 15:
                    return

                import pandas as pd
                from backend.data.indicators import TechnicalIndicators

                df = pd.DataFrame(candles)
                df.columns = [c.lower() for c in df.columns]

                rsi = TechnicalIndicators.rsi(df["close"], period=14)
                rsi_val = float(rsi.iloc[-1]) if hasattr(rsi, 'iloc') and len(rsi) > 0 else 50

                ema_200 = TechnicalIndicators.ema(df["close"], period=200) if len(df) >= 200 else None
                above_200 = True
                if ema_200 is not None and hasattr(ema_200, 'iloc') and len(ema_200) > 0:
                    above_200 = float(df["close"].iloc[-1]) > float(ema_200.iloc[-1])

                technicals[sym.upper()] = {
                    "rsi": round(rsi_val, 1),
                    "above_ema_200": above_200,
                }
            except Exception:
                pass

    await asyncio.gather(*[_fetch(s) for s in symbols], return_exceptions=True)
    return technicals


# ---------------------------------------------------------------------------
# Preset screener profiles
# ---------------------------------------------------------------------------

SCREENER_PRESETS: dict[str, ScreenerCriteria] = {
    "value_picks": ScreenerCriteria(
        max_pe=20, max_pb=3, min_roe=12, min_dividend_yield=1.0,
        max_debt_to_equity=100, sort_by="value_score",
    ),
    "quality_growth": ScreenerCriteria(
        min_roe=15, min_net_margin=10, min_revenue_growth=10,
        max_debt_to_equity=80, sort_by="quality_score",
    ),
    "momentum_leaders": ScreenerCriteria(
        rsi_min=55, rsi_max=75, near_52w_high_pct=10,
        above_ema_200=True, sort_by="growth_score",
    ),
    "oversold_value": ScreenerCriteria(
        rsi_max=35, max_pe=25, min_roe=10,
        sort_by="value_score",
    ),
    "dividend_income": ScreenerCriteria(
        min_dividend_yield=2.0, max_debt_to_equity=80,
        min_net_margin=5, sort_by="value_score",
    ),
}
