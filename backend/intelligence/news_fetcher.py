"""
News fetcher — RSS feeds with VADER sentiment, ticker extraction, and dedup.

Zero LLM tokens.  Uses feedparser for RSS and vaderSentiment for scoring.
Deduplication via SHA-256 hash of headline stored in cache.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.models import NewsItem

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# RSS Sources (priority 1 = highest)
# ---------------------------------------------------------------------------
RSS_FEEDS: list[dict] = [
    {"url": "https://economictimes.indiatimes.com/markets/rss.cms", "source": "ET Markets", "priority": 1},
    {"url": "https://www.moneycontrol.com/rss/business.xml", "source": "MoneyControl", "priority": 1},
    {"url": "https://feeds.feedburner.com/ndtvprofit-latest", "source": "NDTV Profit", "priority": 2},
    {"url": "https://www.businessstandard.com/rss/markets-106.rss", "source": "Business Standard", "priority": 2},
    {"url": "https://www.livemint.com/rss/markets", "source": "LiveMint", "priority": 2},
]

# ---------------------------------------------------------------------------
# Catalyst keywords for rule-based classification
# ---------------------------------------------------------------------------
_CATALYST_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("earnings",    re.compile(r"\b(Q[1-4]\s*results?|earnings|profit|revenue|PAT|EBITDA|net\s*income)\b", re.IGNORECASE)),
    ("merger",      re.compile(r"\b(merger|acquisition|acquir|takeover|buyout|demerger)\b", re.IGNORECASE)),
    ("regulatory",  re.compile(r"\b(RBI|SEBI|regulation|policy|ban|tax|GST|compliance|penalty)\b", re.IGNORECASE)),
    ("macro",       re.compile(r"\b(GDP|inflation|CPI|IIP|fiscal|monetary|repo\s*rate|interest\s*rate|crude|oil\s*price)\b", re.IGNORECASE)),
    ("dividend",    re.compile(r"\b(dividend|bonus|split|buyback)\b", re.IGNORECASE)),
]

# ---------------------------------------------------------------------------
# Cache keys
# ---------------------------------------------------------------------------
_NEWS_CACHE_KEY = "intel:news:all"
_NEWS_CACHE_TTL = 1800          # 30 min
_DEDUP_PREFIX = "intel:news:hash:"
_DEDUP_TTL = 14400              # 4 hours

# ---------------------------------------------------------------------------
# NSE symbol set (lazy-loaded)
# ---------------------------------------------------------------------------
_nse_symbols: Optional[set[str]] = None


def _get_nse_symbols() -> set[str]:
    """
    Return the set of valid NSE trading symbols.

    Loads once from a bundled list or yfinance fallback.  For now, uses a
    heuristic regex filter — any 2-10 uppercase ASCII word that isn't a
    common English word is treated as a potential ticker.  A curated list
    should replace this in production.
    """
    global _nse_symbols
    if _nse_symbols is not None:
        return _nse_symbols

    # Common words that look like tickers but aren't
    _false_positives = {
        "THE", "AND", "FOR", "ARE", "BUT", "NOT", "YOU", "ALL",
        "HER", "WAS", "ONE", "OUR", "OUT", "HAS", "HIS", "HOW",
        "ITS", "MAY", "NEW", "NOW", "OLD", "SEE", "WAY", "WHO",
        "DID", "GET", "HAS", "HIM", "LET", "SAY", "SHE", "TOO",
        "USE", "CEO", "CFO", "IPO", "AGM", "GDP", "CPI", "RBI",
        "SEBI", "NSE", "BSE", "FII", "DII", "ETF", "SIP", "NAV",
        "IMF", "USA", "USD", "INR", "EMI", "GST", "PAT", "EPS",
        "WITH", "THAT", "THIS", "FROM", "HAVE", "BEEN", "WILL",
        "WERE", "THEY", "BEEN", "CALL", "COME", "EACH", "MAKE",
        "LIKE", "LONG", "LOOK", "MANY", "OVER", "SUCH", "TAKE",
        "THAN", "THEM", "THEN", "WHAT", "WHEN", "YEAR",
        "AFTER", "ABOUT", "COULD", "FIRST", "THEIR", "WHICH",
        "WOULD", "THESE", "OTHER", "THERE", "SHARE", "STOCK",
        "PRICE", "TRADE", "MONEY", "INDIA", "NIFTY", "RUPEE",
        "TODAY", "DAILY", "RATES", "CRORE", "LAKH",
    }
    _nse_symbols = _false_positives  # we'll match anything NOT in this set
    return _nse_symbols


_TICKER_RE = re.compile(r"\b([A-Z]{2,15})\b")


def extract_tickers(text: str) -> list[str]:
    """Extract potential NSE tickers from text via regex, filtering false positives."""
    false_positives = _get_nse_symbols()
    matches = _TICKER_RE.findall(text)
    return list(dict.fromkeys(
        m for m in matches if m not in false_positives and len(m) >= 3
    ))


def _classify_catalyst(text: str) -> str:
    """Classify headline into catalyst type via keyword matching."""
    for catalyst_type, pattern in _CATALYST_PATTERNS:
        if pattern.search(text):
            return catalyst_type
    return "generic"


def _headline_hash(headline: str) -> str:
    """SHA-256 hash of normalised headline for dedup."""
    normalised = re.sub(r"\s+", " ", headline.strip().lower())
    return hashlib.sha256(normalised.encode()).hexdigest()[:16]


def _compute_sentiment(text: str) -> float:
    """VADER compound sentiment score (-1.0 to +1.0). Zero LLM tokens."""
    try:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
        analyzer = SentimentIntensityAnalyzer()
        return analyzer.polarity_scores(text)["compound"]
    except ImportError:
        logger.warning("vaderSentiment not installed; sentiment defaults to 0.0")
        return 0.0


class NewsFetcher:
    """
    Fetches RSS feeds, extracts tickers, scores sentiment, classifies
    catalysts, and deduplicates.  All processing is Tier 1/2 — zero LLM.
    """

    def __init__(self) -> None:
        self._cache = get_cache()

    async def fetch_all(self) -> list[NewsItem]:
        """
        Fetch all configured RSS feeds concurrently.
        Returns deduplicated NewsItem list sorted by published_at desc.
        """
        # Check cache first
        cached = await self._cache.get(_NEWS_CACHE_KEY)
        if cached is not None:
            return [NewsItem.from_dict(d) for d in cached]

        # Fetch all feeds concurrently
        tasks = [self._fetch_feed(f) for f in RSS_FEEDS]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_items: list[NewsItem] = []
        for result in results:
            if isinstance(result, Exception):
                logger.debug("RSS feed error: %s", result)
                continue
            all_items.extend(result)

        # Deduplicate
        deduped = await self._deduplicate(all_items)

        # Sort by recency
        deduped.sort(key=lambda x: x.published_at, reverse=True)

        # Cache
        await self._cache.set(
            _NEWS_CACHE_KEY,
            [item.to_dict() for item in deduped],
            ttl=_NEWS_CACHE_TTL,
        )

        logger.info("NewsFetcher: %d items after dedup (from %d raw)", len(deduped), len(all_items))
        return deduped

    async def _fetch_feed(self, feed_config: dict) -> list[NewsItem]:
        """Parse a single RSS feed in a thread (feedparser is blocking)."""
        url = feed_config["url"]
        source = feed_config["source"]

        def _parse() -> list[NewsItem]:
            try:
                import feedparser
            except ImportError:
                logger.warning("feedparser not installed; skipping RSS feed %s", url)
                return []

            parsed = feedparser.parse(url)
            items: list[NewsItem] = []
            for entry in parsed.entries[:30]:  # limit per feed
                headline = entry.get("title", "").strip()
                if not headline:
                    continue

                body = entry.get("summary", entry.get("description", ""))[:200]
                combined_text = f"{headline}. {body}"

                # Parse published date
                pub_parsed = entry.get("published_parsed")
                if pub_parsed:
                    published = datetime(*pub_parsed[:6], tzinfo=timezone.utc)
                else:
                    published = datetime.now(timezone.utc)

                items.append(NewsItem(
                    headline=headline,
                    body_snippet=body,
                    published_at=published,
                    source=source,
                    tickers=extract_tickers(combined_text),
                    sentiment=_compute_sentiment(combined_text),
                    catalyst_type=_classify_catalyst(combined_text),
                    url=entry.get("link", ""),
                    dedup_hash=_headline_hash(headline),
                ))
            return items

        return await asyncio.to_thread(_parse)

    async def _deduplicate(self, items: list[NewsItem]) -> list[NewsItem]:
        """Remove items whose headline hash was already seen (within TTL)."""
        unique: list[NewsItem] = []
        for item in items:
            cache_key = f"{_DEDUP_PREFIX}{item.dedup_hash}"
            already_seen = await self._cache.exists(cache_key)
            if not already_seen:
                await self._cache.set(cache_key, True, ttl=_DEDUP_TTL)
                unique.append(item)
        return unique

    async def get_news_for_symbol(self, symbol: str) -> list[NewsItem]:
        """Return cached news items that mention a specific symbol."""
        all_news = await self.fetch_all()
        return [n for n in all_news if symbol in n.tickers]

    async def get_news_score(self, symbol: str) -> float:
        """
        Compute a 0-100 news sub-score for a symbol.

        Based on: sentiment direction, catalyst importance, recency.
        """
        items = await self.get_news_for_symbol(symbol)
        if not items:
            return 50.0  # neutral baseline

        # Weighted average of sentiment scores, normalised to 0-100
        total_weight = 0.0
        weighted_sentiment = 0.0
        now = datetime.now(timezone.utc)

        for item in items:
            # Time decay: 1.0 for items < 1h old, 0.3 for > 6h
            age_hours = max((now - item.published_at).total_seconds() / 3600, 0.1)
            recency_weight = max(1.0 - (age_hours / 8.0), 0.2)

            # Catalyst boost
            catalyst_boost = 1.5 if item.catalyst_type in ("earnings", "merger") else 1.0

            weight = recency_weight * catalyst_boost
            total_weight += weight
            weighted_sentiment += item.sentiment * weight

        if total_weight == 0:
            return 50.0

        avg_sentiment = weighted_sentiment / total_weight  # -1 to +1
        # Map [-1, +1] → [0, 100]
        return round(max(0.0, min(100.0, (avg_sentiment + 1) * 50)), 2)
