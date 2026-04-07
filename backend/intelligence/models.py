"""
Intelligence pipeline data models.

All models are plain dataclasses — they live in the cache layer, not in the
database.  The aggregator serialises them to dicts for cache storage and
reconstructs on read.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# News (RSS feeds)
# ---------------------------------------------------------------------------
@dataclass
class NewsItem:
    headline: str
    body_snippet: str                       # first 200 chars of body
    published_at: datetime
    source: str
    tickers: list[str] = field(default_factory=list)
    sentiment: float = 0.0                  # -1.0 … +1.0  (VADER compound)
    catalyst_type: str = "generic"          # earnings | merger | regulatory | macro | generic
    url: str = ""
    dedup_hash: str = ""                    # SHA-256 of headline for dedup

    def to_dict(self) -> dict:
        d = asdict(self)
        d["published_at"] = self.published_at.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> NewsItem:
        d = dict(d)
        if isinstance(d.get("published_at"), str):
            from dateutil.parser import parse as _parse
            d["published_at"] = _parse(d["published_at"])
        return cls(**d)


# ---------------------------------------------------------------------------
# Reddit
# ---------------------------------------------------------------------------
@dataclass
class RedditMention:
    subreddit: str
    title: str
    url: str
    tickers: list[str] = field(default_factory=list)
    upvote_ratio: float = 0.0
    comment_count: int = 0
    awards: int = 0
    sentiment: float = 0.0                  # VADER compound on title + top comments
    urgency_score: float = 0.0
    created_utc: float = 0.0                # unix timestamp

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> RedditMention:
        return cls(**d)


# ---------------------------------------------------------------------------
# NSE Insider / Block Deals
# ---------------------------------------------------------------------------
@dataclass
class InsiderDeal:
    symbol: str
    client_name: str
    quantity: int
    trade_price: float
    deal_type: str                          # "B" (buy) | "S" (sell)
    value_cr: float                         # value in crores
    is_promoter: bool = False
    trade_date: str = ""                    # YYYY-MM-DD string from NSE

    @property
    def signal_score(self) -> float:
        """
        Rule-based scoring for insider deal significance.

        Promoter buy > 5Cr  → 90
        Promoter buy > 1Cr  → 70
        Inst. buy > 50Cr    → 60
        Inst. buy > 10Cr    → 40
        Promoter sell > 10Cr → -80
        Promoter sell > 1Cr  → -50
        Inst. sell > 50Cr   → -40
        """
        if self.deal_type == "B":
            if self.is_promoter:
                if self.value_cr >= 5:
                    return 90.0
                if self.value_cr >= 1:
                    return 70.0
                return 50.0
            else:
                if self.value_cr >= 50:
                    return 60.0
                if self.value_cr >= 10:
                    return 40.0
                return 20.0
        else:  # sell
            if self.is_promoter:
                if self.value_cr >= 10:
                    return -80.0
                if self.value_cr >= 1:
                    return -50.0
                return -30.0
            else:
                if self.value_cr >= 50:
                    return -40.0
                return -10.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["signal_score"] = self.signal_score
        return d

    @classmethod
    def from_dict(cls, d: dict) -> InsiderDeal:
        d = {k: v for k, v in d.items() if k != "signal_score"}
        return cls(**d)


# ---------------------------------------------------------------------------
# FII / DII
# ---------------------------------------------------------------------------
@dataclass
class FIIDIISnapshot:
    date: str                               # YYYY-MM-DD
    fii_net_cash: float = 0.0               # ₹Cr
    fii_net_futures: float = 0.0            # ₹Cr
    dii_net_cash: float = 0.0               # ₹Cr
    rolling_5d_fii: float = 0.0             # 5-day rolling net

    @property
    def regime_signal(self) -> str:
        """Derive bias from institutional flows."""
        if self.fii_net_cash > 2000:
            return "institutional_buying"
        if self.fii_net_cash < -2000:
            return "institutional_selling"
        return "neutral"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["regime_signal"] = self.regime_signal
        return d

    @classmethod
    def from_dict(cls, d: dict) -> FIIDIISnapshot:
        d = {k: v for k, v in d.items() if k != "regime_signal"}
        return cls(**d)


# ---------------------------------------------------------------------------
# Global Markets
# ---------------------------------------------------------------------------
@dataclass
class GlobalSnapshot:
    """Pre-market and intraday global macro indicators."""
    timestamp: str = ""
    sgx_nifty: float = 0.0
    sgx_premium_pct: float = 0.0            # SGX vs prev Nifty close
    dow_futures: float = 0.0
    nasdaq_futures: float = 0.0
    crude_oil: float = 0.0
    gold: float = 0.0
    usd_inr: float = 0.0
    vix_india: float = 0.0
    vix_us: float = 0.0
    global_risk_signal: str = "neutral"     # risk_on | risk_off | neutral

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> GlobalSnapshot:
        return cls(**d)


# ---------------------------------------------------------------------------
# Corporate Announcements
# ---------------------------------------------------------------------------
@dataclass
class CorpAnnouncement:
    symbol: str
    subject: str
    announcement_type: str                  # earnings | board_meeting | dividend | bonus_split | merger | agm | drhp
    exchange_date: str = ""                 # date from NSE
    description: str = ""
    requires_llm: bool = False              # True if earnings or ambiguous merger

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> CorpAnnouncement:
        return cls(**d)


# ---------------------------------------------------------------------------
# Intelligence Score (Aggregated Output)
# ---------------------------------------------------------------------------
SCORE_WEIGHTS = {
    "news":      0.25,
    "reddit":    0.15,
    "insider":   0.20,
    "fii":       0.15,
    "global":    0.10,
    "technical": 0.15,
}

THRESHOLDS = {
    "watchlist_entry":  60,   # score > 60 → add to today's watchlist
    "priority_entry":   75,   # score > 75 → first capital allocation
    "avoid":            30,   # score < 30 → skip (bearish intel)
}


@dataclass
class IntelligenceScore:
    symbol: str
    score: float = 50.0                     # 0-100 composite
    direction: str = "neutral"              # bullish | bearish | neutral
    confidence: float = 0.5                 # 0.0 – 1.0
    catalysts: list[str] = field(default_factory=list)
    sources_hit: int = 0                    # how many sources mentioned this symbol
    last_updated: datetime = field(default_factory=_utcnow)

    # Sub-scores (0-100 each, weighted into final score)
    news_score: float = 50.0
    reddit_score: float = 50.0
    insider_score: float = 50.0
    fii_sector_score: float = 50.0
    global_score: float = 50.0
    technical_score: float = 50.0

    def compute_composite(self) -> None:
        """Recompute composite score from sub-scores using weights."""
        self.score = (
            self.news_score      * SCORE_WEIGHTS["news"]
            + self.reddit_score  * SCORE_WEIGHTS["reddit"]
            + self.insider_score * SCORE_WEIGHTS["insider"]
            + self.fii_sector_score * SCORE_WEIGHTS["fii"]
            + self.global_score  * SCORE_WEIGHTS["global"]
            + self.technical_score * SCORE_WEIGHTS["technical"]
        )
        self.score = round(self.score, 2)

        # Derive direction
        if self.score >= 65:
            self.direction = "bullish"
        elif self.score <= 35:
            self.direction = "bearish"
        else:
            self.direction = "neutral"

        # Confidence: how many sources agree + how extreme the score is
        extremity = abs(self.score - 50) / 50          # 0..1
        source_factor = min(self.sources_hit / 4, 1.0) # 0..1 (4+ sources = max)
        self.confidence = round(0.5 * extremity + 0.5 * source_factor, 2)
        self.last_updated = _utcnow()

    @property
    def is_watchlist(self) -> bool:
        return self.score >= THRESHOLDS["watchlist_entry"]

    @property
    def is_priority(self) -> bool:
        return self.score >= THRESHOLDS["priority_entry"]

    @property
    def is_avoid(self) -> bool:
        return self.score < THRESHOLDS["avoid"]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["last_updated"] = self.last_updated.isoformat()
        d["is_watchlist"] = self.is_watchlist
        d["is_priority"] = self.is_priority
        d["is_avoid"] = self.is_avoid
        return d

    @classmethod
    def from_dict(cls, d: dict) -> IntelligenceScore:
        d = dict(d)
        # Remove computed properties
        for key in ("is_watchlist", "is_priority", "is_avoid"):
            d.pop(key, None)
        if isinstance(d.get("last_updated"), str):
            from dateutil.parser import parse as _parse
            d["last_updated"] = _parse(d["last_updated"])
        return cls(**d)
