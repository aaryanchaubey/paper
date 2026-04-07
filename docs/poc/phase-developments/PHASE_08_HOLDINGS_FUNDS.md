# Phase 8 — Holdings, EDIS, Funds & Statements

> **Assigned To:** Agent 2
> **Priority:** Medium
> **Dependencies:** Phase 1 (extended BaseBroker with get_holdings, get_fund_limits)
> **Sprint:** 4

---

## Objective

Complete portfolio management by adding delivery holdings authorization (EDIS), demat operations, fund/margin details, ledger/statement access, and charges estimation. Phase 1 added the basic `get_holdings()` and `get_fund_limits()` methods; this phase adds the advanced operations that are needed for CNC/delivery trading and full account management.

---

## Current State

After Phase 1:
- `get_holdings()` returns `list[Holding]` from each broker
- `get_fund_limits()` returns `FundLimits` from each broker
- No EDIS (holding authorization for sell)
- No statements/ledger
- No charges estimation at broker level

---

## Broker API Mapping

### EDIS (Electronic Delivery Instruction Slip)

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Generate T-PIN | `GET /edis/tpin` | N/A (uses CDSL T-PIN directly) | N/A |
| Generate Form | `POST /edis/form` (returns HTML form) | `POST /portfolio/holdings/authorise` | N/A |
| Check Status | `GET /edis/inquire/{isin}` or `GET /edis/inquire/ALL` | Check holding's `authorised_quantity` | N/A |

### Charges / Virtual Contract Note

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Estimate Charges | Via margin calculator response | `POST /charges/orders` (brokerage, STT, stamp, exchange charges, SEBI, GST) | N/A |

### Statements / Ledger

| Feature | Dhan | Zerodha | Shoonya |
|---------|------|---------|---------|
| Ledger | Not available via API | Not available via API (use Console) | `api.get_limits()` includes margin details |

---

## Files to Create/Modify (6)

### 1. EDIT `backend/brokers/base.py`

Add new models and methods (non-abstract with default `NotImplementedError`):

```python
class EDISStatus(BaseModel):
    """EDIS authorization status for a holding."""
    isin: str
    symbol: str = ""
    total_quantity: int = 0
    approved_quantity: int = 0
    status: str = ""  # "approved", "pending", "not_required"
    remarks: str = ""


class ChargesEstimate(BaseModel):
    """Estimated charges for a trade."""
    brokerage: float = 0.0
    stt: float = 0.0          # Securities Transaction Tax
    exchange_charges: float = 0.0
    gst: float = 0.0
    sebi_charges: float = 0.0
    stamp_duty: float = 0.0
    total_charges: float = 0.0
    net_amount: float = 0.0


class BaseBroker(ABC):
    # ... existing methods ...

    async def initiate_edis(self, isin: str, quantity: int) -> dict:
        """Initiate EDIS authorization for selling a holding."""
        raise NotImplementedError(f"{self.get_capabilities().name} does not support EDIS")

    async def check_edis_status(self, isin: str = "ALL") -> list[EDISStatus]:
        """Check EDIS authorization status for holdings."""
        raise NotImplementedError

    async def generate_tpin(self) -> dict:
        """Request T-PIN to be sent to registered mobile."""
        raise NotImplementedError

    async def estimate_charges(
        self, orders: list[dict],
    ) -> list[ChargesEstimate]:
        """Estimate brokerage, taxes, and charges for orders."""
        raise NotImplementedError

    async def get_holdings_value(self) -> dict:
        """Return total holdings value summary."""
        holdings = await self.get_holdings()
        total_value = sum(h.current_price * h.quantity for h in holdings)
        total_investment = sum(h.avg_price * h.quantity for h in holdings)
        total_pnl = total_value - total_investment
        return {
            "total_value": round(total_value, 2),
            "total_investment": round(total_investment, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round((total_pnl / total_investment * 100), 2) if total_investment > 0 else 0,
            "holding_count": len(holdings),
        }
```

---

### 2. EDIT `backend/brokers/dhan.py`

Implement Dhan-specific operations:

```python
async def generate_tpin(self) -> dict:
    client = self._get_client()
    resp = await asyncio.to_thread(client.generate_tpin)
    return {"status": "ok", "message": "T-PIN sent to registered mobile"}

async def initiate_edis(self, isin: str, quantity: int) -> dict:
    client = self._get_client()
    # POST /edis/form with isin, quantity, exchange, segment
    resp = await asyncio.to_thread(client.create_edis_form, isin=isin, qty=quantity,
                                    exchange="NSE", segment="E")
    return {"status": "ok", "form_html": resp.get("data", {}).get("formHtml", "")}

async def check_edis_status(self, isin: str = "ALL") -> list[EDISStatus]:
    client = self._get_client()
    resp = await asyncio.to_thread(client.edis_inquiry, isin=isin)
    results = []
    for item in resp.get("data", []):
        results.append(EDISStatus(
            isin=item.get("isin", ""),
            total_quantity=item.get("totalQty", 0),
            approved_quantity=item.get("approvedQty", 0),
            status=item.get("status", ""),
            remarks=item.get("remarks", ""),
        ))
    return results
```

