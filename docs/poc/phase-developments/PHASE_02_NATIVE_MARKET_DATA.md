# Phase 2 — Native Broker Market Data (Replace yfinance Dependency)

> **Assigned To:** Agent 2
> **Priority:** Critical
> **Dependencies:** None (can start immediately)
> **Sprint:** 1

---

## Objective

Replace the yfinance-only market data layer with native broker API calls as the primary data source. Keep yfinance as fallback for when no live broker is connected (paper mode, pre-market, weekends). This gives sub-second quotes instead of yfinance's 30s+ stale data and proper intraday data with OI for F&O.

---

## Current State

### File: `backend/data/fetcher.py` (405 lines)
- `MarketDataFetcher` class backed 100% by yfinance
- Methods: `get_ohlcv`, `get_quote`, `get_quotes_batch`, `get_index_quote`, `get_index_quotes_batch`, `get_historical`
- All yfinance calls offloaded to `asyncio.to_thread`
- Cache layer via `backend.cache.factory.get_cache()` with TTLs per interval

### Broker APIs Available But Not Used:
| Broker | Quote API | Historical API | Batch Capacity |
|--------|----------|---------------|----------------|
| **Dhan** | `POST /v2/marketfeed/ltp` (1000 instruments), `/ohlc`, `/quote` | `POST /charts/historical` (daily), `/charts/intraday` (1/5/15/25/60 min) | 1000 per request |
| **Zerodha** | `GET /quote/ltp` (1000), `/quote/ohlc` (1000), `/quote` (500) | `GET /instruments/historical/:token/:interval` | 500-1000 per request |
| **Shoonya** | `api.get_quotes(exchange, token)` | `api.get_time_price_series(...)`, `api.get_daily_price_series(...)` | 1 per request |

---

## Architecture

```
                         ┌─────────────────────────┐
                         │   MarketDataFetcher      │  ← Public API (unchanged)
                         │   get_ohlcv()            │
                         │   get_quote()            │
                         │   get_quotes_batch()     │
                         └──────────┬──────────────┘
                                    │
                         ┌──────────▼──────────────┐
                         │   BrokerDataProvider     │  ← NEW routing layer
                         │   _try_broker_first()    │
                         │   _fallback_yfinance()   │
                         └──────────┬──────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    │               │               │
             ┌──────▼──────┐ ┌─────▼──────┐ ┌──────▼──────┐
             │ Dhan Data   │ │ Kite Data  │ │ Shoonya Data│
             │ Adapter     │ │ Adapter    │ │ Adapter     │
             └─────────────┘ └────────────┘ └─────────────┘
```

---

## Files to Create/Modify (6)

### 1. NEW `backend/data/broker_data_provider.py`

This is the routing layer that tries the active broker first, falls back to yfinance.

```python
"""
Broker-native market data provider.

Routes data requests to the active broker's API first, falls back to yfinance
if no broker is connected or the broker call fails.
"""
from __future__ import annotations
import logging
from typing import Optional
from backend.brokers.factory import get_active_brokers

logger = logging.getLogger(__name__)


class BrokerDataProvider:
    """
    Wraps broker-specific data adapters. Provides a uniform interface
    that MarketDataFetcher calls before falling back to yfinance.
    """

    def __init__(self):
        self._adapters: dict[str, BrokerDataAdapter] = {}

    def get_adapter(self) -> Optional['BrokerDataAdapter']:
        """Return the data adapter for the currently active live broker, or None."""
        brokers = get_active_brokers()
        live = brokers.get("live")
        if live is None:
            return None

        broker_name = live.get_capabilities().name
        if broker_name not in self._adapters:
            self._adapters[broker_name] = _create_adapter(broker_name, live)
        return self._adapters.get(broker_name)


class BrokerDataAdapter:
    """Abstract interface for broker-specific data methods."""

    async def get_ltp(self, symbol: str) -> Optional[float]:
        raise NotImplementedError

    async def get_ltp_batch(self, symbols: list[str]) -> dict[str, float]:
        raise NotImplementedError

    async def get_ohlc(self, symbol: str) -> Optional[dict]:
        raise NotImplementedError

    async def get_full_quote(self, symbol: str) -> Optional[dict]:
        """Full quote with market depth, OI, volume."""
        raise NotImplementedError

    async def get_historical_daily(
        self, security_id: str, from_date: str, to_date: str
    ) -> list[dict]:
        raise NotImplementedError

    async def get_historical_intraday(
        self, security_id: str, interval: int, from_date: str, to_date: str
    ) -> list[dict]:
        raise NotImplementedError

    async def get_instruments(self) -> list[dict]:
        """Return all tradeable instruments (for symbol lookup)."""
        raise NotImplementedError


def _create_adapter(name: str, broker) -> BrokerDataAdapter:
    if name == "dhan":
        from backend.data.adapters.dhan_data import DhanDataAdapter
        return DhanDataAdapter(broker)
    elif name == "zerodha":
        from backend.data.adapters.zerodha_data import ZerodhaDataAdapter
        return ZerodhaDataAdapter(broker)
    elif name == "shoonya":
        from backend.data.adapters.shoonya_data import ShoonyaDataAdapter
        return ShoonyaDataAdapter(broker)
    return BrokerDataAdapter()  # no-op fallback
```

