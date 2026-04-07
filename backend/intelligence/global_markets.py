"""
Global market snapshot — pre-market and intraday macro indicators.

Uses yfinance to fetch SGX Nifty, US futures, crude, gold, VIX.
Zero LLM tokens — pure numerical.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.models import GlobalSnapshot

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tickers
# ---------------------------------------------------------------------------
_GLOBAL_TICKERS = {
    "sgx_nifty":       "^NSEI",       # Nifty 50 (proxy; real SGX requires paid feed)
    "dow_futures":     "YM=F",
    "nasdaq_futures":  "NQ=F",
    "crude_oil":       "CL=F",
    "gold":            "GC=F",
    "usd_inr":         "USDINR=X",
    "vix_india":       "^INDIAVIX",
    "vix_us":          "^VIX",
}

_CACHE_KEY = "intel:global:snapshot"
_CACHE_TTL_PREMARKET = 300   # 5 min during pre-market
_CACHE_TTL_MARKET = 900      # 15 min during market hours


def _is_premarket() -> bool:
    """Check if current IST time is in pre-market window (06:00 - 09:15)."""
    from datetime import timezone, timedelta
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    return 6 <= now.hour < 9 or (now.hour == 9 and now.minute < 15)


class GlobalMarketsFetcher:
    """
    Fetches global macro indicators (futures, commodities, VIX) via yfinance.
    Derives risk-on/risk-off signal from the data.
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def fetch(self) -> GlobalSnapshot:
        """Fetch global snapshot. Returns cached if fresh enough."""
        cached = await self._cache.get(_CACHE_KEY)
        if cached is not None:
            return GlobalSnapshot.from_dict(cached)

        snapshot = await self._fetch_all_tickers()

        ttl = _CACHE_TTL_PREMARKET if _is_premarket() else _CACHE_TTL_MARKET
        await self._cache.set(_CACHE_KEY, snapshot.to_dict(), ttl=ttl)
        return snapshot

    async def _fetch_all_tickers(self) -> GlobalSnapshot:
        """Fetch all global tickers concurrently via yfinance."""
        results: dict[str, float] = {}

        async def _fetch_one(key: str, ticker: str) -> None:
            try:
                price = await asyncio.to_thread(self._get_price, ticker)
                results[key] = price
            except Exception as e:
                logger.debug("Global fetch %s (%s): %s", key, ticker, e)
                results[key] = 0.0

        tasks = [_fetch_one(k, t) for k, t in _GLOBAL_TICKERS.items()]
        await asyncio.gather(*tasks)

        # Derive risk signal
        risk_signal = self._compute_risk_signal(results)

        return GlobalSnapshot(
            timestamp=datetime.now(timezone.utc).isoformat(),
            sgx_nifty=results.get("sgx_nifty", 0),
            dow_futures=results.get("dow_futures", 0),
            nasdaq_futures=results.get("nasdaq_futures", 0),
            crude_oil=results.get("crude_oil", 0),
            gold=results.get("gold", 0),
            usd_inr=results.get("usd_inr", 0),
            vix_india=results.get("vix_india", 0),
            vix_us=results.get("vix_us", 0),
            global_risk_signal=risk_signal,
        )

    @staticmethod
    def _get_price(ticker: str) -> float:
        """Blocking yfinance call to get last price."""
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.fast_info
        return float(getattr(info, "last_price", 0) or 0)

    @staticmethod
    def _compute_risk_signal(data: dict[str, float]) -> str:
        """
        Derive risk-on/risk-off from global indicators.

        Risk-off signals: VIX > 20, gold rising, USD strengthening
        Risk-on signals:  US futures positive, VIX < 15, crude stable
        """
        vix_us = data.get("vix_us", 15)
        vix_india = data.get("vix_india", 15)

        # Simple VIX-based assessment
        if vix_us > 25 or vix_india > 22:
            return "risk_off"
        if vix_us < 15 and vix_india < 14:
            return "risk_on"
        return "neutral"

    async def get_global_score(self) -> float:
        """
        Compute 0-100 global sub-score.

        risk_on  → 70-85
        neutral  → 40-60
        risk_off → 15-30
        """
        snapshot = await self.fetch()

        if snapshot.global_risk_signal == "risk_on":
            return 78.0
        if snapshot.global_risk_signal == "risk_off":
            return 22.0
        return 50.0

    async def get_vix(self) -> float:
        """Return India VIX value (for use by other modules)."""
        snapshot = await self.fetch()
        return snapshot.vix_india
