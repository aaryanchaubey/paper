# COST OPTIMIZATION STRATEGY
## Zero Infrastructure Cost — Pay Only for API Calls

**Philosophy**: Every tool, library, database, cache, and service is FREE.
The only money spent is on LLM API calls (per token, usage-based).

---

## Complete Free Stack

### What We Use & Why It's Free

| Component | Choice | Cost | Why |
|---|---|---|---|
| Database | PostgreSQL (local) | FREE | Self-hosted, DBeaver connected |
| Cache L1 | cachetools TTLCache | FREE | Pure Python, in-memory, pip install |
| Cache L2 | DiskCache | FREE | File-based, persistent, pip install |
| Cache L3 | Redis (local) | FREE | Self-installed, optional only |
| Market Data | yfinance | FREE | Yahoo Finance wrapper |
| NSE Data | nsepython / jugaad-trader | FREE | NSE official feed wrappers |
| Task Queue | APScheduler | FREE | Replaces Celery entirely |
| Background | FastAPI BackgroundTasks | FREE | Built into FastAPI |
| Backend | FastAPI + SQLAlchemy | FREE | Open source |
| Frontend | React + Vite + Shadcn | FREE | Open source |
| Charts | TradingView Lightweight | FREE | Free tier, no watermark |
| Live Broker | Dhan API | FREE | No monthly API cost |
| Live Broker | Shoonya API | FREE | Zero brokerage too |
| Paper Broker | Internal Simulator | FREE | We built it |
| Encryption | cryptography (Fernet) | FREE | pip install |
| ORM | SQLAlchemy 2.0 | FREE | Open source |
| Migrations | Alembic | FREE | Open source |

### What Costs Money (Only This)

| Item | Cost | When |
|---|---|---|
| LLM API calls | Per token only | When AI features used |
| Zerodha Kite API | ₹2,000/month | Only after ₹50,000 capital |
| Cloud hosting | Avoid for now | Run locally |

---

## Cache Architecture — Three Free Tiers

```
Request
   │
   ▼
L1: cachetools TTLCache (in-memory, microseconds)
   │ HIT → return immediately
   │ MISS
   ▼
L2: DiskCache (SQLite-based file cache, milliseconds)
   │ HIT → return, populate L1
   │ MISS
   ▼
L3: Redis (optional, disabled by default)
   │ HIT → return, populate L1+L2
   │ MISS
   ▼
Source: yfinance / NSE API / Broker API
   │ → populate all cache layers
   ▼
Return data
```

### Cache Backend Config

```python
# .env
CACHE_BACKEND=memory       # memory | diskcache | redis (default: memory)
CACHE_DIR=./cache          # for diskcache (auto-created)
REDIS_URL=redis://localhost:6379/0   # only used if CACHE_BACKEND=redis
```

### backend/cache/factory.py
```python
import os
from typing import Protocol

class CacheBackend(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl: int = 60) -> None: ...
    async def delete(self, key: str) -> None: ...
    async def flush(self) -> None: ...

def get_cache() -> CacheBackend:
    backend = os.getenv("CACHE_BACKEND", "memory")
    if backend == "memory":
        from backend.cache.memory import MemoryCache
        return MemoryCache()
    elif backend == "diskcache":
        from backend.cache.disk import DiskCacheBackend
        return DiskCacheBackend(directory=os.getenv("CACHE_DIR", "./cache"))
    elif backend == "redis":
        from backend.cache.redis_backend import RedisCache
        return RedisCache(url=os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    raise ValueError(f"Unknown cache backend: {backend}")

# Singleton
_cache_instance = None
def cache() -> CacheBackend:
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = get_cache()
    return _cache_instance
```

### backend/cache/memory.py (Default — Zero Dependencies)
```python
from cachetools import TTLCache
import json
import asyncio

class MemoryCache:
    """
    In-memory TTL cache using cachetools.
    Zero infrastructure. Lost on restart (fine for market data).
    Default for development and paper trading.

    pip install cachetools
    """
    def __init__(self, maxsize: int = 10_000, default_ttl: int = 60):
        self._cache = TTLCache(maxsize=maxsize, ttl=default_ttl)
        self._ttl_map: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self._cache.get(key)

    async def set(self, key: str, value: str, ttl: int = 60) -> None:
        # TTLCache uses single TTL; store per-key TTL separately for clarity
        old_ttl = self._cache.ttl
        self._cache.ttl = ttl
        self._cache[key] = value
        self._cache.ttl = old_ttl  # restore default

    async def delete(self, key: str) -> None:
        self._cache.pop(key, None)

    async def flush(self) -> None:
        self._cache.clear()
```

