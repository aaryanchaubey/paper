"""
Sector Rotation Tracker — relative strength analysis of NSE sectors.

Computes which sectors are leading/lagging vs Nifty 50 and classifies
each sector into the JdK RS-Momentum quadrant:
- Leading: strong and getting stronger
- Weakening: strong but momentum fading
- Lagging: weak and getting weaker
- Improving: weak but momentum turning up

Uses sector index ETFs/indices for price data via yfinance.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

# NSE sector indices (yfinance tickers)
SECTOR_INDICES: dict[str, str] = {
    "Bank": "^NSEBANK",
    "IT": "^CNXIT",
    "Pharma": "^CNXPHARMA",
    "Auto": "^CNXAUTO",
    "Metal": "^CNXMETAL",
    "FMCG": "^CNXFMCG",
    "Energy": "^CNXENERGY",
    "Realty": "^CNXREALTY",
    "Media": "^CNXMEDIA",
    "Infra": "^CNXINFRA",
    "PSU Bank": "^CNXPSUBANK",
    "Fin Service": "^CNXFIN",
}

NIFTY_50_TICKER = "^NSEI"
SECTOR_CACHE_TTL = 3600  # 1 hour


@dataclass
class SectorData:
    """Sector analysis snapshot."""
    name: str
    ticker: str
    price: float = 0
    change_1d_pct: float = 0
    change_1w_pct: float = 0
    change_1m_pct: float = 0
    change_3m_pct: float = 0
    relative_strength: float = 0  # vs Nifty 50 (>1 = outperforming)
    rs_momentum: float = 0  # rate of change of RS
    quadrant: str = ""  # Leading / Weakening / Lagging / Improving
    score: float = 0  # composite ranking score (0-100)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


async def get_sector_rotation() -> list[SectorData]:
    """
    Compute sector rotation analysis for all NSE sectors.

    Returns sectors sorted by composite score (strongest first).
    """
    cache = get_cache()
    cache_key = "research:sector_rotation"
    cached = await cache.get(cache_key)
    if cached:
        return [SectorData(**s) for s in cached]

    # Fetch Nifty 50 data first
    nifty_data = await asyncio.to_thread(_fetch_sector_data_sync, "Nifty50", NIFTY_50_TICKER)

    # Fetch all sector data concurrently
    sem = asyncio.Semaphore(5)
    results: list[SectorData] = []

    async def _fetch(name: str, ticker: str) -> None:
        async with sem:
            try:
                data = await asyncio.to_thread(_fetch_sector_data_sync, name, ticker)
                if data and nifty_data:
                    # Compute relative strength vs Nifty
                    if nifty_data.change_3m_pct != 0:
                        data.relative_strength = round(
                            (1 + data.change_3m_pct / 100) / (1 + nifty_data.change_3m_pct / 100), 3
                        )
                    # RS momentum = difference between 1m RS and 3m RS
                    rs_1m = (1 + data.change_1m_pct / 100) / (1 + nifty_data.change_1m_pct / 100) if nifty_data.change_1m_pct != 0 else 1
                    data.rs_momentum = round(rs_1m - data.relative_strength, 3)

                    # Classify quadrant
                    data.quadrant = _classify_quadrant(data.relative_strength, data.rs_momentum)

                    # Composite score
                    data.score = _compute_sector_score(data)

                    results.append(data)
            except Exception as exc:
                logger.debug("Sector fetch failed for %s: %s", name, exc)

    await asyncio.gather(*[_fetch(n, t) for n, t in SECTOR_INDICES.items()])

    # Sort by score (strongest first)
    results.sort(key=lambda x: x.score, reverse=True)

    await cache.set(cache_key, [s.to_dict() for s in results], ttl=SECTOR_CACHE_TTL)
    return results


def _fetch_sector_data_sync(name: str, ticker: str) -> Optional[SectorData]:
    """Fetch sector price data from yfinance."""
    import yfinance as yf

    t = yf.Ticker(ticker)
    try:
        hist = t.history(period="6mo", interval="1d", auto_adjust=True)
        if hist is None or hist.empty or len(hist) < 5:
            return None

        price = float(hist["Close"].iloc[-1])
        close_1d = float(hist["Close"].iloc[-2]) if len(hist) >= 2 else price
        close_1w = float(hist["Close"].iloc[-5]) if len(hist) >= 5 else price
        close_1m = float(hist["Close"].iloc[-22]) if len(hist) >= 22 else price
        close_3m = float(hist["Close"].iloc[-66]) if len(hist) >= 66 else price

        return SectorData(
            name=name,
            ticker=ticker,
            price=round(price, 2),
            change_1d_pct=round((price - close_1d) / close_1d * 100, 2) if close_1d > 0 else 0,
            change_1w_pct=round((price - close_1w) / close_1w * 100, 2) if close_1w > 0 else 0,
            change_1m_pct=round((price - close_1m) / close_1m * 100, 2) if close_1m > 0 else 0,
            change_3m_pct=round((price - close_3m) / close_3m * 100, 2) if close_3m > 0 else 0,
        )
    except Exception as exc:
        logger.debug("yfinance sector error [%s]: %s", ticker, exc)
        return None


def _classify_quadrant(rs: float, rs_momentum: float) -> str:
    """Classify sector into JdK RS-Momentum quadrant."""
    if rs >= 1.0 and rs_momentum >= 0:
        return "Leading"
    elif rs >= 1.0 and rs_momentum < 0:
        return "Weakening"
    elif rs < 1.0 and rs_momentum < 0:
        return "Lagging"
    else:
        return "Improving"


def _compute_sector_score(data: SectorData) -> float:
    """Composite score 0-100 for sector ranking."""
    score = 50.0
    # Relative strength contribution (30 pts)
    score += min((data.relative_strength - 1.0) * 30, 15)
    score += max((data.relative_strength - 1.0) * 30, -15)
    # Momentum contribution (20 pts)
    score += min(data.rs_momentum * 100, 10)
    score += max(data.rs_momentum * 100, -10)
    # Short-term performance (20 pts)
    score += min(data.change_1w_pct * 2, 10)
    score += min(data.change_1m_pct, 10)
    return max(0, min(100, round(score, 1)))
