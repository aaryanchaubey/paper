"""
Market Data Fetcher — yfinance wrapper with pluggable cache.

All yfinance calls (synchronous) are offloaded to a thread via
asyncio.to_thread so they don't block the event loop.

Cache keys are namespaced by data type and symbol; TTLs follow the spec:
  quote      → 30 s
  ohlcv_1m   → 60 s
  ohlcv_5m   → 300 s
  ohlcv_15m  → 900 s
  ohlcv_1h   → 1 800 s   (not explicitly listed but reasonable)
  ohlcv_1d   → 3 600 s
  historical → 3 600 s
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import pandas as pd
import yfinance as yf

from backend.cache.factory import get_cache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# TTL per interval (seconds)
_OHLCV_TTL: dict[str, int] = {
    "1m":  60,
    "3m":  180,
    "5m":  300,
    "10m": 600,
    "15m": 900,
    "30m": 1_800,
    "1h":  1_800,
    "1d":  3_600,
    "1wk": 3_600,
}

# yfinance interval strings (some differ from our canonical names)
_YF_INTERVAL: dict[str, str] = {
    "1m":  "1m",
    "3m":  "5m",   # yfinance has no 3m; use 5m and resample down at call-time
    "5m":  "5m",
    "10m": "15m",  # yfinance has no 10m; use 15m and resample
    "15m": "15m",
    "30m": "30m",
    "1h":  "60m",
    "1d":  "1d",
    "1wk": "1wk",
}

# yfinance 'period' param for each interval (enough history to satisfy count)
_INTERVAL_PERIOD: dict[str, str] = {
    "1m":  "7d",     # max 7 days for 1-min data
    "3m":  "60d",
    "5m":  "60d",
    "10m": "60d",
    "15m": "60d",
    "30m": "60d",
    "1h":  "730d",
    "1d":  "max",
    "1wk": "max",
}

QUOTE_TTL = 30      # seconds
HISTORICAL_TTL = 3_600


def _nse(symbol: str) -> str:
    """Auto-append .NS suffix for bare NSE ticker symbols."""
    return _ticker_suffix(symbol, "NSE")


# Phase 10: Multi-exchange yfinance suffix mapping
_EXCHANGE_SUFFIX: dict[str, str] = {
    "NSE": ".NS",
    "BSE": ".BO",
    "NFO": ".NS",
    "MCX": ".NS",
    "INDEX": "",
}


def _ticker_suffix(symbol: str, exchange: str = "NSE") -> str:
    """Convert symbol + exchange to yfinance ticker. Phase 10 multi-exchange."""
    symbol = symbol.upper().strip()
    if "." in symbol or symbol.startswith("^"):
        return symbol
    suffix = _EXCHANGE_SUFFIX.get(exchange.upper(), ".NS")
    return f"{symbol}{suffix}"


BROKER_QUOTE_TTL = 5  # 5s for live broker data (vs 30s for yfinance)


class MarketDataFetcher:
    """
    Async market data fetcher — broker-first with yfinance fallback.

    Tries native broker API (Dhan/Zerodha/Shoonya) for sub-second quotes.
    Falls back to yfinance when no live broker is connected (paper mode,
    pre-market, weekends).

    Usage:
        fetcher = MarketDataFetcher()
        candles = await fetcher.get_ohlcv("RELIANCE", "5m", 100)
        quote   = await fetcher.get_quote("TCS")
        df      = await fetcher.get_historical("INFY", 365)
    """

    def __init__(self) -> None:
        self._cache = get_cache()
        self._broker_provider = None  # lazy init

    def _get_broker_provider(self):
        if self._broker_provider is None:
            try:
                from backend.data.broker_data_provider import BrokerDataProvider
                self._broker_provider = BrokerDataProvider()
            except Exception:
                pass
        return self._broker_provider

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_ohlcv(
        self,
        symbol: str,
        interval: str,
        count: int,
    ) -> list[dict]:
        """
        Return the last `count` OHLCV candles for `symbol` at `interval`.

        Each dict has keys: datetime, open, high, low, close, volume.
        """
        ticker = _nse(symbol)
        cache_key = f"ohlcv:{ticker}:{interval}"
        ttl = _OHLCV_TTL.get(interval, 300)

        cached = await self._cache.get(cache_key)
        if cached is not None:
            logger.debug("Cache HIT  %s", cache_key)
            return cached[-count:] if len(cached) > count else cached

        logger.debug("Cache MISS %s — fetching from yfinance", cache_key)
        period   = _INTERVAL_PERIOD.get(interval, "60d")
        yf_itvl  = _YF_INTERVAL.get(interval, interval)

        try:
            df = await asyncio.to_thread(
                self._fetch_ohlcv_sync, ticker, yf_itvl, period
            )
        except Exception as exc:
            logger.error("yfinance OHLCV error [%s %s]: %s", ticker, interval, exc)
            return []

        if df is None or df.empty:
            return []

        rows = self._df_to_candles(df)
        await self._cache.set(cache_key, rows, ttl=ttl)
        return rows[-count:] if len(rows) > count else rows

    async def get_quote(self, symbol: str) -> dict:
        """
        Return the current market quote for `symbol`.

        Tries native broker API first (5s TTL), falls back to yfinance (30s TTL).
        Keys: symbol, price, prev_close, change_pct, volume, market_cap, source.
        """
        ticker = _nse(symbol)
        cache_key = f"quote:{ticker}"

        cached = await self._cache.get(cache_key)
        if cached is not None:
            logger.debug("Cache HIT  %s", cache_key)
            return cached

        # TRY BROKER FIRST (Phase 2)
        provider = self._get_broker_provider()
        if provider:
            adapter = provider.get_adapter()
            if adapter is not None:
                try:
                    broker_quote = await adapter.get_full_quote(symbol)
                    if broker_quote and broker_quote.get("ltp", 0) > 0:
                        data = self._normalize_broker_quote(symbol, broker_quote)
                        await self._cache.set(cache_key, data, ttl=BROKER_QUOTE_TTL)
                        return data
                except Exception as exc:
                    logger.debug("Broker quote failed for %s, falling back: %s", symbol, exc)

        # FALLBACK: yfinance
        logger.debug("Cache MISS %s — fetching from yfinance", cache_key)
        try:
            data = await asyncio.to_thread(self._fetch_quote_sync, ticker)
            data["source"] = "yfinance"
        except Exception as exc:
            logger.error("yfinance quote error [%s]: %s", ticker, exc)
            return self._empty_quote(symbol)

        await self._cache.set(cache_key, data, ttl=QUOTE_TTL)
        return data

    async def get_quotes_batch(
        self,
        symbols: list[str],
        concurrency: int = 10,
    ) -> dict[str, dict]:
        """
        Fetch current quotes for multiple symbols concurrently.

        Returns a dict mapping symbol → quote dict (same schema as get_quote).
        Symbols that fail are omitted from the result.

        Args:
            symbols:     list of NSE ticker symbols (without .NS suffix)
            concurrency: max simultaneous yfinance requests (default 10)
        """
        sem = asyncio.Semaphore(concurrency)
        results: dict[str, dict] = {}

        async def _fetch_one(sym: str) -> None:
            async with sem:
                try:
                    q = await self.get_quote(sym)
                    if q["price"] > 0:
                        results[sym.upper()] = q
                except Exception as exc:
                    logger.debug("get_quotes_batch [%s]: %s", sym, exc)

        await asyncio.gather(*[_fetch_one(s) for s in symbols], return_exceptions=True)
        return results

    async def get_index_quote(self, ticker: str) -> dict:
        """
        Return the current quote for a market index.

        Use the full yfinance ticker directly (no .NS suffix added):
            ^NSEI       — Nifty 50
            ^NSEBANK    — Bank Nifty
            ^CNXIT      — Nifty IT
            ^CNXPHARMA  — Nifty Pharma

        Returns the same schema as get_quote():
            symbol, price, prev_close, change, change_pct, volume, market_cap,
            high_52w, low_52w
        """
        cache_key = f"index_quote:{ticker}"

        cached = await self._cache.get(cache_key)
        if cached is not None:
            logger.debug("Cache HIT  %s", cache_key)
            return cached

        logger.debug("Cache MISS %s — fetching from yfinance", cache_key)
        try:
            data = await asyncio.to_thread(self._fetch_quote_sync, ticker)
        except Exception as exc:
            logger.error("yfinance index quote error [%s]: %s", ticker, exc)
            return self._empty_quote(ticker)

        # Override symbol field to use the original ticker
        data["symbol"] = ticker
        await self._cache.set(cache_key, data, ttl=QUOTE_TTL)
        return data

    async def get_index_quotes_batch(
        self,
        tickers: list[str] | None = None,
    ) -> dict[str, dict]:
        """
        Fetch current quotes for major NSE index tickers concurrently.

        Default tickers: ^NSEI, ^NSEBANK, ^CNXIT, ^CNXPHARMA

        Returns a dict mapping ticker → quote dict.
        """
        _DEFAULT_INDICES = ["^NSEI", "^NSEBANK", "^CNXIT", "^CNXPHARMA"]
        targets = tickers or _DEFAULT_INDICES

        results: dict[str, dict] = {}

        async def _fetch_one(t: str) -> None:
            try:
                q = await self.get_index_quote(t)
                results[t] = q
            except Exception as exc:
                logger.debug("get_index_quotes_batch [%s]: %s", t, exc)

        await asyncio.gather(*[_fetch_one(t) for t in targets], return_exceptions=True)
        return results

    async def get_historical(
        self,
        symbol: str,
        days: int = 365,
    ) -> pd.DataFrame:
        """
        Return daily OHLCV DataFrame for the past `days` trading days.

        Useful for backtesting and indicator warm-up.
        Returns an empty DataFrame on failure.
        """
        ticker = _nse(symbol)
        cache_key = f"historical:{ticker}:{days}"

        cached = await self._cache.get(cache_key)
        if cached is not None:
            logger.debug("Cache HIT  %s", cache_key)
            return cached

        logger.debug("Cache MISS %s — fetching from yfinance", cache_key)
        try:
            df = await asyncio.to_thread(
                self._fetch_ohlcv_sync, ticker, "1d", f"{days}d"
            )
        except Exception as exc:
            logger.error("yfinance historical error [%s]: %s", ticker, exc)
            return pd.DataFrame()

        if df is None or df.empty:
            return pd.DataFrame()

        await self._cache.set(cache_key, df, ttl=HISTORICAL_TTL)
        return df

    # ------------------------------------------------------------------
    # Synchronous helpers (run in thread pool via asyncio.to_thread)
    # ------------------------------------------------------------------

    @staticmethod
    def _fetch_ohlcv_sync(
        ticker: str,
        interval: str,
        period: str,
    ) -> Optional[pd.DataFrame]:
        """
        Download OHLCV data synchronously.  Called from a worker thread.
        """
        t = yf.Ticker(ticker)
        df = t.history(period=period, interval=interval, auto_adjust=True)
        if df is None or df.empty:
            return None
        # Normalise index to UTC-aware datetimes
        if df.index.tz is None:
            df.index = df.index.tz_localize("UTC")
        else:
            df.index = df.index.tz_convert("UTC")
        return df

    @staticmethod
    def _fetch_quote_sync(ticker: str) -> dict:
        """
        Fetch the current quote synchronously.  Called from a worker thread.

        Uses fast_info first (low-latency); falls back to history(1d) for
        exchanges where fast_info is unreliable.
        """
        t = yf.Ticker(ticker)
        symbol_clean = ticker.replace(".NS", "")

        high_52w = low_52w = 0.0
        try:
            fi = t.fast_info
            price    = float(fi.last_price or 0)
            prev     = float(fi.previous_close or 0)
            vol      = int(fi.three_month_average_volume or 0)
            mcap     = float(fi.market_cap or 0)
            high_52w = float(fi.year_high or 0)
            low_52w  = float(fi.year_low  or 0)
        except Exception:
            price, prev, vol, mcap = 0.0, 0.0, 0, 0.0

        # Fallback: pull last two daily bars if fast_info gave zeros
        if price == 0:
            try:
                hist = t.history(period="2d", interval="1d", auto_adjust=True)
                if not hist.empty:
                    price = float(hist["Close"].iloc[-1])
                    prev  = float(hist["Close"].iloc[-2]) if len(hist) >= 2 else price
                    vol   = int(hist["Volume"].iloc[-1])
            except Exception:
                pass

        # Fallback for 52-week range if fast_info didn't provide it
        if high_52w == 0 or low_52w == 0:
            try:
                hist_1y = t.history(period="1y", interval="1d", auto_adjust=True)
                if not hist_1y.empty:
                    high_52w = float(hist_1y["High"].max())
                    low_52w  = float(hist_1y["Low"].min())
            except Exception:
                pass

        change     = price - prev
        change_pct = (change / prev * 100) if prev > 0 else 0.0

        return {
            "symbol":     symbol_clean,
            "price":      round(price, 2),
            "prev_close": round(prev, 2),
            "change":     round(change, 2),
            "change_pct": round(change_pct, 2),
            "volume":     vol,
            "market_cap": mcap,
            "high_52w":   round(high_52w, 2),
            "low_52w":    round(low_52w, 2),
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _df_to_candles(df: pd.DataFrame) -> list[dict]:
        """Convert a yfinance DataFrame to a list of plain dicts."""
        candles: list[dict] = []
        for ts, row in df.iterrows():
            candles.append(
                {
                    "datetime": ts.isoformat(),
                    "open":     round(float(row.get("Open",  row.get("open",  0))), 4),
                    "high":     round(float(row.get("High",  row.get("high",  0))), 4),
                    "low":      round(float(row.get("Low",   row.get("low",   0))), 4),
                    "close":    round(float(row.get("Close", row.get("close", 0))), 4),
                    "volume":   int(row.get("Volume", row.get("volume", 0))),
                }
            )
        return candles

    @staticmethod
    def _normalize_broker_quote(symbol: str, raw: dict) -> dict:
        """Normalize broker-native quote to the standard schema."""
        ltp = round(float(raw.get("ltp", raw.get("last_price", 0))), 2)
        prev = round(float(raw.get("prev_close", raw.get("close", 0))), 2)
        change = round(float(raw.get("change", ltp - prev if prev > 0 else 0)), 2)
        change_pct = round(float(raw.get("change_pct", (change / prev * 100) if prev > 0 else 0)), 2)
        return {
            "symbol": symbol.upper().replace(".NS", ""),
            "price": ltp,
            "prev_close": prev,
            "change": change,
            "change_pct": change_pct,
            "volume": int(raw.get("volume", raw.get("v", 0))),
            "market_cap": 0.0,
            "high_52w": round(float(raw.get("high_52w", 0)), 2),
            "low_52w": round(float(raw.get("low_52w", 0)), 2),
            "oi": int(raw.get("oi", raw.get("open_interest", 0))),
            "source": raw.get("source", "broker"),
        }

    @staticmethod
    def _empty_quote(symbol: str) -> dict:
        return {
            "symbol":     symbol.upper(),
            "price":      0.0,
            "prev_close": 0.0,
            "change":     0.0,
            "change_pct": 0.0,
            "volume":     0,
            "market_cap": 0.0,
            "high_52w":   0.0,
            "low_52w":    0.0,
            "source":     "none",
        }
