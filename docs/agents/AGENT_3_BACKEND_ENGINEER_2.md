# AGENT 3 — BACKEND ENGINEER 2 (Data, Scanner & Scheduler)
## Implementation Guide

**Assigned To**: Claude Instance 3
**Stack**: Python 3.12, FastAPI, yfinance, APScheduler, cachetools, diskcache
**Owns**: backend/data/, backend/core/scheduler.py, backend/core/goal_tracker.py, backend/core/pnl_tracker.py

---

## Mission
Build the data and intelligence infrastructure:
- Market data fetcher (historical + real-time)
- Stock scanner (auto-discovery pre-market)
- Technical indicators calculator
- Scheduler (market open/close events, scans) — APScheduler, NO Celery
- Goal tracker engine (10 Crore progress)
- P&L tracker and daily summary
- Cache layer (memory/diskcache/redis — pluggable, default=memory, FREE)

## Cache Usage
All caching goes through `backend.cache.factory.cache()` — NOT Redis directly.
Default backend: `memory` (cachetools TTLCache, zero infra).
See docs/COST_OPTIMIZATION.md for full cache architecture.

---

## Data Fetcher

### backend/data/fetcher.py
```python
"""
Unified market data fetcher.
Sources: yfinance (free), NSE direct, active broker historical API
"""
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta
from backend.cache.factory import cache
import json

# Cache TTLs (see COST_OPTIMIZATION.md)
CACHE_TTL = {
    "quote":     30,      # 30 sec — current price
    "ohlcv_1m":  60,      # 1 min candles
    "ohlcv_5m":  300,     # 5 min candles
    "ohlcv_15m": 900,     # 15 min candles
    "ohlcv_1d":  3600,    # daily candles
    "historical":86400,   # backtesting data
    "scanner":   300,     # scanner results
}

class MarketDataFetcher:
    """
    Fetches market data from yfinance (FREE).
    All results cached via backend.cache.factory.cache()
    Default cache: cachetools TTLCache (memory, zero infra).
    Switch to diskcache or redis via CACHE_BACKEND env var.
    """

    async def get_ohlcv(self, symbol: str, interval: str = "15m",
                        count: int = 50) -> list[dict]:
        """
        Get OHLCV candles. Tries cache first, then yfinance.
        interval: 1m, 5m, 15m, 1h, 1d
        """
        ttl_key = f"ohlcv_{interval.replace('m','m').replace('h','h').replace('d','d')}"
        ttl = CACHE_TTL.get(ttl_key, 60)
        cache_key = f"ohlcv:{symbol}:{interval}"

        cached = await cache().get(cache_key)
        if cached:
            return json.loads(cached)

        ticker = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
        df = yf.download(ticker, period="5d", interval=interval, progress=False)
        if df.empty:
            return []

        candles = []
        for idx, row in df.tail(count).iterrows():
            candles.append({
                "timestamp": idx.isoformat(),
                "open":   float(row["Open"]),
                "high":   float(row["High"]),
                "low":    float(row["Low"]),
                "close":  float(row["Close"]),
                "volume": int(row["Volume"])
            })

        await cache().set(cache_key, json.dumps(candles), ttl=ttl)
        return candles

    async def get_quote(self, symbol: str) -> dict:
        cache_key = f"quote:{symbol}"
        cached = await cache().get(cache_key)
        if cached:
            return json.loads(cached)

        ticker = yf.Ticker(f"{symbol}.NS")
        info = ticker.fast_info
        quote = {
            "symbol": symbol,
            "price": info.last_price,
            "prev_close": info.previous_close,
            "change_pct": ((info.last_price - info.previous_close) / info.previous_close) * 100,
            "volume": info.three_month_average_volume,
            "market_cap": info.market_cap,
        }
        await cache().set(cache_key, json.dumps(quote), ttl=CACHE_TTL["quote"])
        return quote

    async def get_historical(self, symbol: str, days: int = 365) -> pd.DataFrame:
        """Get daily OHLCV for backtesting"""
        ticker = f"{symbol}.NS"
        end = datetime.now()
        start = end - timedelta(days=days)
        df = yf.download(ticker, start=start, end=end, interval="1d", progress=False)
        return df
```

---

## Stock Scanner

