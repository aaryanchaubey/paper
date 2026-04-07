# Phase 5 — Advanced Order Types + Trader Controls

> **Assigned To:** Agent 1
> **Priority:** High
> **Dependencies:** Phase 1 (extended BaseBroker interface)
> **Sprint:** 3

---

## Objective

Add support for bracket orders (super orders), GTT/forever orders, AMO (after-market orders), cover orders, kill switch, and P&L-based auto-exit. These are essential for automated risk management — a strategy that places an entry without a stop-loss or take-profit is incomplete.

---

## Current State

- All broker adapters place only `regular` / `INTRA` orders — no bracket, cover, GTT, or AMO
- Zerodha supports 5 order varieties (`regular`, `amo`, `co`, `iceberg`, `auction`) but only `regular` is used
- Dhan has Super Orders (bracket) + Conditional Triggers (GTT) + Kill Switch — none integrated
- Shoonya has bracket/cover exit via `exit_order()` — not integrated
- No trader control features (kill switch, auto P&L exit) exist in the platform

---

## Broker API Mapping

### Bracket / Super Orders

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Place | `POST /super/orders` (entry + target + SL) | `kite.place_order(variety="co", ...)` (cover only, no bracket) | `api.place_order(..., product_type="B")` |
| Modify | `PUT /super/orders/{id}` (target/SL legs) | `kite.modify_order(variety="co", ...)` | `api.modify_order(...)` |
| Cancel | `DELETE /super/orders/{id}/{leg}` | `kite.cancel_order(variety="co", ...)` | `api.exit_order(orderno)` |
| List | `GET /super/orders` | Via `kite.orders()` filtered by variety | Via `api.get_orderbook()` |

### GTT / Forever Orders / Conditional Triggers

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Place | `POST /v2/alerts/orders` (condition-based) | `kite.place_gtt(trigger_type, tradingsymbol, ...)` | Not available |
| Modify | `PUT /v2/alerts/orders/{id}` | `kite.modify_gtt(trigger_id, ...)` | N/A |
| Cancel | `DELETE /v2/alerts/orders/{id}` | `kite.delete_gtt(trigger_id)` | N/A |
| List | `GET /v2/alerts/orders` | `kite.get_gtts()` | N/A |
| Get | `GET /v2/alerts/orders/{id}` | `kite.get_gtt(trigger_id)` | N/A |

### AMO (After Market Orders)

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Place | Standard order with `afterMarketOrder: true` | `kite.place_order(variety="amo", ...)` | Not documented |

### Trader Controls

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Kill Switch | `POST /killswitch` (activate), `GET /killswitch` (status) | Not available via API | Not available |
| P&L Exit | `POST /pnlExit` (set thresholds), `DELETE /pnlExit`, `GET /pnlExit` | Not available via API | Not available |

---

## Files to Create/Modify (7)

### 1. EDIT `backend/brokers/base.py`

**Add new abstract methods and models after Phase 1 additions:**

