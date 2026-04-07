# Phase 4 — Live Option Chain + F&O Data

> **Assigned To:** Agent 2
> **Priority:** High
> **Dependencies:** Phase 2 (broker data adapters)
> **Sprint:** 2

---

## Objective

Fetch real-time option chain data from each broker's API and wire it into the existing F&O POC module (`backend/fo/`). Currently the F&O module operates on synthetic/user-input data. This phase connects it to live option chains with Greeks, IV, OI, and volume from the actual broker.

---

## Current State

### F&O Module (`backend/fo/`) — Fully implemented but no live data source:
- `options_chain.py` — `analyze_chain(chain: list[OptionsChainRow])` accepts manually constructed chain data
- `greeks_engine.py` — `compute_greeks(spot, strike, dte, iv, ...)` uses Black-Scholes, no live IV
- `iv_calculator.py` — `compute_iv_rank(current_iv, high52w, low52w)` needs IV history
- `strike_selector.py` — `select_strike(spot, expiry, ...)` works with any spot price
- `expiry_manager.py` — `get_next_weekly_expiry()` uses calendar logic (works standalone)

### F&O API (`backend/api/fo.py`) — All endpoints take input parameters, none fetch from broker:
- `POST /fo/chain-analysis` accepts `chain: list[ChainRow]` in request body (user provides data)
- `GET /fo/greeks` takes `spot, strike, dte, iv` as query params
- No endpoint fetches live option chain from any broker

### Broker Option Chain APIs:
| Broker | Endpoint | Data |
|--------|----------|------|
| **Dhan** | `POST /v2/optionchain` | All strikes with OI, Greeks, IV, volume, LTP, bid/ask per call/put. Also `POST /v2/optionchain/expirylist` |
| **Zerodha** | No dedicated endpoint. Build from `kite.instruments("NFO")` + `kite.quote()` on each instrument | Must construct chain by filtering instruments and fetching quotes |
| **Shoonya** | `api.get_optionchain(exchange, tradingsymbol, strikeprice, count)` | Returns OI, LTP, Greeks. Also `api.get_option_greek(...)` |

---

## Files to Create/Modify (6)

### 1. NEW `backend/data/option_chain_provider.py`

Unified option chain fetcher that routes to the correct broker.

```python
"""
Live option chain provider.

Fetches real-time option chain data from the active broker,
normalizes it to the OptionsChainRow dataclass format used by backend/fo/.
"""
import logging
import asyncio
from typing import Optional
from datetime import date
from backend.brokers.factory import get_active_brokers
from backend.fo.models import OptionsChainRow

logger = logging.getLogger(__name__)


class OptionChainProvider:
    """Fetches and normalizes live option chain data."""

    async def get_chain(
        self,
        symbol: str,
        expiry: Optional[date] = None,
    ) -> list[OptionsChainRow]:
        """
        Fetch live option chain for symbol.

        Args:
            symbol: Underlying (e.g. "NIFTY", "BANKNIFTY", "RELIANCE")
            expiry: Specific expiry date. If None, uses nearest expiry.

        Returns:
            List of OptionsChainRow objects ready for analyze_chain()
        """
        brokers = get_active_brokers()
        live = brokers.get("live")
        if live is None:
            logger.warning("No live broker for option chain; returning empty")
            return []

        name = live.get_capabilities().name
        if name == "dhan":
            return await self._fetch_dhan(live, symbol, expiry)
        elif name == "zerodha":
            return await self._fetch_zerodha(live, symbol, expiry)
        elif name == "shoonya":
            return await self._fetch_shoonya(live, symbol, expiry)
        return []

    async def get_expiry_list(self, symbol: str) -> list[date]:
        """Fetch available expiry dates for symbol from broker."""
        ...

    async def _fetch_dhan(self, broker, symbol, expiry) -> list[OptionsChainRow]:
        """
        Dhan: POST /v2/optionchain
        Request: {"UnderlyingScrip": security_id, "UnderlyingSeg": "NSE_FNO", "Expiry": "2026-02-27"}
        Response includes call/put data per strike with: oi, volume, ltp, iv, greeks, bid/ask
        """
        client = broker._get_client()
        # 1. Get expiry list if not provided
        # 2. Fetch option chain
        # 3. Map to OptionsChainRow
        ...

    async def _fetch_zerodha(self, broker, symbol, expiry) -> list[OptionsChainRow]:
        """
        Zerodha: No single endpoint. Build chain from:
        1. kite.instruments("NFO") — filter by symbol + expiry
        2. kite.quote(instruments) — get LTP, OI, volume for each strike
        3. Construct OptionsChainRow from merged data
        """
        kite = broker._get_kite()
        # 1. Get NFO instruments, filter by symbol
        # 2. Group by strike → {strike: {CE: instrument, PE: instrument}}
        # 3. Batch fetch quotes (max 500 per call)
        # 4. Map to OptionsChainRow
        ...

    async def _fetch_shoonya(self, broker, symbol, expiry) -> list[OptionsChainRow]:
        """
        Shoonya: api.get_optionchain(exchange="NFO", tradingsymbol=symbol,
                                     strikeprice=atm_strike, count=20)
        Returns strikes around ATM with OI, LTP, Greeks.
        """
        api = broker._get_api()
        # 1. Get ATM strike from spot price
        # 2. Fetch option chain ±20 strikes
        # 3. Map to OptionsChainRow
        ...
```

