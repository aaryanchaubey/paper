"""
Insider / Block Deal fetcher — NSE bulk/block deal and PIT data.

Zero LLM tokens.  Uses NSE public APIs with proper headers to avoid
request blocking.  All HTTP calls are async via httpx.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx

from backend.cache.factory import get_cache
from backend.intelligence.models import InsiderDeal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# NSE API endpoints
# ---------------------------------------------------------------------------
_BLOCK_DEAL_URL = "https://www.nseindia.com/api/block-deal"
_BULK_DEAL_URL = "https://www.nseindia.com/api/corporates-pit"

_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

_CACHE_KEY = "intel:insider:today"
_CACHE_TTL = 1800  # 30 min


class InsiderFetcher:
    """
    Fetches block deals and insider trading (PIT) data from NSE.
    Scores each deal based on promoter status and value.
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def fetch_all(self) -> list[InsiderDeal]:
        """Fetch block and bulk deals from NSE. Returns scored InsiderDeal list."""
        cached = await self._cache.get(_CACHE_KEY)
        if cached is not None:
            return [InsiderDeal.from_dict(d) for d in cached]

        # Fetch both endpoints concurrently
        block_task = self._fetch_endpoint(_BLOCK_DEAL_URL, "block")
        bulk_task = self._fetch_endpoint(_BULK_DEAL_URL, "bulk")
        block_deals, bulk_deals = await asyncio.gather(
            block_task, bulk_task, return_exceptions=True
        )

        all_deals: list[InsiderDeal] = []
        for result in (block_deals, bulk_deals):
            if isinstance(result, Exception):
                logger.debug("NSE insider fetch error: %s", result)
                continue
            all_deals.extend(result)

        # Sort by absolute signal score (most significant first)
        all_deals.sort(key=lambda d: abs(d.signal_score), reverse=True)

        await self._cache.set(
            _CACHE_KEY,
            [d.to_dict() for d in all_deals],
            ttl=_CACHE_TTL,
        )
        logger.info("InsiderFetcher: %d deals fetched", len(all_deals))
        return all_deals

    async def _fetch_endpoint(self, url: str, deal_type: str) -> list[InsiderDeal]:
        """Fetch a single NSE endpoint with proper session handling."""
        try:
            async with httpx.AsyncClient(
                headers=_NSE_HEADERS,
                timeout=15.0,
                follow_redirects=True,
            ) as client:
                # NSE requires a cookie from the main page first
                await client.get("https://www.nseindia.com/", timeout=10.0)
                resp = await client.get(url, timeout=10.0)

                if resp.status_code != 200:
                    logger.warning("NSE %s returned %d", deal_type, resp.status_code)
                    return []

                data = resp.json()
                return self._parse_deals(data, deal_type)

        except Exception as e:
            logger.debug("NSE %s fetch failed: %s", deal_type, e)
            return []

    def _parse_deals(self, data: dict | list, deal_type: str) -> list[InsiderDeal]:
        """Parse NSE API response into InsiderDeal objects."""
        deals: list[InsiderDeal] = []

        # NSE returns different structures for block vs bulk
        entries = data if isinstance(data, list) else data.get("data", [])

        for entry in entries:
            try:
                symbol = entry.get("symbol", entry.get("SYMBOL", "")).strip()
                if not symbol:
                    continue

                client = entry.get("clientName", entry.get("CLIENT_NAME", "Unknown"))
                qty = int(entry.get("quantity", entry.get("QTY", 0)))
                price = float(entry.get("tradePrice", entry.get("TRADE_PRICE", 0)))
                buy_sell = entry.get("buySell", entry.get("BUY_SELL", "B")).strip()
                trade_date = entry.get("dealDate", entry.get("DEAL_DATE", ""))

                value_cr = (qty * price) / 1e7  # convert to crores

                # Heuristic: promoter if client name contains common promoter keywords
                is_promoter = any(kw in client.lower() for kw in
                                  ("promoter", "founder", "family", "trust"))

                deals.append(InsiderDeal(
                    symbol=symbol,
                    client_name=client,
                    quantity=qty,
                    trade_price=price,
                    deal_type=buy_sell[0].upper() if buy_sell else "B",
                    value_cr=round(value_cr, 2),
                    is_promoter=is_promoter,
                    trade_date=trade_date,
                ))
            except (ValueError, KeyError, TypeError) as e:
                logger.debug("Parse error in %s deal: %s", deal_type, e)
                continue

        return deals

    async def get_deals_for_symbol(self, symbol: str) -> list[InsiderDeal]:
        """Return insider deals for a specific symbol."""
        all_deals = await self.fetch_all()
        return [d for d in all_deals if d.symbol == symbol]

    async def get_insider_score(self, symbol: str) -> float:
        """
        Compute 0-100 insider sub-score for a symbol.

        High promoter buying → score > 70
        High promoter selling → score < 30
        No insider activity → 50 (neutral)
        """
        deals = await self.get_deals_for_symbol(symbol)
        if not deals:
            return 50.0

        # Weighted average of signal scores
        total_weight = 0.0
        weighted_score = 0.0
        for deal in deals:
            weight = deal.value_cr  # larger deals matter more
            total_weight += weight
            weighted_score += deal.signal_score * weight

        if total_weight == 0:
            return 50.0

        avg_signal = weighted_score / total_weight  # -100 to +100
        # Map [-100, +100] → [0, 100]
        return round(max(0.0, min(100.0, (avg_signal + 100) / 2)), 2)