### backend/cache/disk.py (Persistent — Zero Infrastructure)
```python
import diskcache
import asyncio

class DiskCacheBackend:
    """
    File-based persistent cache using DiskCache (SQLite under the hood).
    Survives restarts. Great for historical data and LLM responses.
    Zero infrastructure needed.

    pip install diskcache
    """
    def __init__(self, directory: str = "./cache"):
        self._cache = diskcache.Cache(directory)

    async def get(self, key: str) -> str | None:
        return self._cache.get(key)

    async def set(self, key: str, value: str, ttl: int = 60) -> None:
        self._cache.set(key, value, expire=ttl)

    async def delete(self, key: str) -> None:
        self._cache.delete(key)

    async def flush(self) -> None:
        self._cache.clear()
```

### backend/cache/redis_backend.py (Optional — Enable When Scaling)
```python
class RedisCache:
    """
    Redis cache. Only use when:
    - Running multiple backend processes
    - Capital > ₹5,00,000 (scaling stage)
    - pip install redis[hiredis]
    """
    def __init__(self, url: str):
        import redis.asyncio as aioredis
        self._redis = aioredis.from_url(url)

    async def get(self, key: str) -> str | None:
        val = await self._redis.get(key)
        return val.decode() if val else None

    async def set(self, key: str, value: str, ttl: int = 60) -> None:
        await self._redis.setex(key, ttl, value)

    async def delete(self, key: str) -> None:
        await self._redis.delete(key)

    async def flush(self) -> None:
        await self._redis.flushdb()
```

---

## Task Queue — APScheduler Replaces Celery Entirely

**Celery requires Redis. APScheduler requires nothing.**

```python
# backend/core/scheduler.py
from apscheduler.schedulers.asyncio import AsyncIOScheduler
# pip install apscheduler  ← free, zero infrastructure

scheduler = AsyncIOScheduler()

# All our jobs:
scheduler.add_job(pre_market_scan,        'cron', hour=9,  minute=0)
scheduler.add_job(run_strategy_scan,      'cron', hour='9-15', minute='*/5')
scheduler.add_job(monitor_positions,      'cron', minute='*')
scheduler.add_job(close_all_positions,    'cron', hour=15, minute=15)
scheduler.add_job(generate_eod_summary,   'cron', hour=15, minute=30)
scheduler.add_job(update_goal_tracker,    'cron', hour=15, minute=35)

scheduler.start()  # runs inside FastAPI lifespan, no separate process needed
```

No Celery. No Redis queue. One less service to run.

---

## LLM Cost Optimization (Most Critical)

API calls are our ONLY expense. Minimize aggressively.

### Rule 1: Cache LLM Responses

```python
# backend/llm/cached_client.py

class CachedLLMClient:
    """Wraps LiteLLMClient with aggressive caching."""

    CACHE_TTL = {
        "daily_briefing":  86400,   # 24 hours — generate ONCE per day
        "sentiment":        7200,   # 2 hours — per symbol
        "trade_review":     604800, # 7 days — static after trade closes
        "market_summary":   3600,   # 1 hour
    }

    async def daily_briefing(self, date: str, market_data: dict) -> dict:
        key = f"llm:briefing:{date}"
        cached = await cache().get(key)
        if cached:
            return json.loads(cached)  # FREE — no API call
        result = await self._llm.daily_briefing(market_data)
        await cache().set(key, json.dumps(result), ttl=86400)
        return result  # called ONCE per day, not 20 times

    async def get_sentiment(self, symbol: str, news: list[str]) -> dict:
        news_hash = hashlib.md5(str(news).encode()).hexdigest()[:8]
        key = f"llm:sentiment:{symbol}:{news_hash}"
        cached = await cache().get(key)
        if cached:
            return json.loads(cached)
        result = await self._llm.get_sentiment(symbol, news)
        await cache().set(key, json.dumps(result), ttl=7200)
        return result

    async def review_trade(self, trade_id: str, trade: dict) -> dict:
        key = f"llm:review:{trade_id}"
        cached = await cache().get(key)
        if cached:
            return json.loads(cached)  # never regenerate closed trade review
        result = await self._llm.review_trade(trade)
        await cache().set(key, json.dumps(result), ttl=604800)  # cache 7 days
        return result
```

### Rule 2: Use Cheapest Provider for Routine Tasks

```python
# Tiered provider strategy
PROVIDER_TIERS = {
    "critical":  "claude",      # complex analysis, important decisions
    "standard":  "deepseek",    # routine sentiment, trade reviews
    "cheap":     "deepseek",    # bulk backtesting analysis
}

# DeepSeek is ~20x cheaper than Claude for same quality on routine tasks
# Use Claude only when it matters (strategy insights, complex analysis)
```

### Rule 3: Token Budget Per Call

```python
# Keep prompts tight. Every word = money.
MAX_TOKENS = {
    "daily_briefing": 500,    # cap response
    "sentiment":      200,    # just the JSON
    "trade_review":   300,    # focused feedback
}
```

### Rule 4: Batch EOD Processing

```python
# DON'T review trades in real-time (expensive if many trades)
# DO batch process all trades at EOD in one scheduler job

async def eod_batch_review():
    """Run at 3:30 PM. Review ALL today's closed trades in one go."""
    trades = await get_todays_closed_trades()
    for trade in trades:
        # Each review is cached — won't re-call LLM if already done
        review = await cached_llm.review_trade(trade["id"], trade)
        await save_trade_review(trade["id"], review)
```

