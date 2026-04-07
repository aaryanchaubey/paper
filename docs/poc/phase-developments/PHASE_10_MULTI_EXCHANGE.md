# Phase 10 — Multi-Exchange + Multi-Segment Support

> **Assigned To:** Agent 2
> **Priority:** Low
> **Dependencies:** Phase 1 (extended BaseBroker), Phase 2 (native market data)
> **Sprint:** 5

---

## Objective

Currently the entire platform is hardcoded to `NSE` equity segment. Orders go to `client.NSE` / `kite.EXCHANGE_NSE` / `exchange="NSE"`. Market data uses `.NS` suffix. This phase adds support for BSE equity, NSE F&O (NFO), MCX commodity, and CDS currency segments — making the platform usable for multi-asset trading.

---

## Current State

### Hardcoded NSE references:

| File | Hardcoded Value | Line/Context |
|------|----------------|-------------|
| `backend/brokers/dhan.py` | `client.NSE` | `place_order` exchange_segment parameter |
| `backend/brokers/dhan.py` | `client.NSE` | `get_quote` exchange_segment parameter |
| `backend/brokers/zerodha.py` | `kite.EXCHANGE_NSE` | `place_order` exchange parameter |
| `backend/brokers/zerodha.py` | `"NSE:{symbol}"` | `get_quote` instrument format |
| `backend/brokers/shoonya.py` | `"NSE"` | `place_order` exchange parameter |
| `backend/brokers/shoonya.py` | `"NSE"` | `get_quote` exchange parameter |
| `backend/data/fetcher.py` | `.NS` suffix | `_nse()` helper for yfinance |

### Exchange/Segment Support by Broker:

| Segment | Dhan SDK Constant | Kite SDK Constant | Shoonya Value |
|---------|-------------------|-------------------|---------------|
| NSE Equity | `NSE_EQ` | `EXCHANGE_NSE` | `"NSE"` |
| BSE Equity | `BSE_EQ` | `EXCHANGE_BSE` | `"BSE"` |
| NSE F&O | `NSE_FNO` | `EXCHANGE_NFO` | `"NFO"` |
| BSE F&O | `BSE_FNO` | `EXCHANGE_BFO` | `"BFO"` |
| MCX Commodity | `MCX_COMM` | `EXCHANGE_MCX` | `"MCX"` |
| CDS Currency | `CDS` | `EXCHANGE_CDS` | `"CDS"` |
| NSE Index | `IDX_I` | N/A | N/A |

---

## Files to Create/Modify (8)

### 1. EDIT `backend/brokers/base.py`

**Add Exchange enum and update Order/Position models:**

```python
class Exchange(str, enum.Enum):
    """Supported exchange segments."""
    NSE = "NSE"          # NSE Equity
    BSE = "BSE"          # BSE Equity
    NFO = "NFO"          # NSE F&O (Futures & Options)
    BFO = "BFO"          # BSE F&O
    MCX = "MCX"          # MCX Commodity
    CDS = "CDS"          # Currency Derivatives
    INDEX = "INDEX"      # Index (for quotes only, not tradeable directly)
```

**Update `Order` model — add exchange field:**
```python
class Order(BaseModel):
    order_id: str
    broker_order_id: Optional[str] = None
    symbol: str
    exchange: Exchange = Exchange.NSE  # NEW — default NSE for backward compat
    side: OrderSide
    order_type: OrderType
    quantity: int
    price: Optional[float] = None
    trigger_price: Optional[float] = None
    filled_quantity: int = 0
    filled_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message: Optional[str] = None
```

**Update `Position` model — add exchange field:**
```python
class Position(BaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE  # NEW
    side: OrderSide
    quantity: int
    entry_price: float
    current_price: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    order_id: str = ""
    product: str = ""  # NEW — CNC, INTRADAY, NRML, etc.
```

**Update `Holding` model — add exchange field:**
```python
class Holding(BaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE  # NEW
    isin: str = ""
    quantity: int
    avg_price: float
    current_price: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    t1_quantity: int = 0
    collateral_quantity: int = 0
```

