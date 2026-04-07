# Phase 1 — Extend BaseBroker Interface + Core Broker Methods

> **Assigned To:** Agent 1
> **Priority:** Critical
> **Dependencies:** None (can start immediately)
> **Sprint:** 1

---

## Objective

Expand the `BaseBroker` abstract class with ~12 new abstract methods and implement them across all 4 broker adapters (Dhan, Zerodha, Shoonya, Paper). Currently each broker only has 7 methods covering basic order placement. This phase adds order modification, order book, trade book, holdings, position conversion, exit-all, fund limits, margin calculation, and user profile.

---

## Current State

### File: `backend/brokers/base.py` (126 lines)
**Existing abstract methods (7):**
```python
place_order(symbol, side, quantity, order_type, price, trigger_price) -> Order
cancel_order(order_id) -> Order
get_order_status(order_id) -> Order
get_positions() -> list[Position]
get_pnl() -> dict
get_quote(symbol) -> dict
get_capabilities() -> BrokerCapabilities
```

**Existing models:** `OrderSide`, `OrderType`, `OrderStatus`, `Order`, `Position`, `BrokerCapabilities`

### Broker Adapters:
- `backend/brokers/dhan.py` (237 lines) — Uses `dhanhq` SDK
- `backend/brokers/zerodha.py` (230 lines) — Uses `kiteconnect` SDK
- `backend/brokers/shoonya.py` (254 lines) — Uses `NorenRestApiPy` SDK
- `backend/brokers/paper.py` (255 lines) — In-memory simulation

---

## Files to Modify (5)

### 1. EDIT `backend/brokers/base.py`

**Add these new Pydantic models AFTER the existing `BrokerCapabilities` class:**

```python
class Trade(BaseModel):
    """A single executed trade (fill)."""
    trade_id: str
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    exchange: str = "NSE"


class Holding(BaseModel):
    """A delivery/CNC holding in demat."""
    symbol: str
    isin: str = ""
    quantity: int
    avg_price: float
    current_price: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    t1_quantity: int = 0  # T+1 pending quantity
    collateral_quantity: int = 0


class FundLimits(BaseModel):
    """Trading account fund details."""
    available_balance: float = 0.0
    used_margin: float = 0.0
    total_balance: float = 0.0
    collateral: float = 0.0
    opening_balance: float = 0.0
    payin: float = 0.0
    span_margin: float = 0.0
    exposure_margin: float = 0.0


class MarginResult(BaseModel):
    """Margin requirement for an order or basket."""
    total_margin: float = 0.0
    span_margin: float = 0.0
    exposure_margin: float = 0.0
    var_margin: float = 0.0
    available_balance: float = 0.0
    sufficient: bool = True
    leverage: Optional[float] = None


class UserProfile(BaseModel):
    """Broker account profile."""
    user_id: str = ""
    user_name: str = ""
    email: str = ""
    broker: str = ""
    exchanges: list[str] = []
    products: list[str] = []
```

**Add these new abstract methods to `BaseBroker` class (AFTER the existing 7):**

```python
@abstractmethod
async def modify_order(
    self,
    order_id: str,
    quantity: int | None = None,
    price: float | None = None,
    trigger_price: float | None = None,
    order_type: OrderType | None = None,
) -> Order:
    """Modify a pending/open order. Only non-None fields are updated."""
    ...

@abstractmethod
async def get_order_book(self) -> list[Order]:
    """Return all orders for the current trading day."""
    ...

@abstractmethod
async def get_trade_book(self) -> list[Trade]:
    """Return all executed trades for the current trading day."""
    ...

@abstractmethod
async def get_holdings(self) -> list[Holding]:
    """Return delivery/CNC holdings from demat."""
    ...

@abstractmethod
async def convert_position(
    self,
    symbol: str,
    side: OrderSide,
    quantity: int,
    from_product: str,
    to_product: str,
) -> dict:
    """Convert position between product types (e.g. INTRADAY <-> CNC)."""
    ...

@abstractmethod
async def exit_all_positions(self) -> dict:
    """Close all open positions and cancel pending orders."""
    ...

@abstractmethod
async def get_fund_limits(self) -> FundLimits:
    """Return trading account balance and margin details."""
    ...

@abstractmethod
async def calculate_margin(
    self,
    orders: list[dict],
) -> MarginResult:
    """Calculate margin requirement for one or more orders before placing them."""
    ...

@abstractmethod
async def get_profile(self) -> UserProfile:
    """Return broker account profile information."""
    ...
```