---

### 2. NEW `backend/data/adapters/dhan_data.py`

**Implements `BrokerDataAdapter` using Dhan v2 REST API.**

| Method | Dhan SDK / HTTP Call | Notes |
|--------|---------------------|-------|
| `get_ltp` | `POST /v2/marketfeed/ltp` with `{"NSE_EQ": [security_id]}` | Returns last traded price |
| `get_ltp_batch` | `POST /v2/marketfeed/ltp` with up to 1000 instruments | Single request, very efficient |
| `get_ohlc` | `POST /v2/marketfeed/ohlc` | Returns open, high, low, close + LTP |
| `get_full_quote` | `POST /v2/marketfeed/quote` | Returns depth, OHLC, OI, volume |
| `get_historical_daily` | `POST /charts/historical` | securityId, exchangeSegment, instrument, fromDate, toDate |
| `get_historical_intraday` | `POST /charts/intraday` | intervals: 1, 5, 15, 25, 60 minutes. Max 90 days per request |
| `get_instruments` | Dhan provides CSV instrument master via download URL | Cache locally, refresh daily |

**Key Dhan specifics:**
- Dhan uses `securityId` (numeric string) not trading symbols. You need the instrument CSV to map `RELIANCE` → `2885`.
- All market feed endpoints are POST with JSON body, not GET.
- Rate limit: 1 request/second for market feed.
- Historical intraday: max 90 days per request.

**Instrument mapping:**
```python
class DhanDataAdapter(BrokerDataAdapter):
    def __init__(self, broker):
        self._broker = broker
        self._client = broker._get_client()
        self._instrument_map: dict[str, str] = {}  # symbol -> security_id

    async def _ensure_instruments(self):
        """Load instrument master if not cached."""
        if not self._instrument_map:
            # Dhan SDK: client.fetch_security_list() or download CSV
            # Cache for 24 hours
            pass

    def _resolve_security_id(self, symbol: str) -> str:
        """Map trading symbol to Dhan security ID."""
        return self._instrument_map.get(symbol.upper(), symbol)
```

---

### 3. NEW `backend/data/adapters/zerodha_data.py`

**Implements `BrokerDataAdapter` using Kite Connect v3.**

| Method | Kite SDK Call | Notes |
|--------|-------------|-------|
| `get_ltp` | `kite.ltp(["NSE:RELIANCE"])` | Returns `{instrument: {last_price}}` |
| `get_ltp_batch` | `kite.ltp(["NSE:SYM1", "NSE:SYM2", ...])` | Up to 1000 instruments |
| `get_ohlc` | `kite.ohlc(["NSE:RELIANCE"])` | Returns OHLC + LTP |
| `get_full_quote` | `kite.quote(["NSE:RELIANCE"])` | Full depth, OI, volume. Max 500 instruments |
| `get_historical_daily` | `kite.historical_data(instrument_token, from_date, to_date, "day")` | Uses instrument token (numeric) |
| `get_historical_intraday` | `kite.historical_data(token, from, to, interval)` | Intervals: minute, 3minute, 5minute, 10minute, 15minute, 30minute, 60minute |
| `get_instruments` | `kite.instruments("NSE")` | Returns full instrument list with tokens |

**Key Zerodha specifics:**
- Uses `instrument_token` for historical data, `exchange:tradingsymbol` for quotes.
- `kite.instruments()` returns a list of dicts with `instrument_token`, `tradingsymbol`, `exchange`, etc.
- All Kite SDK calls are synchronous — wrap in `asyncio.to_thread`.

**Instrument mapping:**
```python
class ZerodhaDataAdapter(BrokerDataAdapter):
    def __init__(self, broker):
        self._kite = broker._get_kite()
        self._token_map: dict[str, int] = {}  # symbol -> instrument_token

    async def _ensure_instruments(self):
        if not self._token_map:
            instruments = await asyncio.to_thread(self._kite.instruments, "NSE")
            self._token_map = {i["tradingsymbol"]: i["instrument_token"]
                               for i in instruments}
```

---

### 4. NEW `backend/data/adapters/shoonya_data.py`

**Implements `BrokerDataAdapter` using Shoonya/NorenRestApiPy.**

| Method | Shoonya SDK Call | Notes |
|--------|---------------|-------|
| `get_ltp` | `api.get_quotes(exchange="NSE", token=token)` → `lp` field | Single instrument per call |
| `get_ltp_batch` | Loop `get_quotes` with semaphore (max 5 concurrent) | No batch endpoint |
| `get_ohlc` | `api.get_quotes(...)` → `o`, `h`, `l`, `c` fields | Same call as LTP |
| `get_full_quote` | `api.get_quotes(...)` | Returns OI (`oi`), volume (`v`), etc. |
| `get_historical_daily` | `api.get_daily_price_series(exchange, token, startdate, enddate)` | Returns OHLCV list |
| `get_historical_intraday` | `api.get_time_price_series(exchange, token, starttime, endtime, interval)` | Intervals vary |
| `get_instruments` | `api.searchscrip(exchange="NSE", searchtext="")` | Search-based, no full dump |