**Update `BaseBroker.place_order` signature — add exchange parameter:**
```python
@abstractmethod
async def place_order(
    self,
    symbol: str,
    side: OrderSide,
    quantity: int,
    order_type: OrderType = OrderType.MARKET,
    price: float | None = None,
    trigger_price: float | None = None,
    exchange: Exchange = Exchange.NSE,     # NEW — default NSE
    product: str | None = None,           # NEW — CNC, INTRADAY, NRML
) -> Order:
    ...
```

**Similarly update `get_quote`:**
```python
@abstractmethod
async def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> dict:
    ...
```

---

### 2. EDIT `backend/brokers/dhan.py`

**Map `Exchange` enum to Dhan SDK constants:**

```python
_EXCHANGE_MAP = {
    Exchange.NSE: "NSE_EQ",    # client.NSE
    Exchange.BSE: "BSE_EQ",    # client.BSE
    Exchange.NFO: "NSE_FNO",   # client.FNO
    Exchange.BFO: "BSE_FNO",
    Exchange.MCX: "MCX_COMM",  # client.MCX
    Exchange.CDS: "CDS",
}

_PRODUCT_MAP = {
    "CNC": "CNC",
    "INTRADAY": "INTRA",
    "NRML": "MARGIN",
    "MTF": "MTF",
}
```

**Update `place_order`:**
```python
async def place_order(self, symbol, side, quantity, order_type=OrderType.MARKET,
                      price=None, trigger_price=None,
                      exchange=Exchange.NSE, product=None):
    # ...
    exchange_segment = _EXCHANGE_MAP.get(exchange, "NSE_EQ")
    product_type = _PRODUCT_MAP.get(product, "INTRA")
    response = await asyncio.to_thread(
        client.place_order,
        security_id=symbol,
        exchange_segment=exchange_segment,  # was: client.NSE
        product_type=product_type,          # was: client.INTRA
        # ...
    )
```

**Update `get_quote`:**
```python
async def get_quote(self, symbol, exchange=Exchange.NSE):
    exchange_segment = _EXCHANGE_MAP.get(exchange, "NSE_EQ")
    resp = await asyncio.to_thread(
        client.get_market_quote,
        security_id=symbol,
        exchange_segment=exchange_segment,  # was: client.NSE
    )
```

---

### 3. EDIT `backend/brokers/zerodha.py`

**Map `Exchange` enum to Kite SDK constants:**

```python
_EXCHANGE_MAP = {
    Exchange.NSE: "NSE",   # kite.EXCHANGE_NSE
    Exchange.BSE: "BSE",   # kite.EXCHANGE_BSE
    Exchange.NFO: "NFO",   # kite.EXCHANGE_NFO
    Exchange.BFO: "BFO",   # kite.EXCHANGE_BFO
    Exchange.MCX: "MCX",   # kite.EXCHANGE_MCX
    Exchange.CDS: "CDS",   # kite.EXCHANGE_CDS
}

_PRODUCT_MAP = {
    "CNC": "CNC",       # kite.PRODUCT_CNC
    "INTRADAY": "MIS",   # kite.PRODUCT_MIS
    "NRML": "NRML",      # kite.PRODUCT_NRML
    "MTF": "MTF",
}
```

**Update `place_order`:**
```python
async def place_order(self, symbol, side, quantity, order_type=OrderType.MARKET,
                      price=None, trigger_price=None,
                      exchange=Exchange.NSE, product=None):
    kite = self._get_kite()
    exchange_str = _EXCHANGE_MAP.get(exchange, "NSE")
    product_str = _PRODUCT_MAP.get(product, "MIS")
    kwargs = {
        "tradingsymbol": symbol,
        "exchange": exchange_str,          # was: kite.EXCHANGE_NSE
        "product": product_str,             # was: kite.PRODUCT_MIS
        # ...
    }
```

**Update `get_quote`:**
```python
async def get_quote(self, symbol, exchange=Exchange.NSE):
    exchange_str = _EXCHANGE_MAP.get(exchange, "NSE")
    instruments = [f"{exchange_str}:{symbol}"]  # was: f"NSE:{symbol}"
```

---

### 4. EDIT `backend/brokers/shoonya.py`

**Map `Exchange` enum to Shoonya values:**

