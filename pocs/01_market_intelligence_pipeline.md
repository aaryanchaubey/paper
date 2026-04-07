# POC 01 — Market Intelligence Pipeline
## Universal Research & Data Backbone (Feeds All Strategies)

**Implementation Order: FIRST — Nothing runs without this.**
**Scope: backend/intelligence/**

---

## 1. PURPOSE

Every strategy in this system — intraday, swing, F&O, long-term — makes better
decisions when it knows WHY a stock is moving, not just THAT it is moving.
This module is the single source of truth for all non-price intelligence.
It runs continuously (pre-market heavy, lighter intraday) and publishes scored
intelligence objects that every other module consumes.

---

## 2. DATA SOURCES

### 2.1 News (RSS + Web Scraping)

```python
NEWS_SOURCES = [
    # Feed URL                                              Priority
    "https://economictimes.indiatimes.com/markets/rss.cms",   # 1
    "https://www.moneycontrol.com/rss/business.xml",           # 1
    "https://feeds.feedburner.com/ndtvprofit-latest",          # 2
    "https://www.businessstandard.com/rss/markets-106.rss",    # 2
    "https://www.livemint.com/rss/markets",                    # 2
    "https://zeenews.india.com/rss/business-news.xml",         # 3
]

# What we extract per article:
NewsItem = {
    "headline":     str,
    "body_snippet": str,       # first 200 chars of body only
    "published_at": datetime,
    "source":       str,
    "tickers":      list[str], # extracted by regex against NSE symbol list
    "sentiment":    float,     # -1.0 to +1.0 (VADER, no LLM)
    "catalyst_type": str,      # "earnings"|"merger"|"regulatory"|"macro"|"generic"
}
```

### 2.2 Reddit (PRAW)

```python
REDDIT_SOURCES = {
    "subreddits": [
        "IndianStockMarket",   # largest Indian retail community
        "IndiaInvestments",    # long-term focused
        "Daytrading",          # intraday signals
        "stocks",              # global sentiment
        "SecurityAnalysis",    # fundamental deep dives
    ],
    "fetch_modes": ["hot", "top_24h", "rising"],
    "per_subreddit_limit": 50,   # posts per mode

    "extract_per_post": {
        "tickers":        list[str],   # regex + NSE list match
        "upvote_ratio":   float,
        "comment_count":  int,
        "awards":         int,
        "sentiment":      float,       # VADER on title + top 3 comments
        "urgency_score":  float,       # mentions of "today"|"now"|"buy"|"moon"
    }
}
```

### 2.3 NSE Insider / Block Deals

```python
INSIDER_SOURCE = {
    "bulk_deals": "https://www.nseindia.com/api/block-deal",
    "insider_trading": "https://www.nseindia.com/api/corporates-pit",
    "refresh": "every 30 min during market hours",

    "extract": {
        "symbol":       str,
        "client_name":  str,
        "quantity":     int,
        "trade_price":  float,
        "deal_type":    str,    # "B" buy | "S" sell
        "value_cr":     float,  # crores traded
        "promoter":     bool,   # is client a promoter?
    },

    "signal_rules": {
        # Promoter buying > ₹5Cr → strong bullish signal
        # Institutional buying > ₹50Cr → moderate bullish
        # Promoter selling > ₹10Cr → bearish flag
        # Multiple insiders same direction same day → highest confidence
    }
}
```

### 2.4 FII / DII Provisional Data

```python
FII_DII_SOURCE = {
    "url": "https://www.nseindia.com/api/fiidiiTradeReact",
    "published": "~7:00 AM IST (previous day provisional)",
    "refresh": "once daily at 07:15 AM",

    "extract": {
        "fii_net_cash":     float,   # ₹Cr net buy/(sell) in cash market
        "fii_net_futures":  float,   # ₹Cr net in futures
        "dii_net_cash":     float,
        "rolling_5d_fii":   float,   # 5-day rolling net
    },

    "regime_signals": {
        "fii_net_cash > 2000":   "institutional_buying → bullish bias",
        "fii_net_cash < -2000":  "institutional_selling → bearish bias",
        "fii_net_futures > 0":   "hedgers net long → confidence in upside",
    }
}
```

### 2.5 Global Markets

```python
GLOBAL_SOURCES = {
    "SGX_NIFTY":     "^NSEI (yfinance pre-market)",
    "DOW_FUTURES":   "YM=F",
    "NASDAQ_FUTURES":"NQ=F",
    "CRUDE_OIL":     "CL=F",
    "GOLD":          "GC=F",
    "USD_INR":       "USDINR=X",
    "VIX_INDIA":     "^INDIAVIX",
    "VIX_US":        "^VIX",

    "refresh": "every 5 min pre-market; every 15 min during market",

    "derive": {
        "sgx_premium_pct":    float,   # SGX vs prev Nifty close
        "global_risk_on_off": str,     # "risk_on"|"risk_off"|"neutral"
        "crude_impact":       str,     # high crude → bearish FMCG, bullish OMCs
    }
}
```

### 2.6 NSE Corporate Announcements

```python
CORP_ANNOUNCEMENTS = {
    "url": "https://www.nseindia.com/api/corporate-announcements",
    "types_we_care_about": [
        "Financial Results",      # earnings → LLM call needed
        "Board Meeting",          # results date → add to calendar
        "Dividend",               # dividend date → price support
        "Bonus / Split",          # supply increase → short-term dip
        "Merger / Acquisition",   # major catalyst → LLM call
        "AGM",                    # no trading impact usually
        "DRHP / IPO",             # sector sentiment
    ],
    "refresh": "every 2 hours; once at 6:00 AM pre-market"
}
```

---

## 3. PROCESSING PIPELINE — THREE TIERS

```
RAW DATA
   │
   ▼
TIER 1 — Rule-Based (0 tokens, 0 cost)
   ├── Ticker extraction: regex r'\b[A-Z]{2,10}\b' ∩ NSE_SYMBOL_SET
   ├── Insider deal scoring: formula(quantity × price × promoter_flag)
   ├── FII/DII: direct numerical comparison
   ├── Global: direct numerical comparison
   └── Deduplication: SHA256 hash of headline → skip duplicates
   │
   ▼
TIER 2 — NLP / Heuristics (0 tokens, 0 cost)
   ├── Sentiment: VADER SentimentIntensityAnalyzer on headline+snippet
   ├── Reddit momentum: upvote_ratio × log(1+comments) × mention_freq
   ├── Catalyst classification: keyword matching
   │   ("Q3 results"→earnings, "merger"→MA, "RBI"→regulatory)
   └── Urgency score: time-decay weight (1h ago = 1.0x, 6h ago = 0.3x)
   │
   ▼
TIER 3 — LLM (tokens, max 5 calls/day)
   ├── ONLY IF: earnings result needs interpretation
   ├── ONLY IF: ambiguous merger/regulatory catalyst
   ├── ONLY IF: conflicting signals need resolution
   ├── Batch: max 5 articles per call → 1 JSON response
   └── Output schema enforced → no hallucination risk

OUTPUT: IntelligenceScore per symbol
```

---

## 4. INTELLIGENCE SCORING MODEL

```python
@dataclass
class IntelligenceScore:
    symbol:            str
    score:             float     # 0–100 composite
    direction:         str       # "bullish" | "bearish" | "neutral"
    confidence:        float     # 0.0–1.0
    catalysts:         list[str] # e.g. ["earnings_beat", "block_deal_buy"]
    sources_hit:       int       # how many sources mentioned this symbol
    last_updated:      datetime

    # Sub-scores (0–100 each, weighted into final score)
    news_score:        float     # weight 25%
    reddit_score:      float     # weight 15%
    insider_score:     float     # weight 20%
    fii_sector_score:  float     # weight 15%
    global_score:      float     # weight 10%
    technical_score:   float     # weight 15% (from existing scanner)

WEIGHTS = {
    "news":     0.25,
    "reddit":   0.15,
    "insider":  0.20,
    "fii":      0.15,
    "global":   0.10,
    "technical":0.15,
}

THRESHOLDS = {
    "watchlist_entry":  60,   # score > 60 → add to today's watchlist
    "priority_entry":   75,   # score > 75 → first capital allocation
    "avoid":            30,   # score < 30 → skip for day (bearish intel)
}
```

---

## 5. TOKEN OPTIMIZATION

```
OPERATION                              TOKENS     FREQUENCY
──────────────────────────────────────────────────────────
RSS feed parsing                       0          Every 30 min
Ticker extraction (regex)              0          Per article
VADER sentiment                        0          Per article
Reddit mention scoring                 0          Every 60 min
NSE insider/block deal parsing         0          Every 30 min
FII/DII numerical processing           0          Once daily
Global market data (yfinance)          0          Every 5–15 min
Earnings result interpretation         ~1800      Max 2×/day
Merger/regulatory analysis             ~600       Max 2×/day
Conflict resolution call               ~400       Max 1×/day
──────────────────────────────────────────────────────────
TOTAL BUDGET                           ~5000      Per day
──────────────────────────────────────────────────────────
```

### 5.1 LLM Call Template (compressed)

```python
INTEL_PROMPT = """MARKET_INTEL_BATCH:
{symbol}: {catalyst_type}
ARTICLES: {concatenated_headlines_and_snippets}
→ JSON only: [{"symbol":"X","direction":"buy|sell|neutral","confidence":0.0-1.0,"reason":"<15 words"}]"""

# Max input: 1500 tokens. Max output: 200 tokens. Cache TTL: 4 hours.
```

---

## 6. CACHING ARCHITECTURE

```python
CACHE_KEYS = {
    "intel:score:{symbol}":        TTL=3600,   # 1h — main score
    "intel:news:{hash}":           TTL=14400,  # 4h — dedup + result
    "intel:reddit:all":            TTL=3600,   # 1h — full Reddit batch
    "intel:insider:today":         TTL=1800,   # 30min — block deals
    "intel:fii:today":             TTL=86400,  # daily — FII data
    "intel:global:snapshot":       TTL=300,    # 5min — SGX/VIX
    "intel:announcements:today":   TTL=7200,   # 2h — corp actions
    "intel:watchlist:today":       TTL=28800,  # until market close
}
```

---

## 7. SCHEDULER INTEGRATION

```
06:00  IntelPipeline.full_run()          ← heavy pre-market pass
07:00  IntelPipeline.fii_refresh()       ← FII data published ~7AM
08:30  IntelPipeline.pre_open_refresh()  ← final watchlist lock
09:30+ IntelPipeline.light_refresh()     ← every 30 min, intraday only
         (news + insider only; no LLM unless breaking catalyst)
11:30  IntelPipeline.midday_refresh()    ← attached to midday_scan job
15:45  IntelPipeline.eod_archive()       ← archive today's intel for backtesting
```

---

## 8. COMPONENT MAP

```
backend/intelligence/
├── __init__.py
├── news_fetcher.py          # RSS fetch, VADER, dedup, ticker extraction
├── reddit_fetcher.py        # PRAW, mention scoring, sentiment
├── insider_fetcher.py       # NSE block deal + PIT API
├── fii_fetcher.py           # FII/DII provisional data
├── global_markets.py        # yfinance global snapshot
├── corp_announcements.py    # NSE corporate actions
├── llm_analyst.py           # Batched LLM calls (≤5/day)
├── intel_aggregator.py      # Weighted scoring → IntelligenceScore
├── intel_scheduler.py       # Cron jobs for intel refresh
└── models.py                # IntelligenceScore, NewsItem, InsiderDeal
```

---

## 9. OUTPUT CONTRACT

Every downstream module reads intelligence through one call:

```python
async def get_intel(symbol: str) -> IntelligenceScore:
    """
    Returns cached IntelligenceScore for symbol.
    Falls back to neutral score if cache miss (never blocks).
    """

async def get_watchlist_today() -> list[IntelligenceScore]:
    """
    Returns all symbols with score > THRESHOLDS["watchlist_entry"],
    sorted descending by score.
    """

async def get_priority_symbols() -> list[str]:
    """
    Returns symbols with score > 75 — first capital allocation targets.
    """
```

---

## 10. DATA FLOW DIAGRAM

```
External Sources          Processing              Consumers
─────────────────         ──────────              ─────────────────
RSS Feeds         ──┐
Reddit (PRAW)     ──┤
NSE Insider API   ──┼──► IntelAggregator ──► Cache ──► PlanBuilder (03)
FII/DII API       ──┤     (Tier 1+2+3)              ──► StrategyEngine (04)
NSE Corp Actions  ──┤                               ──► SwingResearcher (05)
Global (yfinance) ──┘                               ──► F&O Selector (06)
                                                    ──► LT Researcher (07)
                                                    ──► RiskManager (02)
```