---

### 2. EDIT `backend/fo/models.py`

**Add fields to `OptionsChainRow` if not already present:**

Current `OptionsChainRow` dataclass needs these fields for live data:
```python
@dataclass
class OptionsChainRow:
    strike: float
    call_oi: int
    put_oi: int
    call_volume: int
    put_volume: int
    call_ltp: float
    put_ltp: float
    call_iv: float = 0.0       # Implied Volatility (ADD if missing)
    put_iv: float = 0.0        # ADD if missing
    call_delta: float = 0.0    # ADD if missing
    put_delta: float = 0.0     # ADD if missing
    call_bid: float = 0.0      # ADD if missing
    call_ask: float = 0.0      # ADD if missing
    put_bid: float = 0.0       # ADD if missing
    put_ask: float = 0.0       # ADD if missing
    call_change: float = 0.0   # ADD if missing — OI change from previous day
    put_change: float = 0.0    # ADD if missing
```

Check existing fields first — only add what's missing. Ensure existing `analyze_chain()` still works with old fields.

---

### 3. EDIT `backend/api/fo.py`

**Add 2 new endpoints for live option chain data:**

```python
@router.get("/live-chain")
async def get_live_chain(
    symbol: str = Query(..., description="Underlying symbol e.g. NIFTY, BANKNIFTY, RELIANCE"),
    expiry: str = Query(None, description="Expiry date YYYY-MM-DD. Nearest if omitted."),
):
    """Fetch live option chain from broker and run analysis."""
    from backend.data.option_chain_provider import OptionChainProvider

    provider = OptionChainProvider()
    expiry_date = date.fromisoformat(expiry) if expiry else None

    chain = await provider.get_chain(symbol, expiry_date)
    if not chain:
        raise HTTPException(400, "No option chain data available. Is a live broker connected?")

    # Run existing analysis on live data
    from backend.fo import analyze_chain
    analysis = analyze_chain(chain)

    return {
        "status": "ok",
        "data": {
            "symbol": symbol,
            "expiry": expiry,
            "chain": [vars(row) for row in chain],
            "analysis": {
                "pcr": analysis.pcr,
                "max_pain": analysis.max_pain,
                "support_levels": analysis.support_levels,
                "resistance_levels": analysis.resistance_levels,
                "unusual_activity": analysis.unusual_activity,
                "total_call_oi": analysis.total_call_oi,
                "total_put_oi": analysis.total_put_oi,
            },
        },
    }


@router.get("/expiry-list")
async def get_expiry_list(
    symbol: str = Query(..., description="Underlying symbol"),
):
    """Fetch available expiry dates from broker."""
    from backend.data.option_chain_provider import OptionChainProvider

    provider = OptionChainProvider()
    expiries = await provider.get_expiry_list(symbol)
    return {
        "status": "ok",
        "data": {"symbol": symbol, "expiries": [e.isoformat() for e in expiries]},
    }
```

---

### 4. EDIT `frontend/src/services/queries/useFnO.ts`

**Add hooks for new live endpoints:**

