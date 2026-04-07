"""
Stock Scanner — pre-market candidate discovery for the Nifty 100 universe.

scan_premarket() runs at 09:00 IST every trading day and returns the
top-20 stocks ranked by a composite momentum/volatility score (max 100).

Score formula
─────────────
  gap_score       = min(abs(gap_pct) × 10,  30)   → max 30 pts
  vol_score       = min(vol_ratio   × 10,  30)   → max 30 pts
  atr_score       = min(atr         × 100, 20)   → max 20 pts
  direction_bonus = 20 if gap > 0 else 10          → max 20 pts
  total           = gap_score + vol_score + atr_score + direction_bonus
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import pandas as pd  # top-level import — not inside hot-path method

from backend.cache.factory import get_cache
from backend.data.fetcher import MarketDataFetcher
from backend.data.indicators import TechnicalIndicators

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Nifty 100 universe (approx. 100 liquid large-cap NSE stocks)
# ---------------------------------------------------------------------------
NIFTY_100: list[str] = [
    # Index heavyweights
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
    "HINDUNILVR", "ITC", "SBIN", "BHARTIARTL", "KOTAKBANK",
    "LT", "AXISBANK", "WIPRO", "ULTRACEMCO", "NESTLEIND",
    "TECHM", "SUNPHARMA", "BAJFINANCE", "TITAN", "MARUTI",
    # IT / Tech
    "HCLTECH", "LTIM", "MPHASIS", "COFORGE", "PERSISTENT",
    # Financials / Banks / NBFCs
    "INDUSINDBK", "BAJAJFINSV", "HDFCLIFE", "SBILIFE", "ICICIGI",
    "ICICIPRULI", "HDFCAMC", "CHOLAFIN", "MUTHOOTFIN", "ABCAPITAL",
    "BANKBARODA", "CANBK", "PNB", "FEDERALBNK", "AUBANK",
    "BANDHANBNK", "IDFCFIRSTB",
    # Energy / Oil & Gas / Utilities
    "POWERGRID", "NTPC", "ONGC", "COALINDIA", "BPCL",
    "GAIL", "IOC", "BHEL", "RECLTD", "PFC",
    # Metals & Mining
    "JSWSTEEL", "HINDALCO", "TATASTEEL", "VEDL", "NATIONALUM",
    # Auto
    "TATAMOTORS", "EICHERMOT", "HEROMOTOCO", "BAJAJ-AUTO", "M&M",
    # Pharma / Healthcare
    "DRREDDY", "DIVISLAB", "CIPLA", "APOLLOHOSP", "TORNTPHARM",
    "LUPIN", "BIOCON", "ALKEM", "AUROPHARMA",
    # FMCG / Consumer
    "BRITANNIA", "TATACONSUM", "MARICO", "GODREJCP", "DABUR",
    "COLPAL", "PAGEIND", "MCDOWELL-N", "DMART", "TRENT",
    # Cement / Industrials / Infrastructure
    "GRASIM", "ASIANPAINT", "BERGEPAINT", "PIDILITIND", "AMBUJACEM",
    "ACC", "SHREECEM", "SIEMENS", "HAVELLS", "ADANIPORTS",
    # Conglomerates / Others
    "ADANIENT", "BAJAJ-AUTO", "BALKRISIND", "NAUKRI", "ZOMATO",
    "IRCTC", "LICI", "PAYTM", "NYKAA", "DELHIVERY",
    "ABBOTINDIA", "MRF", "ABB", "TATAELXSI",
]

# De-duplicate preserving order
_seen: set[str] = set()
NIFTY_100 = [s for s in NIFTY_100 if not (s in _seen or _seen.add(s))]  # type: ignore[func-returns-value]

# Concurrency limit — avoid hammering yfinance with 100 simultaneous requests
_SCAN_CONCURRENCY = 10

# Cache key / TTL for scan results
_SCAN_CACHE_KEY = "scanner:premarket_candidates"
_SCAN_CACHE_TTL = 60 * 30  # 30 minutes


class StockScanner:
    """
    Ranks Nifty 100 stocks by pre-market momentum score.

    Usage:
        scanner   = StockScanner()
        candidates = await scanner.scan_premarket()
    """

    def __init__(self) -> None:
        self._fetcher = MarketDataFetcher()
        self._cache   = get_cache()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def scan_premarket(self) -> list[dict]:
        """
        Scan the Nifty 100 universe and return top-20 candidates.

        Cached for 30 minutes to avoid repeat scanning within the same
        pre-market window.

        Returns list of dicts:
            symbol, gap_pct, vol_ratio, atr, score, direction
        """
        cached = await self._cache.get(_SCAN_CACHE_KEY)
        if cached is not None:
            logger.info("Scanner: returning cached pre-market results (%d stocks)", len(cached))
            return cached

        logger.info("Scanner: starting pre-market scan of %d stocks…", len(NIFTY_100))
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        tasks = [self._score_symbol(sym, semaphore) for sym in NIFTY_100]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        candidates: list[dict] = []
        for r in results:
            if isinstance(r, dict):
                candidates.append(r)
            elif isinstance(r, Exception):
                logger.debug("Scanner exception (suppressed): %s", r)

        # Sort descending by composite score
        candidates.sort(key=lambda x: x["score"], reverse=True)
        top20 = candidates[:20]

        await self._cache.set(_SCAN_CACHE_KEY, top20, ttl=_SCAN_CACHE_TTL)
        logger.info(
            "Scanner: completed — %d stocks scored, top-20 cached",
            len(candidates),
        )
        return top20

    # ------------------------------------------------------------------
    # Per-symbol scoring
    # ------------------------------------------------------------------

    async def _score_symbol(
        self, symbol: str, semaphore: asyncio.Semaphore
    ) -> Optional[dict]:
        """
        Fetch data and compute the composite score for one symbol.
        Returns None if data is insufficient.
        """
        async with semaphore:
            try:
                return await self._compute_score(symbol)
            except Exception as exc:
                logger.debug("Scanner [%s] error: %s", symbol, exc)
                return None

    async def _compute_score(self, symbol: str) -> Optional[dict]:
        """Core scoring logic for a single symbol."""
        # Fetch quote (current + prev_close) and 20 daily candles for vol/ATR
        quote, candles_1d = await asyncio.gather(
            self._fetcher.get_quote(symbol),
            self._fetcher.get_ohlcv(symbol, "1d", 25),
        )

        # Need at least 2 daily candles and a valid price
        if not candles_1d or len(candles_1d) < 2 or quote["price"] == 0:
            return None

        # ------- Gap % -------------------------------------------------------
        # gap = (current_price - prev_day_close) / prev_day_close * 100
        prev_close = float(candles_1d[-2]["close"])
        current    = quote["price"]
        if prev_close == 0:
            return None
        gap_pct = (current - prev_close) / prev_close * 100

        # ------- Volume ratio ------------------------------------------------
        # vol_ratio = today_volume / 20-day average volume
        today_vol = quote["volume"]
        vols = [c["volume"] for c in candles_1d[:-1] if c["volume"] > 0]
        avg_vol_20 = sum(vols[-20:]) / len(vols[-20:]) if vols else 1
        vol_ratio = today_vol / avg_vol_20 if avg_vol_20 > 0 else 0.0

        # ------- ATR (14-day) ------------------------------------------------
        try:
            import pandas as pd

            df_atr = pd.DataFrame(candles_1d[-20:])
            df_atr.columns = [c.lower() for c in df_atr.columns]
            atr = TechnicalIndicators.atr(df_atr, period=14)
        except Exception:
            atr = 0.0

        # ------- Composite score (max 100) -----------------------------------
        gap_score       = min(abs(gap_pct) * 10, 30)
        vol_score       = min(vol_ratio * 10, 30)
        atr_score       = min(atr * 100, 20)
        direction_bonus = 20 if gap_pct > 0 else 10

        total_score = gap_score + vol_score + atr_score + direction_bonus

        return {
            "symbol":    symbol.upper(),
            "gap_pct":   round(gap_pct, 2),
            "vol_ratio": round(vol_ratio, 2),
            "atr":       round(atr, 4),
            "score":     round(total_score, 2),
            "direction": "up" if gap_pct > 0 else "down",
        }

    # ------------------------------------------------------------------
    # Intraday / signal-based scans
    # ------------------------------------------------------------------

    async def scan_rsi_extremes(
        self,
        symbols: list[str] | None = None,
        oversold_threshold: float = 30.0,
        overbought_threshold: float = 70.0,
        rsi_period: int = 14,
        interval: str = "1d",
        lookback: int = 20,
    ) -> list[dict]:
        """
        Scan for RSI overbought / oversold conditions.

        Args:
            symbols: list of symbols to scan (defaults to Nifty 100)
            oversold_threshold:   RSI below this → oversold (BUY candidate)
            overbought_threshold: RSI above this → overbought (SELL candidate)
            rsi_period:  RSI calculation period (default 14)
            interval:    candle interval for RSI ("1d", "15m", "5m")
            lookback:    number of candles to fetch

        Returns list of dicts:
            symbol, rsi, signal ("oversold"|"overbought"), price, interval
        """
        universe = symbols or NIFTY_100
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        results: list[dict] = []

        async def _check(sym: str) -> None:
            async with semaphore:
                try:
                    candles = await self._fetcher.get_ohlcv(sym, interval, lookback + 5)
                    if not candles or len(candles) < rsi_period:
                        return
                    closes = pd.Series([c["close"] for c in candles])
                    rsi_series = TechnicalIndicators.rsi(closes, period=rsi_period)
                    rsi_val = float(rsi_series.iloc[-1])
                    price = candles[-1]["close"]

                    if rsi_val <= oversold_threshold:
                        results.append({
                            "symbol": sym.upper(), "rsi": round(rsi_val, 2),
                            "signal": "oversold", "price": price, "interval": interval,
                        })
                    elif rsi_val >= overbought_threshold:
                        results.append({
                            "symbol": sym.upper(), "rsi": round(rsi_val, 2),
                            "signal": "overbought", "price": price, "interval": interval,
                        })
                except Exception as exc:
                    logger.debug("scan_rsi_extremes [%s]: %s", sym, exc)

        await asyncio.gather(*[_check(s) for s in universe], return_exceptions=True)
        return sorted(results, key=lambda x: abs(x["rsi"] - 50), reverse=True)

    async def scan_macd_crossover(
        self,
        symbols: list[str] | None = None,
        fast: int = 12,
        slow: int = 26,
        signal_period: int = 9,
        interval: str = "1d",
        lookback: int = 40,
    ) -> list[dict]:
        """
        Scan for fresh MACD line / signal line crossovers.

        A crossover is "fresh" when the cross happened within the last 2 bars.

        Returns list of dicts:
            symbol, signal ("bullish_cross"|"bearish_cross"),
            macd, signal_line, histogram, price, interval
        """
        universe = symbols or NIFTY_100
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        results: list[dict] = []

        async def _check(sym: str) -> None:
            async with semaphore:
                try:
                    candles = await self._fetcher.get_ohlcv(sym, interval, lookback + 5)
                    if not candles or len(candles) < slow + signal_period:
                        return
                    closes = pd.Series([c["close"] for c in candles])
                    macd_data = TechnicalIndicators.macd(closes, fast=fast, slow=slow, signal=signal_period)

                    macd_line = macd_data["macd"]
                    sig_line  = macd_data["signal"]

                    # Check for crossover in the last 2 bars
                    if len(macd_line) < 3:
                        return

                    prev_diff = float(macd_line.iloc[-2] - sig_line.iloc[-2])
                    curr_diff = float(macd_line.iloc[-1] - sig_line.iloc[-1])
                    price = candles[-1]["close"]

                    if prev_diff < 0 < curr_diff:
                        results.append({
                            "symbol":      sym.upper(),
                            "signal":      "bullish_cross",
                            "macd":        round(float(macd_line.iloc[-1]), 4),
                            "signal_line": round(float(sig_line.iloc[-1]), 4),
                            "histogram":   round(curr_diff, 4),
                            "price":       price,
                            "interval":    interval,
                        })
                    elif prev_diff > 0 > curr_diff:
                        results.append({
                            "symbol":      sym.upper(),
                            "signal":      "bearish_cross",
                            "macd":        round(float(macd_line.iloc[-1]), 4),
                            "signal_line": round(float(sig_line.iloc[-1]), 4),
                            "histogram":   round(curr_diff, 4),
                            "price":       price,
                            "interval":    interval,
                        })
                except Exception as exc:
                    logger.debug("scan_macd_crossover [%s]: %s", sym, exc)

        await asyncio.gather(*[_check(s) for s in universe], return_exceptions=True)
        return sorted(results, key=lambda x: abs(x["histogram"]), reverse=True)

    async def scan_52week_breakout(
        self,
        symbols: list[str] | None = None,
        buffer_pct: float = 0.5,
    ) -> list[dict]:
        """
        Scan for stocks trading near / breaking 52-week highs or lows.

        Args:
            symbols:    list of symbols (defaults to Nifty 100)
            buffer_pct: % within the 52-week extreme to flag (default 0.5%)

        Returns list of dicts:
            symbol, signal ("near_52w_high"|"near_52w_low"|"at_52w_high"|"at_52w_low"),
            price, high_52w, low_52w, pct_from_high, pct_from_low
        """
        universe = symbols or NIFTY_100
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        results: list[dict] = []

        async def _check(sym: str) -> None:
            async with semaphore:
                try:
                    candles = await self._fetcher.get_ohlcv(sym, "1d", 260)
                    quote   = await self._fetcher.get_quote(sym)
                    if not candles or len(candles) < 10 or quote["price"] == 0:
                        return

                    highs = [c["high"] for c in candles[:-1]]
                    lows  = [c["low"]  for c in candles[:-1]]
                    high_52w = max(highs) if highs else 0
                    low_52w  = min(lows)  if lows  else 0
                    price    = quote["price"]

                    if high_52w == 0 or low_52w == 0:
                        return

                    pct_from_high = round((price - high_52w) / high_52w * 100, 2)
                    pct_from_low  = round((price - low_52w)  / low_52w  * 100, 2)

                    if pct_from_high >= 0:
                        signal = "at_52w_high"
                    elif pct_from_high >= -buffer_pct:
                        signal = "near_52w_high"
                    elif pct_from_low <= 0:
                        signal = "at_52w_low"
                    elif pct_from_low <= buffer_pct:
                        signal = "near_52w_low"
                    else:
                        return

                    results.append({
                        "symbol":        sym.upper(),
                        "signal":        signal,
                        "price":         price,
                        "high_52w":      round(high_52w, 2),
                        "low_52w":       round(low_52w, 2),
                        "pct_from_high": pct_from_high,
                        "pct_from_low":  pct_from_low,
                    })
                except Exception as exc:
                    logger.debug("scan_52week_breakout [%s]: %s", sym, exc)

        await asyncio.gather(*[_check(s) for s in universe], return_exceptions=True)
        # Sort: at_52w_high first, then near_52w_high, then near_52w_low, at_52w_low
        order = {"at_52w_high": 0, "near_52w_high": 1, "near_52w_low": 2, "at_52w_low": 3}
        return sorted(results, key=lambda x: order.get(x["signal"], 9))

    async def scan_volume_spike(
        self,
        symbols: list[str] | None = None,
        spike_multiplier: float = 3.0,
        avg_period: int = 20,
    ) -> list[dict]:
        """
        Scan for intraday volume spikes relative to the N-day average.

        Args:
            symbols:          list of symbols (defaults to Nifty 100)
            spike_multiplier: flag when today's volume ≥ this × avg_volume
            avg_period:       number of days for avg volume baseline

        Returns list of dicts sorted by vol_ratio desc:
            symbol, volume, avg_volume, vol_ratio, price, change_pct
        """
        universe = symbols or NIFTY_100
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        results: list[dict] = []

        async def _check(sym: str) -> None:
            async with semaphore:
                try:
                    quote, candles = await asyncio.gather(
                        self._fetcher.get_quote(sym),
                        self._fetcher.get_ohlcv(sym, "1d", avg_period + 2),
                    )
                    if not candles or len(candles) < 3 or quote["price"] == 0:
                        return

                    today_vol = quote["volume"]
                    vols = [c["volume"] for c in candles[:-1] if c["volume"] > 0]
                    avg_vol = sum(vols[-avg_period:]) / len(vols[-avg_period:]) if vols else 0

                    if avg_vol <= 0:
                        return
                    vol_ratio = today_vol / avg_vol
                    if vol_ratio >= spike_multiplier:
                        results.append({
                            "symbol":     sym.upper(),
                            "volume":     today_vol,
                            "avg_volume": round(avg_vol, 0),
                            "vol_ratio":  round(vol_ratio, 2),
                            "price":      quote["price"],
                            "change_pct": quote["change_pct"],
                        })
                except Exception as exc:
                    logger.debug("scan_volume_spike [%s]: %s", sym, exc)

        await asyncio.gather(*[_check(s) for s in universe], return_exceptions=True)
        return sorted(results, key=lambda x: x["vol_ratio"], reverse=True)

    async def scan_ma_crossover(
        self,
        symbols: list[str] | None = None,
        fast_period: int = 50,
        slow_period: int = 200,
        interval: str = "1d",
        lookback: int = 220,
    ) -> list[dict]:
        """
        Scan for Golden Cross / Death Cross — fast MA crossing slow MA.

        A crossover is flagged when it occurs within the last 3 bars.

        Args:
            symbols:     list of symbols (defaults to Nifty 100)
            fast_period: short MA period (default 50)
            slow_period: long  MA period (default 200)
            interval:    candle interval (default "1d")
            lookback:    number of candles to fetch (must be > slow_period)

        Returns list of dicts:
            symbol, signal ("golden_cross"|"death_cross"),
            fast_ma, slow_ma, price, interval
        """
        universe = symbols or NIFTY_100
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        results: list[dict] = []

        async def _check(sym: str) -> None:
            async with semaphore:
                try:
                    candles = await self._fetcher.get_ohlcv(sym, interval, lookback)
                    if not candles or len(candles) < slow_period + 3:
                        return

                    closes = pd.Series([c["close"] for c in candles])
                    fast_ma = TechnicalIndicators.sma(closes, fast_period)
                    slow_ma = TechnicalIndicators.sma(closes, slow_period)

                    # Check last 3 bars for a crossover
                    for lag in (1, 2, 3):
                        if len(fast_ma) < lag + 2:
                            break
                        prev_fast = float(fast_ma.iloc[-(lag + 1)])
                        prev_slow = float(slow_ma.iloc[-(lag + 1)])
                        curr_fast = float(fast_ma.iloc[-lag])
                        curr_slow = float(slow_ma.iloc[-lag])

                        if prev_fast < prev_slow and curr_fast >= curr_slow:
                            results.append({
                                "symbol":   sym.upper(),
                                "signal":   "golden_cross",
                                "fast_ma":  round(float(fast_ma.iloc[-1]), 2),
                                "slow_ma":  round(float(slow_ma.iloc[-1]), 2),
                                "price":    candles[-1]["close"],
                                "interval": interval,
                                "bars_ago": lag,
                            })
                            break
                        elif prev_fast > prev_slow and curr_fast <= curr_slow:
                            results.append({
                                "symbol":   sym.upper(),
                                "signal":   "death_cross",
                                "fast_ma":  round(float(fast_ma.iloc[-1]), 2),
                                "slow_ma":  round(float(slow_ma.iloc[-1]), 2),
                                "price":    candles[-1]["close"],
                                "interval": interval,
                                "bars_ago": lag,
                            })
                            break

                except Exception as exc:
                    logger.debug("scan_ma_crossover [%s]: %s", sym, exc)

        await asyncio.gather(*[_check(s) for s in universe], return_exceptions=True)
        return sorted(results, key=lambda x: x["bars_ago"])

    async def scan_supertrend_flip(
        self,
        symbols: list[str] | None = None,
        period: int = 7,
        multiplier: float = 3.0,
        interval: str = "1d",
        lookback: int = 60,
        max_bars_ago: int = 3,
    ) -> list[dict]:
        """
        Scan for recent Supertrend direction flips.

        A flip is "fresh" when it occurred within the last `max_bars_ago` bars.

        Returns list of dicts:
            symbol, signal ("bullish_flip"|"bearish_flip"),
            supertrend, price, interval, bars_ago
        """
        universe = symbols or NIFTY_100
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        results: list[dict] = []

        async def _check(sym: str) -> None:
            async with semaphore:
                try:
                    candles = await self._fetcher.get_ohlcv(sym, interval, lookback)
                    if not candles or len(candles) < period + 5:
                        return

                    df = pd.DataFrame(candles)
                    df.columns = [c.lower() for c in df.columns]
                    st_data = TechnicalIndicators.supertrend(df, period=period, multiplier=multiplier)

                    direction = st_data["direction"]
                    supertrend = st_data["supertrend"]

                    for lag in range(1, max_bars_ago + 1):
                        if len(direction) < lag + 2:
                            break
                        prev_dir = int(direction.iloc[-(lag + 1)])
                        curr_dir = int(direction.iloc[-lag])

                        if prev_dir != curr_dir:
                            signal = "bullish_flip" if curr_dir == 1 else "bearish_flip"
                            results.append({
                                "symbol":     sym.upper(),
                                "signal":     signal,
                                "supertrend": round(float(supertrend.iloc[-1]), 2),
                                "price":      candles[-1]["close"],
                                "interval":   interval,
                                "bars_ago":   lag,
                            })
                            break

                except Exception as exc:
                    logger.debug("scan_supertrend_flip [%s]: %s", sym, exc)

        await asyncio.gather(*[_check(s) for s in universe], return_exceptions=True)
        return sorted(results, key=lambda x: x["bars_ago"])

    async def scan_watchlist(self, symbols: list[str]) -> list[dict]:
        """
        Run the pre-market composite score on a custom symbol list.

        Identical scoring to scan_premarket() but skips the cache so callers
        always get fresh results for their watchlist.

        Returns list of dicts (same schema as scan_premarket), sorted by score desc.
        """
        semaphore = asyncio.Semaphore(_SCAN_CONCURRENCY)
        tasks = [self._score_symbol(sym, semaphore) for sym in symbols]
        raw   = await asyncio.gather(*tasks, return_exceptions=True)
        results = [r for r in raw if isinstance(r, dict)]
        return sorted(results, key=lambda x: x["score"], reverse=True)