### backend/data/scanner.py
```python
"""
Pre-market stock scanner.
Runs at 9:00 AM daily.
Scans Nifty 100/200 and ranks stocks by multiple criteria.
Returns top 20 candidates for the day.
"""
import yfinance as yf
import pandas as pd
from backend.data.indicators import TechnicalIndicators

NIFTY_100 = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
    "HINDUNILVR", "ITC", "SBIN", "BHARTIARTL", "KOTAKBANK",
    "LT", "AXISBANK", "WIPRO", "ULTRACEMCO", "NESTLEIND",
    "TECHM", "SUNPHARMA", "BAJFINANCE", "TITAN", "MARUTI",
    # ... add full Nifty 100 list
]

class StockScanner:

    async def scan_premarket(self) -> list[dict]:
        """
        Scan all Nifty 100 stocks.
        Score each by: gap%, volume ratio, ATR, trend.
        Return top 20.
        """
        results = []
        for symbol in NIFTY_100:
            try:
                score = await self._score_stock(symbol)
                if score:
                    results.append(score)
            except:
                continue

        # Sort by composite score descending
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:20]

    async def _score_stock(self, symbol: str) -> dict | None:
        ticker = yf.Ticker(f"{symbol}.NS")
        hist = ticker.history(period="10d")
        if hist.empty or len(hist) < 5:
            return None

        prev_close = hist["Close"].iloc[-2]
        today_open = hist["Open"].iloc[-1]
        today_vol  = hist["Volume"].iloc[-1]
        avg_vol_5d = hist["Volume"].iloc[-6:-1].mean()

        gap_pct    = ((today_open - prev_close) / prev_close) * 100
        vol_ratio  = today_vol / avg_vol_5d if avg_vol_5d > 0 else 0

        # ATR (volatility measure — good for ORB)
        atr = TechnicalIndicators.atr(hist, period=14)

        # Score formula
        score = 0
        score += min(abs(gap_pct) * 10, 30)   # gap score (max 30)
        score += min(vol_ratio * 10, 30)        # volume score (max 30)
        score += min(atr * 100, 20)             # ATR score (max 20)
        score += 20 if gap_pct > 0 else 10      # direction bonus

        return {
            "symbol": symbol,
            "gap_pct": round(gap_pct, 2),
            "vol_ratio": round(vol_ratio, 2),
            "atr": round(atr, 2),
            "score": round(score, 2),
            "direction": "long" if gap_pct > 0 else "short"
        }
```

---

## Technical Indicators

### backend/data/indicators.py
```python
import pandas as pd
import numpy as np

class TechnicalIndicators:

    @staticmethod
    def sma(series: pd.Series, period: int) -> pd.Series:
        return series.rolling(window=period).mean()

    @staticmethod
    def ema(series: pd.Series, period: int) -> pd.Series:
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def rsi(series: pd.Series, period: int = 14) -> pd.Series:
        delta = series.diff()
        gain  = delta.clip(lower=0).rolling(period).mean()
        loss  = (-delta.clip(upper=0)).rolling(period).mean()
        rs    = gain / loss
        return 100 - (100 / (1 + rs))

    @staticmethod
    def atr(df: pd.DataFrame, period: int = 14) -> float:
        high, low, close = df["High"], df["Low"], df["Close"]
        tr = pd.concat([
            high - low,
            (high - close.shift()).abs(),
            (low - close.shift()).abs()
        ], axis=1).max(axis=1)
        return tr.rolling(period).mean().iloc[-1]

    @staticmethod
    def vwap(df: pd.DataFrame) -> pd.Series:
        tp = (df["High"] + df["Low"] + df["Close"]) / 3
        return (tp * df["Volume"]).cumsum() / df["Volume"].cumsum()

    @staticmethod
    def bollinger_bands(series: pd.Series, period: int = 20,
                        std_dev: float = 2.0) -> dict:
        sma  = series.rolling(period).mean()
        std  = series.rolling(period).std()
        return {
            "upper": sma + (std * std_dev),
            "middle": sma,
            "lower": sma - (std * std_dev)
        }

    @staticmethod
    def macd(series: pd.Series, fast=12, slow=26, signal=9) -> dict:
        ema_fast   = series.ewm(span=fast, adjust=False).mean()
        ema_slow   = series.ewm(span=slow, adjust=False).mean()
        macd_line  = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        histogram  = macd_line - signal_line
        return {"macd": macd_line, "signal": signal_line, "histogram": histogram}
```

---

## Market Scheduler

### backend/core/scheduler.py
\n
---

## Goal Tracker Engine

### backend/core/goal_tracker.py
\n
---

## Module LLD

| Component | Trigger | Output |
|---|---|---|
| Scanner | 9:00 AM cron | Top 20 stocks list in cache (memory/disk) |
| Strategy scan | Every 5 min | Signals → Order Manager |
| Position monitor | Every 1 min | Exit orders if SL/Target hit |
| EOD close | 3:15 PM | All positions squared off |
| EOD summary | 3:30 PM | Daily P&L in DB, Goal updated |
| Goal tracker | After EOD | Progress, milestones, projection |

## Testing Checklist
- [ ] yfinance returns valid data for NSE symbols
- [ ] Scanner ranks stocks by composite score correctly
- [ ] All indicators calculate correct values vs TradingView
- [ ] Scheduler fires at correct IST times
- [ ] EOD close squares off all positions
- [ ] Goal tracker calculates correct projection
- [ ] Cache (TTLCache/DiskCache) prevents duplicate yfinance API calls
- [ ] CACHE_BACKEND=memory works out of box (zero infra)
- [ ] CACHE_BACKEND=diskcache works with ./cache directory auto-created
- [ ] Paper + live P&L tracked separately in goal updates