**Update `BrokerCapabilities` to add new fields:**
```python
class BrokerCapabilities(BaseModel):
    name: str
    supports_live: bool = False
    supports_paper: bool = True
    supports_market_orders: bool = True
    supports_limit_orders: bool = True
    supports_sl_orders: bool = True
    supports_streaming: bool = False
    supports_gtt: bool = False            # NEW
    supports_bracket_orders: bool = False  # NEW
    supports_amo: bool = False             # NEW
    supports_holdings: bool = False        # NEW
    supports_edis: bool = False            # NEW
    max_orders_per_second: int = 10
```

---

### 2. EDIT `backend/brokers/dhan.py`

**Dhan SDK method mapping for each new abstract method:**

| New Method | Dhan SDK Call | Endpoint |
|-----------|-------------|----------|
| `modify_order` | `client.modify_order(order_id, order_type, quantity, price, trigger_price, ...)` | `PUT /v2/orders/{order-id}` |
| `get_order_book` | `client.get_order_list()` | `GET /v2/orders` |
| `get_trade_book` | `client.get_trade_list()` | `GET /v2/trades` |
| `get_holdings` | `client.get_holdings()` | `GET /v2/holdings` |
| `convert_position` | `client.convert_position(...)` | `POST /v2/positions/convert` |
| `exit_all_positions` | `client.cancel_all_orders()` then square off | `DELETE /v2/positions` |
| `get_fund_limits` | `client.get_fund_limits()` | `GET /v2/fundlimit` |
| `calculate_margin` | `client.margin_calculator(...)` | `POST /v2/margincalculator` |
| `get_profile` | Return stored `client_id` with capabilities | N/A (Dhan SDK has no profile endpoint) |

**Implementation pattern (same as existing methods):**
```python
async def modify_order(self, order_id, quantity=None, price=None,
                       trigger_price=None, order_type=None) -> Order:
    order = self._orders.get(order_id)
    if order is None or not order.broker_order_id:
        return Order(order_id=order_id, symbol="UNKNOWN", side=OrderSide.BUY,
                     order_type=OrderType.MARKET, quantity=0,
                     status=OrderStatus.REJECTED, message="Order not found")
    try:
        client = self._get_client()
        kwargs = {"order_id": order.broker_order_id}
        if quantity is not None: kwargs["quantity"] = quantity
        if price is not None: kwargs["price"] = price
        if trigger_price is not None: kwargs["trigger_price"] = trigger_price
        if order_type is not None: kwargs["order_type"] = _ORDER_TYPE_MAP[order_type]
        await asyncio.to_thread(client.modify_order, **kwargs)
        # Update local state
        if quantity is not None: order.quantity = quantity
        if price is not None: order.price = price
        if trigger_price is not None: order.trigger_price = trigger_price
        if order_type is not None: order.order_type = order_type
    except Exception as exc:
        logger.error("Dhan modify_order failed: %s", exc)
        order.message = str(exc)
    return order
```

**For holdings, map Dhan response fields:**
```python
# Dhan holdings response fields:
# exchange, tradingSymbol, securityId, isin, totalQty, dpQty, t1Qty,
# availableQty, collateralQty, avgCostPrice
```

**Update `get_capabilities` to set:**
```python
supports_holdings=True, supports_gtt=False, supports_bracket_orders=True,
supports_amo=True, supports_edis=True
```

---

### 3. EDIT `backend/brokers/zerodha.py`

**Kite Connect SDK mapping:**