### Rule 5: LLM Call Budget Tracker

```python
# Alert when daily spend approaches limit
DAILY_LLM_BUDGET_USD = 0.50   # 50 cents/day max during development

async def check_llm_budget():
    today_cost = await get_today_llm_cost()
    if today_cost > DAILY_LLM_BUDGET_USD * 0.8:
        logger.warning(f"LLM budget at 80%: ${today_cost:.3f}")
    if today_cost > DAILY_LLM_BUDGET_USD:
        logger.error("LLM daily budget exceeded. Pausing non-critical calls.")
        await settings.set("llm_paused", "true")
```

---

## Free Market Data Strategy

```
Historical (backtesting):
  yfinance          → FREE, up to 2 years of daily + intraday data
  NSE official      → FREE, EOD data

Real-time (paper trading):
  yfinance fast_info → FREE, delayed 15 min (fine for paper)
  nsepython         → FREE, near real-time NSE data
  jugaad-trader     → FREE, live NSE feed (unofficial)

Real-time (live trading):
  Dhan WebSocket    → FREE with Dhan account
  Shoonya WebSocket → FREE with Shoonya account
  → Real-time data comes FREE from your broker's API
```

### Data Caching Strategy (Saves Repeated yfinance Calls)

```python
MARKET_DATA_TTL = {
    "quote":      30,       # 30 seconds for current price
    "ohlcv_1m":   60,       # 1 minute candles: cache 1 minute
    "ohlcv_5m":   300,      # 5 minute candles: cache 5 minutes
    "ohlcv_15m":  900,      # 15 minute candles: cache 15 minutes
    "ohlcv_1d":   3600,     # daily candles: cache 1 hour
    "historical": 86400,    # backtesting data: cache 24 hours
    "scanner":    300,      # scanner results: cache 5 minutes
}
# 100 stocks × every 5 min = 100 calls/5min WITHOUT cache
# 100 stocks × every 5 min = ~5 calls/5min WITH cache (only expired ones)
```

---

## Free Alternatives Comparison

| Need | Paid Option | Free Option We Use |
|---|---|---|
| Cache | Redis Cloud | cachetools (memory) or DiskCache |
| Task Queue | Celery + Redis | APScheduler (built-in) |
| Market Data | Bloomberg/Refinitiv | yfinance + nsepython |
| Monitoring | Datadog/New Relic | FastAPI logs + custom /health endpoint |
| Error tracking | Sentry | Python logging to file |
| Cloud DB | RDS PostgreSQL | Local PostgreSQL |
| Cloud hosting | AWS/GCP | Local machine |
| CI/CD | GitHub Actions paid | Not needed yet |

---

## requirements.txt (Money-Optimized)

```
# Core
fastapi==0.111.0
uvicorn[standard]==0.30.0
pydantic==2.7.0

# Database (free)
sqlalchemy[asyncio]==2.0.30
asyncpg==0.29.0          # PostgreSQL async driver
aiosqlite==0.20.0        # SQLite async driver (for testing)
alembic==1.13.0

# Cache (free, all three tiers)
cachetools==5.3.3        # L1: in-memory TTL cache
diskcache==5.6.3         # L2: file-based persistent cache
redis[hiredis]==5.0.6    # L3: optional Redis (disabled by default)

# LLM (pay per use only)
litellm==1.40.0

# Market Data (free)
yfinance==0.2.40
nsepython==2.9           # NSE India data
pandas==2.2.0
numpy==1.26.0

# Scheduling (free, replaces Celery)
apscheduler==3.10.4
pytz==2024.1

# Security (free)
cryptography==42.0.0
python-jose[cryptography]==3.3.0   # JWT

# Utilities (free)
httpx==0.27.0
python-dotenv==1.0.0
```

**No Celery. No Flower. No RabbitMQ. No Redis (unless opted in).**
Single pip install covers everything.

---

## Monthly Cost Estimate

```
Paper Trading Phase (now):
  Infrastructure:  ₹0    (everything local and free)
  LLM API:         ₹40-80/month  ($0.50-1.00 — with caching)
  Total:           ₹40-80/month

Live Trading Phase (Dhan):
  Infrastructure:  ₹0    (Dhan free API)
  LLM API:         ₹80-160/month ($1-2 — more trades to review)
  Brokerage:       ₹20/trade × avg 2 trades/day × 22 days = ₹880/month
  Total:           ₹960-1,040/month on ₹10,000 capital

Scaled Phase (Zerodha, ₹50,000+ capital):
  Kite Connect:    ₹2,000/month
  LLM API:         ₹160-400/month
  Brokerage:       Proportional
  Total:           ₹2,160-2,400/month on ₹50,000+ capital
  API cost %:      4.3% of capital/month → covered by 2 good trading days
```
