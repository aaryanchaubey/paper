"""
Intelligence Pipeline — Market research backbone.

Public API (consumed by all downstream modules):

    from backend.intelligence import get_intel, get_watchlist_today, get_priority_symbols

    score = await get_intel("RELIANCE")          # IntelligenceScore
    watchlist = await get_watchlist_today()       # list[IntelligenceScore]
    priority = await get_priority_symbols()      # list[str]
"""
from backend.intelligence.models import (
    IntelligenceScore,
    NewsItem,
    RedditMention,
    InsiderDeal,
    FIIDIISnapshot,
    GlobalSnapshot,
    CorpAnnouncement,
    SCORE_WEIGHTS,
    THRESHOLDS,
)
from backend.intelligence.intel_aggregator import IntelAggregator

# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------
_aggregator: IntelAggregator | None = None


def _get_aggregator() -> IntelAggregator:
    global _aggregator
    if _aggregator is None:
        _aggregator = IntelAggregator()
    return _aggregator


async def get_intel(symbol: str) -> IntelligenceScore:
    """Return IntelligenceScore for a symbol (cached, never blocks)."""
    return await _get_aggregator().get_intel(symbol)


async def get_watchlist_today() -> list[IntelligenceScore]:
    """Return today's watchlist (score > 60), sorted by score desc."""
    return await _get_aggregator().get_watchlist_today()


async def get_priority_symbols() -> list[str]:
    """Return symbols with score > 75 — first capital allocation targets."""
    return await _get_aggregator().get_priority_symbols()


def get_aggregator() -> IntelAggregator:
    """Return the IntelAggregator singleton (for scheduler integration)."""
    return _get_aggregator()


__all__ = [
    # Public API functions
    "get_intel",
    "get_watchlist_today",
    "get_priority_symbols",
    "get_aggregator",
    # Data models
    "IntelligenceScore",
    "NewsItem",
    "RedditMention",
    "InsiderDeal",
    "FIIDIISnapshot",
    "GlobalSnapshot",
    "CorpAnnouncement",
    # Constants
    "SCORE_WEIGHTS",
    "THRESHOLDS",
]