```python
# --- New models ---

class BracketOrderParams(BaseModel):
    """Parameters for a bracket/super order."""
    symbol: str
    side: OrderSide
    quantity: int
    entry_price: float
    target_price: float
    stop_loss_price: float
    trailing_stop: Optional[float] = None
    order_type: OrderType = OrderType.LIMIT
    product: str = "INTRADAY"


class GTTOrder(BaseModel):
    """Good-Till-Triggered order."""
    gtt_id: str = ""
    symbol: str
    trigger_type: str = "single"  # "single" or "two-leg" (OCO)
    trigger_values: list[float] = []  # 1 for single, 2 for OCO
    orders: list[dict] = []  # [{side, quantity, price, order_type}]
    status: str = "active"  # active, triggered, cancelled, expired
    created_at: Optional[datetime] = None


class TraderControlStatus(BaseModel):
    """Kill switch and P&L exit status."""
    kill_switch_active: bool = False
    pnl_exit_configured: bool = False
    profit_target: Optional[float] = None
    loss_limit: Optional[float] = None


# --- New abstract methods ---

class BaseBroker(ABC):
    # ... existing methods ...

    async def place_bracket_order(self, params: BracketOrderParams) -> Order:
        """Place a bracket/super order with entry + target + stop-loss."""
        raise NotImplementedError(f"{self.get_capabilities().name} does not support bracket orders")

    async def modify_bracket_order(
        self, order_id: str, target_price: float | None = None,
        stop_loss_price: float | None = None, trailing_stop: float | None = None,
    ) -> Order:
        raise NotImplementedError

    async def place_gtt(
        self, symbol: str, trigger_type: str, trigger_values: list[float],
        orders: list[dict],
    ) -> GTTOrder:
        """Place a GTT/conditional trigger order."""
        raise NotImplementedError(f"{self.get_capabilities().name} does not support GTT")

    async def get_gtt_list(self) -> list[GTTOrder]:
        raise NotImplementedError

    async def cancel_gtt(self, gtt_id: str) -> dict:
        raise NotImplementedError

    async def place_amo(
        self, symbol: str, side: OrderSide, quantity: int,
        order_type: OrderType, price: float | None = None,
    ) -> Order:
        """Place an after-market order."""
        raise NotImplementedError(f"{self.get_capabilities().name} does not support AMO")

    async def get_kill_switch_status(self) -> TraderControlStatus:
        return TraderControlStatus()

    async def activate_kill_switch(self) -> dict:
        raise NotImplementedError(f"{self.get_capabilities().name} does not support kill switch")

    async def set_pnl_exit(self, profit_target: float, loss_limit: float) -> dict:
        raise NotImplementedError

    async def clear_pnl_exit(self) -> dict:
        raise NotImplementedError
```

**IMPORTANT:** These are NOT abstract (no `@abstractmethod`) — they have default `raise NotImplementedError` implementations. This way brokers that don't support a feature don't need stub methods. Only override in brokers that support the feature.

---

### 2. EDIT `backend/brokers/dhan.py`

**Implement:**
- `place_bracket_order` → `client.place_super_order(...)` → `POST /super/orders`
- `modify_bracket_order` → `client.modify_super_order(...)` → `PUT /super/orders/{id}`
- `place_gtt` → Make direct HTTP call to `POST /v2/alerts/orders` (SDK may not have this)
- `get_gtt_list` → `GET /v2/alerts/orders`
- `cancel_gtt` → `DELETE /v2/alerts/orders/{id}`
- `place_amo` → Standard `place_order` with `afterMarketOrder: True` param
- `get_kill_switch_status` → `GET /killswitch`
- `activate_kill_switch` → `POST /killswitch`
- `set_pnl_exit` → `POST /pnlExit`
- `clear_pnl_exit` → `DELETE /pnlExit`

---

### 3. EDIT `backend/brokers/zerodha.py`

**Implement:**
- `place_bracket_order` → Use cover order: `kite.place_order(variety="co", trigger_price=sl_price, ...)`
  - Zerodha doesn't have true bracket orders via API. Use CO for stop-loss, place separate target order.
- `place_gtt` → `kite.place_gtt(trigger_type, tradingsymbol, exchange, trigger_values, last_price, orders)`
- `get_gtt_list` → `kite.get_gtts()`
- `cancel_gtt` → `kite.delete_gtt(trigger_id)`
- `place_amo` → `kite.place_order(variety="amo", ...)`

Kill switch / P&L exit: Not available via Kite API — leave as `NotImplementedError`.

---

### 4. EDIT `backend/brokers/shoonya.py`

**Implement:**
- `place_bracket_order` → `api.place_order(..., product_type="B")` for bracket
- `modify_bracket_order` → `api.modify_order(orderno, ...)`
- `place_amo` → Not supported — leave as `NotImplementedError`