| New Method | Kite SDK Call | Endpoint |
|-----------|-------------|----------|
| `modify_order` | `kite.modify_order(variety, order_id, quantity=, price=, ...)` | `PUT /orders/:variety/:order_id` |
| `get_order_book` | `kite.orders()` | `GET /orders` |
| `get_trade_book` | `kite.trades()` | `GET /trades` |
| `get_holdings` | `kite.holdings()` | `GET /portfolio/holdings` |
| `convert_position` | `kite.position_conversion(exchange, symbol, txn_type, position_type, quantity, old_product, new_product)` | `PUT /portfolio/positions` |
| `exit_all_positions` | Loop positions → place opposite orders | No single endpoint |
| `get_fund_limits` | `kite.margins()` | `GET /user/margins` |
| `calculate_margin` | `kite.order_margins(orders)` | `POST /margins/orders` |
| `get_profile` | `kite.profile()` | `GET /user/profile` |

**For holdings, map Kite response fields:**
```python
# Kite holdings fields:
# tradingsymbol, exchange, isin, quantity, t1_quantity, average_price,
# last_price, pnl, collateral_quantity, collateral_type
```

**For profile, map Kite response fields:**
```python
# Kite profile fields:
# user_id, user_name, email, user_type, broker, exchanges, products, order_types
```

**Update `get_capabilities` to set:**
```python
supports_holdings=True, supports_gtt=True, supports_bracket_orders=False,
supports_amo=True, supports_edis=False
```

---

### 4. EDIT `backend/brokers/shoonya.py`

**Shoonya SDK mapping:**

| New Method | Shoonya SDK Call |
|-----------|---------------|
| `modify_order` | `api.modify_order(orderno=, newquantity=, newprice_type=, newprice=, newtrigger_price=)` |
| `get_order_book` | `api.get_orderbook()` |
| `get_trade_book` | `api.get_tradebook()` |
| `get_holdings` | `api.get_holdings()` |
| `convert_position` | `api.position_product_conversion(exchange, symbol, qty, from_prd, to_prd, txn_type)` |
| `exit_all_positions` | Loop positions → place opposite orders |
| `get_fund_limits` | `api.get_limits()` |
| `calculate_margin` | `api.span_calculator(...)` |
| `get_profile` | Return stored `user_id` + limits data |

**For holdings, map Shoonya response fields:**
```python
# Shoonya holdings fields:
# exch_tsym (exchange:symbol), isin, holdqty, dpqty, npoadqty,
# btstqty, usedqty, upldprc (avg price)
```

**Update `get_capabilities` to set:**
```python
supports_holdings=True, supports_gtt=False, supports_bracket_orders=True,
supports_amo=False, supports_edis=False
```

---

### 5. EDIT `backend/brokers/paper.py`

**Paper broker simulation stubs:**

```python
async def modify_order(self, order_id, quantity=None, price=None,
                       trigger_price=None, order_type=None) -> Order:
    order = self.orders.get(order_id)
    if order is None:
        return Order(..., status=OrderStatus.REJECTED, message="Not found")
    if order.status == OrderStatus.FILLED:
        order.message = "Cannot modify filled order"
        return order
    if quantity is not None: order.quantity = quantity
    if price is not None: order.price = price
    if trigger_price is not None: order.trigger_price = trigger_price
    if order_type is not None: order.order_type = order_type
    return order

async def get_order_book(self) -> list[Order]:
    return list(self.orders.values())

async def get_trade_book(self) -> list[Trade]:
    return [Trade(trade_id=f"T-{t['order_id']}", order_id=t['order_id'],
                  symbol=t['symbol'], side=OrderSide(t['side']),
                  quantity=t['quantity'], price=t['price'])
            for t in self.trade_log]

async def get_holdings(self) -> list[Holding]:
    return []  # Paper broker has no demat

async def convert_position(self, symbol, side, quantity,
                           from_product, to_product) -> dict:
    return {"status": "ok", "message": "Paper: product conversion simulated"}

async def exit_all_positions(self) -> dict:
    closed = 0
    for oid, pos in list(self.positions.items()):
        ltp = self._get_ltp(pos.symbol)
        if ltp > 0:
            self._close_position(pos.symbol, ltp, pos.quantity)
            closed += 1
    return {"status": "ok", "positions_closed": closed}

async def get_fund_limits(self) -> FundLimits:
    return FundLimits(
        available_balance=self.capital,
        total_balance=self.capital + sum(
            p.current_price * p.quantity for p in self.positions.values()),
        opening_balance=self.initial_capital,
    )

async def calculate_margin(self, orders: list[dict]) -> MarginResult:
    total = sum(o.get("price", 0) * o.get("quantity", 0) for o in orders)
    return MarginResult(
        total_margin=total, available_balance=self.capital,
        sufficient=total <= self.capital)

async def get_profile(self) -> UserProfile:
    return UserProfile(user_id="PAPER", user_name="Paper Trader",
                       broker="paper", exchanges=["NSE"])
```

