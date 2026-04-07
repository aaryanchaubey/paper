"""
FII / DII provisional data fetcher.

Published around 07:00 IST daily.  Fetched once, cached for 24 hours.
Zero LLM tokens — pure numerical comparison.
"""
from __future__ import annotations

import logging
from typing import Optional

import httpx

from backend.cache.factory import get_cache
from backend.intelligence.models import FIIDIISnapshot

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# NSE API
# ---------------------------------------------------------------------------
_FII_DII_URL = "https://www.nseindia.com/api/fiidiiTradeReact"

_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

_CACHE_KEY = "intel:fii:today"
_CACHE_TTL = 86400  # 24 hours (published once daily)


class FIIFetcher:
    """
    Fetches FII/DII provisional trading data from NSE.
    Computes regime signal: institutional_buying / institutional_selling / neutral.
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def fetch(self) -> FIIDIISnapshot:
        """
        Fetch today's FII/DII data.  Returns cached if available.
        Falls back to a neutral snapshot on any error.
        """
        cached = await self._cache.get(_CACHE_KEY)
        if cached is not None:
            return FIIDIISnapshot.from_dict(cached)

        snapshot = await self._fetch_from_nse()

        await self._cache.set(_CACHE_KEY, snapshot.to_dict(), ttl=_CACHE_TTL)
        return snapshot

    async def _fetch_from_nse(self) -> FIIDIISnapshot:
        """Hit NSE API and parse the FII/DII response."""
        try:
            async with httpx.AsyncClient(
                headers=_NSE_HEADERS,
                timeout=15.0,
                follow_redirects=True,
            ) as client:
                # Cookie dance — NSE requires a main-page hit first
                await client.get("https://www.nseindia.com/", timeout=10.0)
                resp = await client.get(_FII_DII_URL, timeout=10.0)

                if resp.status_code != 200:
                    logger.warning("FII/DII API returned %d", resp.status_code)
                    return FIIDIISnapshot(date="unknown")

                data = resp.json()
                return self._parse(data)

        except Exception as e:
            logger.debug("FII/DII fetch failed: %s", e)
            return FIIDIISnapshot(date="unknown")

    def _parse(self, data: dict | list) -> FIIDIISnapshot:
        """
        Parse NSE FII/DII response.

        NSE returns a list of objects with category, buyValue, sellValue
        for FII/FPI and DII.
        """
        fii_buy = 0.0
        fii_sell = 0.0
        dii_buy = 0.0
        dii_sell = 0.0
        trade_date = "unknown"

        entries = data if isinstance(data, list) else data.get("data", [])

        for entry in entries:
            category = entry.get("category", "").upper()
            buy_val = float(entry.get("buyValue", entry.get("BUY_VALUE", 0)))
            sell_val = float(entry.get("sellValue", entry.get("SELL_VALUE", 0)))
            trade_date = entry.get("date", entry.get("DATE", trade_date))

            if "FII" in category or "FPI" in category:
                fii_buy += buy_val
                fii_sell += sell_val
            elif "DII" in category:
                dii_buy += buy_val
                dii_sell += sell_val

        return FIIDIISnapshot(
            date=trade_date,
            fii_net_cash=round(fii_buy - fii_sell, 2),
            dii_net_cash=round(dii_buy - dii_sell, 2),
        )

    async def get_fii_score(self) -> float:
        """
        Compute 0-100 FII sub-score.

        FII net buy > ₹2000Cr → 80-100 (bullish)
        FII net buy > ₹500Cr  → 60-80
        FII neutral (±500Cr)  → 40-60
        FII net sell > ₹500Cr → 20-40
        FII net sell > ₹2000Cr → 0-20 (bearish)
        """
        snapshot = await self.fetch()
        net = snapshot.fii_net_cash

        if net > 2000:
            return min(80 + (net - 2000) / 200, 100.0)
        if net > 500:
            return 60 + (net - 500) / 75
        if net > -500:
            return 40 + (net + 500) / 50
        if net > -2000:
            return 20 + (net + 2000) / 75
        return max(0.0, 20 + (net + 2000) / 200)
