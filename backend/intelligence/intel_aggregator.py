"""
Intelligence Aggregator — the brain of the pipeline.

Combines sub-scores from all fetchers with configurable weights,
produces IntelligenceScore objects, and exposes the public API
consumed by every downstream module.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.models import (
    IntelligenceScore,
    SCORE_WEIGHTS,
    THRESHOLDS,
)
from backend.intelligence.news_fetcher import NewsFetcher
from backend.intelligence.reddit_fetcher import RedditFetcher
from backend.intelligence.insider_fetcher import InsiderFetcher
from backend.intelligence.fii_fetcher import FIIFetcher
from backend.intelligence.global_markets import GlobalMarketsFetcher
from backend.intelligence.corp_announcements import CorpAnnouncementFetcher
from backend.intelligence.llm_analyst import LLMAnalyst

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
_SCORE_PREFIX = "intel:score:"
_SCORE_TTL = 3600              # 1 hour per symbol
_WATCHLIST_KEY = "intel:watchlist:today"
_WATCHLIST_TTL = 28800         # until market close (~8 hours)


class IntelAggregator:
    """
    Orchestrates all intelligence fetchers and produces weighted
    IntelligenceScore objects per symbol.

    Usage:
        agg = IntelAggregator()
        score = await agg.get_intel("RELIANCE")
        watchlist = await agg.get_watchlist_today()
        priority = await agg.get_priority_symbols()
    """

    def __init__(self) -> None:
        self._cache = get_cache()
        self.news = NewsFetcher()
        self.reddit = RedditFetcher()
        self.insider = InsiderFetcher()
        self.fii = FIIFetcher()
        self.global_markets = GlobalMarketsFetcher()
        self.corp = CorpAnnouncementFetcher()
        self.llm = LLMAnalyst()

    # ------------------------------------------------------------------
    # Public API (consumed by all downstream modules)
    # ------------------------------------------------------------------

    async def get_intel(self, symbol: str) -> IntelligenceScore:
        """
        Return cached IntelligenceScore for symbol.
        Falls back to neutral score if cache miss (never blocks on full pipeline).
        """
        cache_key = f"{_SCORE_PREFIX}{symbol}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return IntelligenceScore.from_dict(cached)

        # Compute on-demand (lightweight — reads from fetcher caches)
        score = await self._compute_score(symbol)
        await self._cache.set(cache_key, score.to_dict(), ttl=_SCORE_TTL)
        return score

    async def get_watchlist_today(self) -> list[IntelligenceScore]:
        """
        Return all symbols with score > THRESHOLDS["watchlist_entry"],
        sorted descending by score.
        """
        cached = await self._cache.get(_WATCHLIST_KEY)
        if cached is not None:
            return [IntelligenceScore.from_dict(d) for d in cached]

        # Build watchlist from pipeline results
        watchlist = await self._build_watchlist()
        await self._cache.set(
            _WATCHLIST_KEY,
            [s.to_dict() for s in watchlist],
            ttl=_WATCHLIST_TTL,
        )
        return watchlist

    async def get_priority_symbols(self) -> list[str]:
        """Return symbols with score > 75 — first capital allocation targets."""
        watchlist = await self.get_watchlist_today()
        return [s.symbol for s in watchlist if s.is_priority]

    # ------------------------------------------------------------------
    # Full pipeline run (called by scheduler)
    # ------------------------------------------------------------------

    async def full_run(self) -> list[IntelligenceScore]:
        """
        Execute the complete intelligence pipeline:
        1. Fetch all data sources concurrently
        2. Extract unique symbols across all sources
        3. Compute IntelligenceScore for each symbol
        4. Cache results
        5. Return sorted watchlist

        Called by scheduler at 06:00 (pre-market heavy pass).
        """
        logger.info("IntelAggregator: starting full pipeline run")

        # Phase 1: fetch all sources concurrently
        news_task = self.news.fetch_all()
        reddit_task = self.reddit.fetch_all()
        insider_task = self.insider.fetch_all()
        fii_task = self.fii.fetch()
        global_task = self.global_markets.fetch()
        corp_task = self.corp.fetch_all()

        results = await asyncio.gather(
            news_task, reddit_task, insider_task,
            fii_task, global_task, corp_task,
            return_exceptions=True,
        )

        # Unpack (handle failures gracefully)
        news_items = results[0] if not isinstance(results[0], Exception) else []
        reddit_mentions = results[1] if not isinstance(results[1], Exception) else []
        insider_deals = results[2] if not isinstance(results[2], Exception) else []
        # fii, global, corp → accessed via their cached fetch methods

        # Phase 2: collect unique symbols from all sources
        symbols: set[str] = set()
        for item in news_items:
            symbols.update(item.tickers)
        for mention in reddit_mentions:
            symbols.update(mention.tickers)
        for deal in insider_deals:
            symbols.add(deal.symbol)

        # Phase 3: LLM analysis for items that need it
        corp_items = results[5] if not isinstance(results[5], Exception) else []
        llm_required = [a for a in corp_items if a.requires_llm]
        if llm_required and await self.llm.can_call():
            llm_batch = [
                {"symbol": a.symbol, "headline": a.subject,
                 "snippet": a.description, "catalyst_type": a.announcement_type}
                for a in llm_required[:5]
            ]
            llm_results = await self.llm.analyze_batch(llm_batch)
            # LLM results cached internally by llm_analyst
            for r in llm_results:
                sym = r.get("symbol")
                if sym:
                    symbols.add(sym)

        # Phase 4: compute scores for all symbols
        scores: list[IntelligenceScore] = []
        for symbol in symbols:
            try:
                score = await self._compute_score(symbol)
                cache_key = f"{_SCORE_PREFIX}{symbol}"
                await self._cache.set(cache_key, score.to_dict(), ttl=_SCORE_TTL)
                scores.append(score)
            except Exception as e:
                logger.debug("Score computation failed for %s: %s", symbol, e)

        # Phase 5: sort and build watchlist
        scores.sort(key=lambda s: s.score, reverse=True)
        watchlist = [s for s in scores if s.is_watchlist]
        await self._cache.set(
            _WATCHLIST_KEY,
            [s.to_dict() for s in watchlist],
            ttl=_WATCHLIST_TTL,
        )

        logger.info(
            "IntelAggregator: pipeline complete — %d symbols scored, %d watchlist, %d priority",
            len(scores), len(watchlist), sum(1 for s in watchlist if s.is_priority),
        )
        return scores

    async def light_refresh(self) -> None:
        """
        Lightweight intraday refresh — news + insider only, no LLM.
        Called every 30 min during market hours.
        """
        logger.info("IntelAggregator: light refresh (news + insider)")
        await asyncio.gather(
            self.news.fetch_all(),
            self.insider.fetch_all(),
            return_exceptions=True,
        )

    async def eod_archive(self) -> dict:
        """
        End-of-day archive — snapshot today's intel for backtesting.
        Returns dict of all scores for persistence.
        """
        watchlist = await self.get_watchlist_today()
        return {
            "date": datetime.now(timezone.utc).date().isoformat(),
            "scores": [s.to_dict() for s in watchlist],
            "llm_budget": await self.llm.get_budget_status(),
        }

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _compute_score(self, symbol: str) -> IntelligenceScore:
        """Compute IntelligenceScore for a single symbol from all sub-scores."""
        # Fetch all sub-scores concurrently (reads from caches)
        news_task = self.news.get_news_score(symbol)
        reddit_task = self.reddit.get_reddit_score(symbol)
        insider_task = self.insider.get_insider_score(symbol)
        fii_task = self.fii.get_fii_score()
        global_task = self.global_markets.get_global_score()

        results = await asyncio.gather(
            news_task, reddit_task, insider_task,
            fii_task, global_task,
            return_exceptions=True,
        )

        news_score = results[0] if not isinstance(results[0], Exception) else 50.0
        reddit_score = results[1] if not isinstance(results[1], Exception) else 50.0
        insider_score = results[2] if not isinstance(results[2], Exception) else 50.0
        fii_score = results[3] if not isinstance(results[3], Exception) else 50.0
        global_score = results[4] if not isinstance(results[4], Exception) else 50.0

        # Count how many sources contributed data (not neutral 50)
        sources = sum(1 for s in [news_score, reddit_score, insider_score]
                      if abs(s - 50.0) > 1.0)

        # Build catalysts list
        catalysts: list[str] = []
        if news_score > 70:
            catalysts.append("positive_news")
        elif news_score < 30:
            catalysts.append("negative_news")
        if insider_score > 70:
            catalysts.append("insider_buying")
        elif insider_score < 30:
            catalysts.append("insider_selling")
        if reddit_score > 70:
            catalysts.append("reddit_bullish")
        if fii_score > 70:
            catalysts.append("fii_buying")
        elif fii_score < 30:
            catalysts.append("fii_selling")

        score = IntelligenceScore(
            symbol=symbol,
            news_score=news_score,
            reddit_score=reddit_score,
            insider_score=insider_score,
            fii_sector_score=fii_score,
            global_score=global_score,
            technical_score=50.0,  # placeholder — filled by strategy engine
            sources_hit=sources,
            catalysts=catalysts,
        )
        score.compute_composite()
        return score

    async def _build_watchlist(self) -> list[IntelligenceScore]:
        """Build watchlist by running the full pipeline if needed."""
        scores = await self.full_run()
        return [s for s in scores if s.is_watchlist]
