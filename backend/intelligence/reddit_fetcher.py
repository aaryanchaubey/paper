"""
Reddit fetcher — PRAW client for Indian stock market subreddits.

Extracts ticker mentions, sentiment, and momentum scores.
Zero LLM tokens — uses VADER for sentiment.

Requires REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT
environment variables for PRAW authentication.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Optional

from backend.cache.factory import get_cache
from backend.intelligence.models import RedditMention
from backend.intelligence.news_fetcher import extract_tickers, _compute_sentiment

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
SUBREDDITS = [
    "IndianStockMarket",
    "IndiaInvestments",
    "Daytrading",
    "stocks",
    "SecurityAnalysis",
]

FETCH_MODES = ["hot", "top"]   # "rising" dropped — often empty
PER_SUBREDDIT_LIMIT = 30

_CACHE_KEY = "intel:reddit:all"
_CACHE_TTL = 3600              # 1 hour

# Urgency keywords (retail FOMO indicators)
_URGENCY_WORDS = {"today", "now", "buy", "moon", "rocket", "yolo", "all-in",
                  "breaking", "urgent", "hurry", "last chance", "squeeze"}


def _urgency_score(text: str) -> float:
    """0.0-1.0 urgency score based on keyword density."""
    lower = text.lower()
    hits = sum(1 for w in _URGENCY_WORDS if w in lower)
    return min(hits / 3.0, 1.0)


class RedditFetcher:
    """
    Fetches posts from Indian stock market subreddits via PRAW.
    Falls back gracefully if PRAW credentials are not configured.
    """

    def __init__(self) -> None:
        self._cache = get_cache()
        self._reddit = None

    def _get_reddit(self):
        """Lazy-init PRAW Reddit instance."""
        if self._reddit is not None:
            return self._reddit

        client_id = os.getenv("REDDIT_CLIENT_ID")
        client_secret = os.getenv("REDDIT_CLIENT_SECRET")
        user_agent = os.getenv("REDDIT_USER_AGENT", "algo-trading-bot/1.0")

        if not client_id or not client_secret:
            logger.info("Reddit credentials not configured; RedditFetcher disabled")
            return None

        try:
            import praw
            self._reddit = praw.Reddit(
                client_id=client_id,
                client_secret=client_secret,
                user_agent=user_agent,
            )
            return self._reddit
        except ImportError:
            logger.warning("praw not installed; RedditFetcher disabled")
            return None

    async def fetch_all(self) -> list[RedditMention]:
        """
        Fetch posts from all subreddits concurrently.
        Returns all RedditMention objects sorted by momentum score desc.
        """
        cached = await self._cache.get(_CACHE_KEY)
        if cached is not None:
            return [RedditMention.from_dict(d) for d in cached]

        reddit = self._get_reddit()
        if reddit is None:
            return []

        # Fetch each subreddit in a thread (PRAW is blocking)
        tasks = [self._fetch_subreddit(sub) for sub in SUBREDDITS]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_mentions: list[RedditMention] = []
        for result in results:
            if isinstance(result, Exception):
                logger.debug("Reddit fetch error: %s", result)
                continue
            all_mentions.extend(result)

        # Sort by momentum (upvote_ratio × log(1+comments))
        import math
        all_mentions.sort(
            key=lambda m: m.upvote_ratio * math.log1p(m.comment_count),
            reverse=True,
        )

        await self._cache.set(
            _CACHE_KEY,
            [m.to_dict() for m in all_mentions],
            ttl=_CACHE_TTL,
        )
        logger.info("RedditFetcher: %d posts collected from %d subreddits",
                     len(all_mentions), len(SUBREDDITS))
        return all_mentions

    async def _fetch_subreddit(self, subreddit_name: str) -> list[RedditMention]:
        """Fetch posts from a single subreddit (in thread)."""
        def _fetch() -> list[RedditMention]:
            reddit = self._get_reddit()
            if reddit is None:
                return []

            sub = reddit.subreddit(subreddit_name)
            mentions: list[RedditMention] = []
            seen_ids: set[str] = set()

            for mode in FETCH_MODES:
                try:
                    if mode == "hot":
                        posts = sub.hot(limit=PER_SUBREDDIT_LIMIT)
                    elif mode == "top":
                        posts = sub.top(time_filter="day", limit=PER_SUBREDDIT_LIMIT)
                    else:
                        continue

                    for post in posts:
                        if post.id in seen_ids:
                            continue
                        seen_ids.add(post.id)

                        title = post.title or ""
                        tickers = extract_tickers(title)

                        # Only include posts that mention tickers
                        if not tickers:
                            continue

                        # Sentiment on title
                        sentiment = _compute_sentiment(title)

                        mentions.append(RedditMention(
                            subreddit=subreddit_name,
                            title=title,
                            url=f"https://reddit.com{post.permalink}",
                            tickers=tickers,
                            upvote_ratio=post.upvote_ratio,
                            comment_count=post.num_comments,
                            awards=getattr(post, "total_awards_received", 0),
                            sentiment=sentiment,
                            urgency_score=_urgency_score(title),
                            created_utc=post.created_utc,
                        ))
                except Exception as e:
                    logger.debug("Reddit r/%s %s error: %s", subreddit_name, mode, e)

            return mentions

        return await asyncio.to_thread(_fetch)

    async def get_mentions_for_symbol(self, symbol: str) -> list[RedditMention]:
        """Return cached Reddit mentions for a specific symbol."""
        all_mentions = await self.fetch_all()
        return [m for m in all_mentions if symbol in m.tickers]

    async def get_reddit_score(self, symbol: str) -> float:
        """
        Compute a 0-100 reddit sub-score for a symbol.

        Based on: mention count, upvote quality, sentiment, urgency.
        """
        mentions = await self.get_mentions_for_symbol(symbol)
        if not mentions:
            return 50.0  # neutral baseline

        import math

        total_momentum = 0.0
        total_sentiment = 0.0

        for m in mentions:
            momentum = m.upvote_ratio * math.log1p(m.comment_count)
            total_momentum += momentum
            total_sentiment += m.sentiment * momentum

        avg_sentiment = total_sentiment / total_momentum if total_momentum > 0 else 0
        # Mention velocity boost: more mentions = higher score
        mention_factor = min(len(mentions) / 5.0, 1.0)  # cap at 5 mentions

        # Map [-1, +1] sentiment + mention factor → [0, 100]
        base = (avg_sentiment + 1) * 50   # 0-100
        boosted = base * (0.6 + 0.4 * mention_factor)
        return round(max(0.0, min(100.0, boosted)), 2)