---

### 3. EDIT `backend/brokers/zerodha.py`

Implement Zerodha-specific operations:

```python
async def initiate_edis(self, isin: str, quantity: int) -> dict:
    kite = self._get_kite()
    # POST /portfolio/holdings/authorise
    resp = await asyncio.to_thread(
        kite.authorise_holdings, [{"isin": isin, "quantity": quantity}]
    )
    return {"status": "ok", "request_id": resp.get("request_id", "")}

async def estimate_charges(self, orders: list[dict]) -> list[ChargesEstimate]:
    kite = self._get_kite()
    # POST /charges/orders
    formatted = []
    for o in orders:
        formatted.append({
            "order_id": o.get("order_id", ""),
            "exchange": o.get("exchange", "NSE"),
            "tradingsymbol": o.get("symbol", ""),
            "transaction_type": o.get("side", "BUY"),
            "variety": "regular",
            "product": o.get("product", "CNC"),
            "order_type": o.get("order_type", "MARKET"),
            "quantity": o.get("quantity", 0),
            "average_price": o.get("price", 0),
        })
    resp = await asyncio.to_thread(kite.order_charges, formatted)
    results = []
    for charge in resp:
        results.append(ChargesEstimate(
            brokerage=charge.get("brokerage", 0),
            stt=charge.get("charges", {}).get("transaction_tax", 0),
            exchange_charges=charge.get("charges", {}).get("exchange_turnover_charge", 0),
            gst=charge.get("charges", {}).get("gst", {}).get("total", 0),
            sebi_charges=charge.get("charges", {}).get("sebi_turnover_charge", 0),
            stamp_duty=charge.get("charges", {}).get("stamp_duty", 0),
            total_charges=charge.get("total_charges", 0),
            net_amount=charge.get("net_amount", 0),
        ))
    return results
```

---

### 4. NEW `backend/api/portfolio.py`

Unified portfolio management endpoints:

```python
from fastapi import APIRouter, Depends, HTTPException, Query
from backend.api.auth import require_auth
from backend.brokers import get_broker
import logging

logger = logging.getLogger(__name__)
portfolio_router = APIRouter(prefix="/portfolio", tags=["portfolio"])

# GET  /portfolio/holdings           → get_holdings (detailed with current prices)
# GET  /portfolio/holdings/value     → get_holdings_value (summary)
# POST /portfolio/edis/tpin          → generate_tpin (Dhan only)
# POST /portfolio/edis/authorize     → initiate_edis
# GET  /portfolio/edis/status        → check_edis_status
# GET  /portfolio/funds              → get_fund_limits (detailed)
# POST /portfolio/charges/estimate   → estimate_charges
```

**Register in `backend/main.py`:**
```python
from backend.api.portfolio import portfolio_router
app.include_router(portfolio_router, prefix="/api", dependencies=[Depends(require_auth)])
```

---

### 5. NEW `frontend/src/services/queries/usePortfolio.ts`

```typescript
export function useHoldings() {
    return useQuery<Holding[]>({
        queryKey: ['portfolio', 'holdings'],
        queryFn: async () => { const r = await api.get('/portfolio/holdings'); return r.data; },
        staleTime: 30000,
    });
}

export function useHoldingsValue() { ... }
export function useFundLimits() { ... }
export function useEDISStatus(isin?: string) { ... }
export function useEstimateCharges() { return useMutation<...>(...); }
```

---

### 6. EDIT `frontend/src/pages/Dashboard.tsx` or NEW `frontend/src/pages/Portfolio.tsx`

**Add Portfolio page (or integrate into Dashboard):**

- **Holdings Tab**: Table with symbol, qty, avg price, LTP, P&L, EDIS status badge
  - "Authorize" button per holding that needs EDIS
- **Funds Tab**: Available balance, margins used, collateral, opening balance
  - Pie chart showing margin utilization
- **Charges Calculator**: Input trade details → show itemized charges breakdown
  - Brokerage, STT, exchange charges, GST, SEBI, stamp duty

---

## Tests to Write

### File: `tests/test_portfolio_ops.py`

```
test_get_holdings_value_calculation
test_get_holdings_value_empty
test_edis_not_supported_raises
test_charges_estimate_not_supported_raises
test_paper_broker_holdings_empty
test_paper_broker_fund_limits
```

---

## Verification Checklist

- [ ] `EDISStatus` and `ChargesEstimate` models added to `base.py`
- [ ] `initiate_edis`, `check_edis_status`, `generate_tpin`, `estimate_charges`, `get_holdings_value` methods added
- [ ] Dhan: EDIS (T-PIN, form, inquiry) implemented
- [ ] Zerodha: Holdings auth + charges estimation implemented
- [ ] Portfolio API with 7 endpoints registered
- [ ] Frontend hooks for holdings, funds, EDIS, charges
- [ ] Frontend page/tab showing holdings with EDIS status
- [ ] `pytest tests/ -q` passes with 0 failures
