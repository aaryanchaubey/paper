"""
Corporate announcements fetcher — NSE corporate actions API.

Extracts earnings results, board meetings, dividends, bonuses, mergers.
Flags items that require LLM interpretation (earnings, ambiguous mergers).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx

from backend.cache.factory import get_cache
from backend.intelligence.models import CorpAnnouncement

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# NSE API
# ---------------------------------------------------------------------------
_CORP_URL = "https://www.nseindia.com/api/corporate-announcements?index=equities"

_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

_CACHE_KEY = "intel:announcements:today"
_CACHE_TTL = 7200  # 2 hours

# ---------------------------------------------------------------------------
# Announcement type mapping (NSE subject → our category)
# ---------------------------------------------------------------------------
_TYPE_MAP = {
    "financial results":    "earnings",
    "board meeting":        "board_meeting",
    "dividend":             "dividend",
    "bonus":                "bonus_split",
    "stock split":          "bonus_split",
    "scheme of arrangement":"merger",
    "merger":               "merger",
    "acquisition":          "merger",
    "amalgamation":         "merger",
    "agm":                  "agm",
    "annual general":       "agm",
    "drhp":                 "drhp",
    "ipo":                  "drhp",
}


def _classify_announcement(subject: str) -> tuple[str, bool]:
    """
    Classify NSE announcement subject into a category.
    Returns (announcement_type, requires_llm).
    """
    lower = subject.lower()
    for keyword, ann_type in _TYPE_MAP.items():
        if keyword in lower:
            requires_llm = ann_type in ("earnings", "merger")
            return ann_type, requires_llm
    return "other", False


class CorpAnnouncementFetcher:
    """
    Fetches corporate announcements from NSE.
    Filters to actionable types and flags those needing LLM interpretation.
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def fetch_all(self) -> list[CorpAnnouncement]:
        """Fetch today's corporate announcements from NSE."""
        cached = await self._cache.get(_CACHE_KEY)
        if cached is not None:
            return [CorpAnnouncement.from_dict(d) for d in cached]

        announcements = await self._fetch_from_nse()

        await self._cache.set(
            _CACHE_KEY,
            [a.to_dict() for a in announcements],
            ttl=_CACHE_TTL,
        )
        logger.info("CorpAnnouncements: %d items fetched", len(announcements))
        return announcements

    async def _fetch_from_nse(self) -> list[CorpAnnouncement]:
        """Hit NSE corporate announcements API."""
        try:
            async with httpx.AsyncClient(
                headers=_NSE_HEADERS,
                timeout=15.0,
                follow_redirects=True,
            ) as client:
                await client.get("https://www.nseindia.com/", timeout=10.0)
                resp = await client.get(_CORP_URL, timeout=10.0)

                if resp.status_code != 200:
                    logger.warning("Corp announcements API returned %d", resp.status_code)
                    return []

                data = resp.json()
                return self._parse(data)

        except Exception as e:
            logger.debug("Corp announcements fetch failed: %s", e)
            return []

    def _parse(self, data: dict | list) -> list[CorpAnnouncement]:
        """Parse NSE corporate announcements response."""
        entries = data if isinstance(data, list) else data.get("data", [])
        results: list[CorpAnnouncement] = []

        for entry in entries:
            try:
                symbol = entry.get("symbol", entry.get("SYMBOL", "")).strip()
                subject = entry.get("subject", entry.get("SUBJECT", "")).strip()
                if not symbol or not subject:
                    continue

                ann_type, requires_llm = _classify_announcement(subject)

                # Skip "other" — not actionable
                if ann_type == "other":
                    continue

                results.append(CorpAnnouncement(
                    symbol=symbol,
                    subject=subject,
                    announcement_type=ann_type,
                    exchange_date=entry.get("an_dt", entry.get("DATE", "")),
                    description=entry.get("desc", "")[:300],
                    requires_llm=requires_llm,
                ))
            except (ValueError, KeyError) as e:
                logger.debug("Parse error in corp announcement: %s", e)
                continue

        return results

    async def get_announcements_for_symbol(self, symbol: str) -> list[CorpAnnouncement]:
        """Return announcements for a specific symbol."""
        all_ann = await self.fetch_all()
        return [a for a in all_ann if a.symbol == symbol]

    async def get_llm_required(self) -> list[CorpAnnouncement]:
        """Return announcements that need LLM interpretation."""
        all_ann = await self.fetch_all()
        return [a for a in all_ann if a.requires_llm]