---

## API Endpoints to Add

### NEW: `backend/api/broker_ops.py`

Create a new API route file exposing the new broker methods via REST:

```python
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from backend.api.auth import require_auth
from backend.brokers import get_broker
import logging

logger = logging.getLogger(__name__)
broker_ops_router = APIRouter(prefix="/broker", tags=["broker-operations"])

# --- Request models ---
class ModifyOrderRequest(BaseModel):
    order_id: str
    quantity: int | None = None
    price: float | None = None
    trigger_price: float | None = None
    order_type: str | None = None

class ConvertPositionRequest(BaseModel):
    symbol: str
    side: str  # BUY or SELL
    quantity: int
    from_product: str
    to_product: str

class MarginCalcRequest(BaseModel):
    orders: list[dict]

# --- Endpoints ---
# PUT  /broker/order/modify      → modify_order
# GET  /broker/orders             → get_order_book
# GET  /broker/trades             → get_trade_book
# GET  /broker/holdings           → get_holdings
# POST /broker/position/convert   → convert_position
# POST /broker/exit-all           → exit_all_positions
# GET  /broker/funds              → get_fund_limits
# POST /broker/margin-calculate   → calculate_margin
# GET  /broker/profile            → get_profile
```

**Register in `backend/main.py`:**
```python
from backend.api.broker_ops import broker_ops_router
app.include_router(broker_ops_router, prefix="/api", dependencies=[Depends(require_auth)])
```

---

## Tests to Write

### File: `tests/test_broker_extended.py`

```
test_modify_order_paper — modify quantity and price on pending order
test_modify_order_filled_rejected — cannot modify filled order
test_get_order_book — returns all placed orders
test_get_trade_book — returns fills after order execution
test_get_holdings_paper_empty — paper broker returns empty list
test_convert_position_paper — returns simulated success
test_exit_all_positions — closes all open positions
test_get_fund_limits — returns capital info
test_calculate_margin — returns sufficient=True when capital > required
test_calculate_margin_insufficient — returns sufficient=False
test_get_profile — returns paper profile
```

Each test should use `PaperBroker` for deterministic testing. Test count target: **718 + ~15 = ~733**.

---

## Verification Checklist

- [ ] `BaseBroker` has 16 abstract methods (7 existing + 9 new)
- [ ] All 5 new models added to `base.py` (Trade, Holding, FundLimits, MarginResult, UserProfile)
- [ ] `BrokerCapabilities` has 5 new boolean fields
- [ ] `DhanBroker` implements all 9 new methods using `dhanhq` SDK
- [ ] `ZerodhaBroker` implements all 9 new methods using `kiteconnect` SDK
- [ ] `ShoonyaBroker` implements all 9 new methods using `NorenRestApiPy` SDK
- [ ] `PaperBroker` implements all 9 new methods with simulation
- [ ] `broker_ops_router` registered in `main.py` with 9 endpoints
- [ ] All new methods follow `async def` + `asyncio.to_thread` for sync SDK calls
- [ ] All new methods have `try/except` with `logger.error`
- [ ] `pytest tests/ -q` passes with 0 failures