GTT / Kill switch: Not available in Shoonya — leave as `NotImplementedError`.

---

### 5. EDIT `backend/brokers/paper.py`

**Simulate bracket orders:**
```python
async def place_bracket_order(self, params: BracketOrderParams) -> Order:
    # Place entry order
    entry = await self.place_order(params.symbol, params.side, params.quantity,
                                    OrderType.LIMIT, params.entry_price)
    # Store target and SL as pending triggers
    self._bracket_orders[entry.order_id] = {
        "target": params.target_price,
        "stop_loss": params.stop_loss_price,
        "trailing": params.trailing_stop,
    }
    return entry
```

Simulate GTT as stored triggers that fire when `set_price` crosses the trigger value.

---

### 6. NEW `backend/api/advanced_orders.py`

```python
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from backend.api.auth import require_auth
from backend.brokers import get_broker
from backend.brokers.base import BracketOrderParams
import logging

logger = logging.getLogger(__name__)
advanced_orders_router = APIRouter(prefix="/orders/advanced", tags=["advanced-orders"])

# --- Endpoints ---
# POST /orders/advanced/bracket         → place_bracket_order
# PUT  /orders/advanced/bracket/{id}    → modify_bracket_order
# POST /orders/advanced/gtt             → place_gtt
# GET  /orders/advanced/gtt             → get_gtt_list
# DELETE /orders/advanced/gtt/{id}      → cancel_gtt
# POST /orders/advanced/amo             → place_amo
# GET  /orders/advanced/kill-switch     → get_kill_switch_status
# POST /orders/advanced/kill-switch     → activate_kill_switch
# POST /orders/advanced/pnl-exit        → set_pnl_exit
# DELETE /orders/advanced/pnl-exit      → clear_pnl_exit
```

**Register in `backend/main.py`:**
```python
from backend.api.advanced_orders import advanced_orders_router
app.include_router(advanced_orders_router, prefix="/api", dependencies=[Depends(require_auth)])
```

---

### 7. NEW `frontend/src/pages/AdvancedOrders.tsx`

**3 tabs:**
- **Bracket Orders**: Entry price, target, stop-loss inputs → place bracket order → show active bracket orders with status
- **GTT Manager**: Symbol, trigger type (single/OCO), trigger prices, order details → place/list/cancel GTT orders
- **Trader Controls**: Kill switch toggle (Dhan only), P&L exit configuration with profit target and loss limit

**Add to router and sidebar:**
- Route: `/orders/advanced`
- Sidebar: After "Backtest", before "Settings"
- Icon: `Shield` from lucide-react

---

## Tests to Write

### File: `tests/test_advanced_orders.py`

```
test_bracket_order_paper_creates_entry_with_targets
test_bracket_modify_paper
test_gtt_place_paper_stores_trigger
test_gtt_list_paper
test_gtt_cancel_paper
test_amo_not_supported_raises
test_kill_switch_default_status
test_pnl_exit_not_supported_raises
```

---

## Verification Checklist

- [ ] 3 new models in `base.py`: `BracketOrderParams`, `GTTOrder`, `TraderControlStatus`
- [ ] 10 new methods on `BaseBroker` (non-abstract, default `NotImplementedError`)
- [ ] `DhanBroker` overrides: bracket, GTT, AMO, kill switch, P&L exit
- [ ] `ZerodhaBroker` overrides: cover order, GTT, AMO
- [ ] `ShoonyaBroker` overrides: bracket
- [ ] `PaperBroker` overrides: bracket simulation, GTT simulation
- [ ] `advanced_orders_router` with 10 endpoints registered in `main.py`
- [ ] Frontend `AdvancedOrders.tsx` page with 3 tabs
- [ ] Route `/orders/advanced` added to `router.tsx`
- [ ] Nav item added to `Sidebar.tsx`
- [ ] `pytest tests/ -q` passes with 0 failures