**Key Shoonya specifics:**
- Uses exchange token (numeric) for most API calls, not trading symbols.
- `api.searchscrip(exchange, searchtext)` returns matching instruments with token.
- No batch quote endpoint — must loop with rate limiting.
- All SDK calls are synchronous — wrap in `asyncio.to_thread`.

---

### 5. NEW `backend/data/adapters/__init__.py`

```python
"""Broker-specific market data adapters."""
```

---

### 6. EDIT `backend/data/fetcher.py`

**Modify the `MarketDataFetcher` class to try broker data first, fallback to yfinance.**

Add to `__init__`:
```python
def __init__(self) -> None:
    self._cache = get_cache()
    self._broker_provider = BrokerDataProvider()  # NEW
```

Add import at top:
```python
from backend.data.broker_data_provider import BrokerDataProvider
```

**Modify `get_quote` method — add broker-first logic BEFORE yfinance:**
```python
async def get_quote(self, symbol: str) -> dict:
    ticker = _nse(symbol)
    cache_key = f"quote:{ticker}"

    cached = await self._cache.get(cache_key)
    if cached is not None:
        return cached

    # TRY BROKER FIRST (new code)
    adapter = self._broker_provider.get_adapter()
    if adapter is not None:
        try:
            broker_quote = await adapter.get_full_quote(symbol)
            if broker_quote and broker_quote.get("ltp", 0) > 0:
                data = self._normalize_broker_quote(symbol, broker_quote)
                await self._cache.set(cache_key, data, ttl=5)  # 5s TTL for live
                return data
        except Exception as exc:
            logger.debug("Broker quote failed for %s, falling back: %s", symbol, exc)

    # FALLBACK: yfinance (existing code, unchanged)
    logger.debug("Cache MISS %s — fetching from yfinance", cache_key)
    ...existing yfinance code...
```

**Add normalization helper:**
```python
@staticmethod
def _normalize_broker_quote(symbol: str, raw: dict) -> dict:
    """Normalize broker quote to standard schema."""
    return {
        "symbol": symbol.upper().replace(".NS", ""),
        "price": round(float(raw.get("ltp", raw.get("last_price", 0))), 2),
        "prev_close": round(float(raw.get("prev_close", raw.get("close", 0))), 2),
        "change": round(float(raw.get("change", 0)), 2),
        "change_pct": round(float(raw.get("change_pct", 0)), 2),
        "volume": int(raw.get("volume", raw.get("v", 0))),
        "market_cap": 0.0,
        "high_52w": round(float(raw.get("high_52w", 0)), 2),
        "low_52w": round(float(raw.get("low_52w", 0)), 2),
        "oi": int(raw.get("oi", raw.get("open_interest", 0))),
        "source": "broker",
    }
```

**Similarly modify `get_ohlcv` and `get_historical` to try broker first.** Add a `"source"` field to cache data so the UI can show data freshness.

---

## Tests to Write

### File: `tests/test_broker_data_provider.py`

```
test_provider_returns_none_when_no_live_broker
test_provider_returns_adapter_for_dhan
test_provider_returns_adapter_for_zerodha
test_provider_returns_adapter_for_shoonya
test_fetcher_falls_back_to_yfinance_when_no_broker
test_normalize_broker_quote_schema
```

### File: `tests/test_dhan_data_adapter.py` (mock SDK)
### File: `tests/test_zerodha_data_adapter.py` (mock SDK)
### File: `tests/test_shoonya_data_adapter.py` (mock SDK)

Test each adapter method with mocked SDK responses to verify field mapping.

---

## Verification Checklist

- [ ] `backend/data/adapters/` directory created with `__init__.py` + 3 adapter files
- [ ] `BrokerDataProvider` correctly detects active live broker
- [ ] `DhanDataAdapter` maps all 7 methods to Dhan SDK calls
- [ ] `ZerodhaDataAdapter` maps all 7 methods to Kite SDK calls
- [ ] `ShoonyaDataAdapter` maps all 7 methods to Shoonya SDK calls
- [ ] `MarketDataFetcher.get_quote()` tries broker first, falls back to yfinance
- [ ] `MarketDataFetcher.get_ohlcv()` tries broker first, falls back to yfinance
- [ ] Broker quotes cached with 5s TTL (vs 30s for yfinance)
- [ ] `"source": "broker"` or `"source": "yfinance"` field added to quote response
- [ ] All SDK calls wrapped in `asyncio.to_thread`
- [ ] `pytest tests/ -q` passes with 0 failures