```python
_EXCHANGE_MAP = {
    Exchange.NSE: "NSE",
    Exchange.BSE: "BSE",
    Exchange.NFO: "NFO",
    Exchange.BFO: "BFO",
    Exchange.MCX: "MCX",
    Exchange.CDS: "CDS",
}

_PRODUCT_MAP = {
    "CNC": "C",       # Delivery
    "INTRADAY": "I",   # Intraday
    "NRML": "M",       # Normal (F&O)
    "BRACKET": "B",    # Bracket
    "COVER": "H",      # Cover
}
```

---

### 5. EDIT `backend/brokers/paper.py`

**Update `place_order` to accept and store exchange/product:**

```python
async def place_order(self, symbol, side, quantity, order_type=OrderType.MARKET,
                      price=None, trigger_price=None,
                      exchange=Exchange.NSE, product=None):
    order = Order(
        # ... existing fields ...
        exchange=exchange,  # NEW
    )
```

---

### 6. EDIT `backend/data/fetcher.py`

**Update `_nse()` helper to support multiple exchanges:**

```python
def _ticker_suffix(symbol: str, exchange: str = "NSE") -> str:
    """Map exchange to yfinance ticker suffix."""
    symbol = symbol.upper().strip()
    if "." in symbol:
        return symbol  # Already has suffix

    suffix_map = {
        "NSE": ".NS",
        "BSE": ".BO",
        "NFO": ".NS",   # F&O uses same suffix
        "MCX": ".NS",   # Limited MCX support in yfinance
    }
    suffix = suffix_map.get(exchange, ".NS")
    return f"{symbol}{suffix}"
```

**Update `get_quote` and `get_ohlcv` to accept optional exchange parameter.**

---

### 7. EDIT `backend/api/trades.py`

**Update order placement endpoint to accept exchange and product:**

In the order placement request model, add:
```python
class PlaceOrderRequest(BaseModel):
    symbol: str
    side: str  # BUY or SELL
    quantity: int
    order_type: str = "MARKET"
    price: float | None = None
    trigger_price: float | None = None
    exchange: str = "NSE"    # NEW
    product: str = "INTRADAY"  # NEW
```

---

### 8. EDIT Frontend — Add exchange selector

**Update order forms across pages:**

- Add exchange dropdown: `NSE | BSE | NFO | MCX | CDS`
- Add product dropdown: `INTRADAY | CNC | NRML`
- Default to `NSE` + `INTRADAY` for backward compatibility
- Show exchange badge on positions and orders tables
- When `NFO` selected, show lot size information

**Files to edit:**
- `frontend/src/pages/Trades.tsx` — order form
- `frontend/src/pages/FnO.tsx` — default to NFO exchange
- `frontend/src/pages/Dashboard.tsx` — positions table

---

## Backward Compatibility

All changes use **default parameter values** (`exchange=Exchange.NSE`, `product=None`). This means:
- All existing code that calls `place_order(symbol, side, qty)` without exchange/product continues to work
- All existing tests pass without modification
- Frontend pages that don't specify exchange default to NSE
- The `_nse()` helper is replaced but the function signature is backward-compatible

---

## Tests to Write

### File: `tests/test_multi_exchange.py`

```
test_exchange_enum_values
test_order_default_exchange_nse
test_place_order_bse_paper
test_place_order_nfo_paper
test_get_quote_bse_paper
test_ticker_suffix_nse
test_ticker_suffix_bse
test_ticker_suffix_nfo
test_backward_compat_no_exchange_param
test_position_has_exchange_field
test_holding_has_exchange_field
```

---

## Verification Checklist

- [ ] `Exchange` enum added to `base.py` with NSE, BSE, NFO, BFO, MCX, CDS, INDEX
- [ ] `Order`, `Position`, `Holding` models have `exchange` field with NSE default
- [ ] `place_order` accepts `exchange` and `product` parameters across all 4 brokers
- [ ] `get_quote` accepts `exchange` parameter across all 4 brokers
- [ ] Exchange mapping dicts for each broker (Dhan, Zerodha, Shoonya)
- [ ] Product mapping dicts for each broker
- [ ] `_ticker_suffix()` replaces `_nse()` in fetcher with multi-exchange support
- [ ] API request models accept exchange/product
- [ ] Frontend has exchange/product selectors on order forms
- [ ] All existing tests pass unchanged (backward compatibility)
- [ ] `pytest tests/ -q` passes with 0 failures