```typescript
export function useLiveChain(symbol?: string, expiry?: string) {
    return useQuery<{
        symbol: string;
        expiry: string | null;
        chain: Array<{
            strike: number; call_oi: number; put_oi: number;
            call_ltp: number; put_ltp: number; call_iv: number; put_iv: number;
            call_volume: number; put_volume: number;
            call_delta: number; put_delta: number;
        }>;
        analysis: {
            pcr: number; max_pain: number;
            support_levels: number[]; resistance_levels: number[];
            unusual_activity: Array<{ strike: number; type: string; ratio: number }>;
            total_call_oi: number; total_put_oi: number;
        };
    }>({
        queryKey: ['fo', 'live-chain', symbol, expiry],
        queryFn: async () => {
            const params = new URLSearchParams();
            if (symbol) params.set('symbol', symbol);
            if (expiry) params.set('expiry', expiry);
            const res = await api.get(`/fo/live-chain?${params}`);
            return res.data;
        },
        enabled: !!symbol,
        refetchInterval: 5000,  // Refresh every 5 seconds
        staleTime: 3000,
    });
}

export function useExpiryList(symbol?: string) {
    return useQuery<{ symbol: string; expiries: string[] }>({
        queryKey: ['fo', 'expiry-list', symbol],
        queryFn: async () => {
            const res = await api.get(`/fo/expiry-list?symbol=${symbol}`);
            return res.data;
        },
        enabled: !!symbol,
        staleTime: 60000,  // Expiry list changes infrequently
    });
}
```

---

### 5. EDIT `frontend/src/pages/FnO.tsx`

**Update the Chain Analysis tab to use live data instead of placeholder.**

The Chain Analysis tab currently shows a placeholder. Replace with:
- Symbol dropdown (NIFTY, BANKNIFTY, RELIANCE, etc.)
- Expiry date selector (populated from `useExpiryList`)
- Live chain table: Strike | CE OI | CE LTP | CE IV | CE Delta | PE Delta | PE IV | PE LTP | PE OI
- Color-coded OI: highest OI strikes highlighted
- PCR, max pain, support/resistance displayed as MetricCards above the table
- Auto-refresh every 5 seconds via `refetchInterval`

---

### 6. NEW `frontend/src/types/fo.ts` — Add live chain types

Add to existing file:
```typescript
export interface LiveChainRow {
    strike: number;
    call_oi: number;
    put_oi: number;
    call_ltp: number;
    put_ltp: number;
    call_iv: number;
    put_iv: number;
    call_volume: number;
    put_volume: number;
    call_delta: number;
    put_delta: number;
    call_bid: number;
    call_ask: number;
    put_bid: number;
    put_ask: number;
}

export interface LiveChainAnalysis {
    pcr: number;
    max_pain: number;
    support_levels: number[];
    resistance_levels: number[];
    unusual_activity: Array<{ strike: number; type: string; ratio: number }>;
    total_call_oi: number;
    total_put_oi: number;
}

export interface LiveChainResult {
    symbol: string;
    expiry: string | null;
    chain: LiveChainRow[];
    analysis: LiveChainAnalysis;
}
```

---

## Tests to Write

### File: `tests/test_option_chain_provider.py`

```
test_get_chain_no_broker_returns_empty
test_get_chain_dhan_mapping
test_get_chain_zerodha_mapping
test_get_chain_shoonya_mapping
test_get_expiry_list_dhan
test_chain_rows_compatible_with_analyze_chain — ensure live data works with existing analysis
```

---

## Verification Checklist

- [ ] `OptionChainProvider.get_chain()` returns `list[OptionsChainRow]` from live broker
- [ ] Dhan adapter maps `/v2/optionchain` response to `OptionsChainRow`
- [ ] Zerodha adapter constructs chain from `instruments("NFO")` + `quote()`
- [ ] Shoonya adapter maps `get_optionchain()` response to `OptionsChainRow`
- [ ] `GET /fo/live-chain?symbol=NIFTY` returns chain data + analysis
- [ ] `GET /fo/expiry-list?symbol=NIFTY` returns available expiry dates
- [ ] Frontend Chain Analysis tab shows live data with auto-refresh
- [ ] Live chain data is compatible with existing `analyze_chain()` function
- [ ] `pytest tests/ -q` passes with 0 failures
