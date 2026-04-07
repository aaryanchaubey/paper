"""
Fundamentals Fetcher — company financial data via yfinance.

Provides key ratios, earnings data, and financial health scores
for stock research and screening.

All yfinance calls are offloaded to threads to avoid blocking the event loop.
Results are cached for 24 hours (fundamentals don't change intraday).
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

FUNDAMENTALS_CACHE_TTL = 86400  # 24 hours


@dataclass
class StockFundamentals:
    """Key fundamental metrics for a stock."""
    symbol: str
    name: str = ""
    sector: str = ""
    industry: str = ""
    market_cap: float = 0  # in crores
    market_cap_category: str = ""  # large / mid / small

    # Valuation
    pe_ratio: float = 0
    pb_ratio: float = 0
    ps_ratio: float = 0
    ev_ebitda: float = 0
    peg_ratio: float = 0

    # Profitability
    roe: float = 0  # %
    roce: float = 0  # %
    net_margin: float = 0  # %
    operating_margin: float = 0  # %

    # Growth
    revenue_growth_yoy: float = 0  # %
    earnings_growth_yoy: float = 0  # %

    # Financial health
    debt_to_equity: float = 0
    current_ratio: float = 0
    interest_coverage: float = 0

    # Dividends
    dividend_yield: float = 0  # %
    payout_ratio: float = 0  # %

    # Price
    price: float = 0
    high_52w: float = 0
    low_52w: float = 0
    from_52w_high_pct: float = 0
    from_52w_low_pct: float = 0
    beta: float = 0

    # Scores (computed)
    value_score: float = 0  # 0-100
    quality_score: float = 0  # 0-100
    growth_score: float = 0  # 0-100
    composite_score: float = 0  # 0-100

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def _classify_market_cap(mcap_crore: float) -> str:
    if mcap_crore >= 20000:
        return "large"
    elif mcap_crore >= 5000:
        return "mid"
    return "small"


async def get_fundamentals(symbol: str) -> StockFundamentals:
    """Fetch and compute fundamental metrics for a stock."""
    cache = get_cache()
    cache_key = f"research:fundamentals:{symbol.upper()}"
    cached = await cache.get(cache_key)
    if cached:
        return StockFundamentals(**cached)

    data = await asyncio.to_thread(_fetch_fundamentals_sync, symbol)
    await cache.set(cache_key, data.to_dict(), ttl=FUNDAMENTALS_CACHE_TTL)
    return data


async def get_fundamentals_batch(symbols: list[str]) -> list[StockFundamentals]:
    """Fetch fundamentals for multiple stocks concurrently."""
    sem = asyncio.Semaphore(5)

    async def _fetch(sym: str) -> Optional[StockFundamentals]:
        async with sem:
            try:
                return await get_fundamentals(sym)
            except Exception:
                return None

    results = await asyncio.gather(*[_fetch(s) for s in symbols], return_exceptions=True)
    return [r for r in results if isinstance(r, StockFundamentals)]


def _fetch_fundamentals_sync(symbol: str) -> StockFundamentals:
    """Synchronous yfinance call — runs in thread."""
    import yfinance as yf

    ticker = f"{symbol}.NS" if "." not in symbol else symbol
    t = yf.Ticker(ticker)
    info = t.info or {}

    mcap = info.get("marketCap", 0) / 10_000_000  # to crores
    price = info.get("currentPrice", info.get("regularMarketPrice", 0)) or 0
    high_52w = info.get("fiftyTwoWeekHigh", 0) or 0
    low_52w = info.get("fiftyTwoWeekLow", 0) or 0

    from_high = ((high_52w - price) / high_52w * 100) if high_52w > 0 else 0
    from_low = ((price - low_52w) / low_52w * 100) if low_52w > 0 else 0

    f = StockFundamentals(
        symbol=symbol.upper(),
        name=info.get("longName", info.get("shortName", symbol)),
        sector=info.get("sector", ""),
        industry=info.get("industry", ""),
        market_cap=round(mcap, 2),
        market_cap_category=_classify_market_cap(mcap),
        pe_ratio=info.get("trailingPE", 0) or 0,
        pb_ratio=info.get("priceToBook", 0) or 0,
        ps_ratio=info.get("priceToSalesTrailing12Months", 0) or 0,
        ev_ebitda=info.get("enterpriseToEbitda", 0) or 0,
        peg_ratio=info.get("pegRatio", 0) or 0,
        roe=info.get("returnOnEquity", 0) * 100 if info.get("returnOnEquity") else 0,
        roce=(info.get("returnOnAssets", 0) or 0) * 100,  # proxy
        net_margin=(info.get("profitMargins", 0) or 0) * 100,
        operating_margin=(info.get("operatingMargins", 0) or 0) * 100,
        revenue_growth_yoy=(info.get("revenueGrowth", 0) or 0) * 100,
        earnings_growth_yoy=(info.get("earningsGrowth", 0) or 0) * 100,
        debt_to_equity=info.get("debtToEquity", 0) or 0,
        current_ratio=info.get("currentRatio", 0) or 0,
        interest_coverage=0,  # not directly available
        dividend_yield=(info.get("dividendYield", 0) or 0) * 100,
        payout_ratio=(info.get("payoutRatio", 0) or 0) * 100,
        price=round(price, 2),
        high_52w=round(high_52w, 2),
        low_52w=round(low_52w, 2),
        from_52w_high_pct=round(from_high, 2),
        from_52w_low_pct=round(from_low, 2),
        beta=info.get("beta", 0) or 0,
    )

    # Compute scores
    f.value_score = _compute_value_score(f)
    f.quality_score = _compute_quality_score(f)
    f.growth_score = _compute_growth_score(f)
    f.composite_score = round(
        f.value_score * 0.3 + f.quality_score * 0.4 + f.growth_score * 0.3, 1
    )

    return f


def _compute_value_score(f: StockFundamentals) -> float:
    """Score 0-100 based on valuation metrics. Lower PE/PB = higher score."""
    score = 50.0
    if 0 < f.pe_ratio < 15:
        score += 20
    elif 15 <= f.pe_ratio < 25:
        score += 10
    elif f.pe_ratio > 40:
        score -= 15

    if 0 < f.pb_ratio < 2:
        score += 15
    elif f.pb_ratio > 5:
        score -= 10

    if f.dividend_yield > 2:
        score += 10
    if f.ev_ebitda > 0 and f.ev_ebitda < 12:
        score += 5

    return max(0, min(100, round(score, 1)))


def _compute_quality_score(f: StockFundamentals) -> float:
    """Score 0-100 based on profitability and financial health."""
    score = 50.0
    if f.roe > 20:
        score += 20
    elif f.roe > 15:
        score += 10
    elif f.roe < 5:
        score -= 15

    if f.net_margin > 15:
        score += 10
    elif f.net_margin < 0:
        score -= 20

    if f.debt_to_equity < 50:
        score += 10
    elif f.debt_to_equity > 150:
        score -= 15

    if f.current_ratio > 1.5:
        score += 5
    elif f.current_ratio < 1:
        score -= 10

    return max(0, min(100, round(score, 1)))


def _compute_growth_score(f: StockFundamentals) -> float:
    """Score 0-100 based on revenue and earnings growth."""
    score = 50.0
    if f.revenue_growth_yoy > 20:
        score += 20
    elif f.revenue_growth_yoy > 10:
        score += 10
    elif f.revenue_growth_yoy < 0:
        score -= 15

    if f.earnings_growth_yoy > 25:
        score += 20
    elif f.earnings_growth_yoy > 10:
        score += 10
    elif f.earnings_growth_yoy < 0:
        score -= 15

    if 0 < f.peg_ratio < 1:
        score += 10  # undervalued growth

    return max(0, min(100, round(score, 1)))
