# POC 03 — Capital Division & Portfolio Allocation Engine
## Agent Brain Decides Where Money Goes — Dynamically

**Implementation Order: THIRD — Capital must be divided before strategies deploy.**
**Scope: backend/core/capital_allocator.py (new)**

---

## 1. PURPOSE

The agent does not split capital 25/25/25/25 and call it done. It observes
market regime, strategy performance history, risk state, and time of year to
decide in real-time how much of the total capital is available to each bucket.
This is the portfolio brain.

---

## 2. CAPITAL BUCKETS

```
TOTAL CAPITAL (100%)
│
├── INTRADAY BUCKET      (default: 30%)
│   └── Trades closed same day. ORB, VWAP, Momentum, Supertrend, etc.
│
├── SWING BUCKET         (default: 35%)
│   └── Positions held 3 days to 6 weeks. Technical + fundamental.
│
├── F&O BUCKET           (default: 20%)
│   └── Futures and options. Higher leverage. Margin-based.
│
├── LONG-TERM BUCKET     (default: 10%)
│   └── Buy and hold 6 months to years. Fundamental research.
│
└── CASH RESERVE         (default: 5%)
    └── Never deployed. Emergency buffer. Not negotiable.
```

---

## 3. DYNAMIC REBALANCING TRIGGERS

The allocation percentages are NOT fixed. The agent recalculates them
on the following triggers:

```python
REBALANCING_TRIGGERS = {

    "daily_at_0600": {
        "reason": "Pre-market assessment using Intel score and regime",
        "action": "Recompute allocations for today",
    },

    "regime_change": {
        "reason": "Market regime shifts (trending → volatile etc.)",
        "action": "Immediate rebalance — volatile regime shrinks intraday/FO",
    },

    "bucket_drawdown_5pct": {
        "reason": "Any bucket loses 5% of its allocated capital",
        "action": "Reduce that bucket by 20%; add to cash reserve",
    },

    "bucket_gain_10pct": {
        "reason": "Any bucket gains 10% — compound profits",
        "action": "Take 30% of gains to cash, reinvest 70% in same bucket",
    },

    "monthly_topup": {
        "reason": "₹1000/month topup received (existing feature)",
        "action": "Allocate to lowest-performing bucket to rebalance",
    },

    "eod_rebalance": {
        "reason": "End of day — intraday bucket fully liquidated",
        "action": "Unused intraday capital reallocated proportionally",
    },
}
```

---

## 4. ALLOCATION DECISION LOGIC

```python
class CapitalAllocator:

    BASE_ALLOCATION = {
        "intraday":  0.30,
        "swing":     0.35,
        "fo":        0.20,
        "longterm":  0.10,
        "reserve":   0.05,   # immutable
    }

    def compute_allocation(
        self,
        total_capital:    float,
        regime:           str,
        vix:              float,
        strategy_perf:    dict[str, float],  # 30-day Sharpe per bucket
        drawdown_state:   dict[str, float],  # current drawdown per bucket
    ) -> dict[str, float]:

        alloc = dict(self.BASE_ALLOCATION)   # start from base

        # --- Regime Adjustment ---
        if regime == "volatile":
            # Volatile markets: reduce intraday + F&O, increase cash
            alloc["intraday"] -= 0.10
            alloc["fo"]       -= 0.05
            alloc["reserve"]  += 0.15

        elif regime == "trending_up":
            # Strong trend: maximize intraday and swing
            alloc["intraday"] += 0.05
            alloc["swing"]    += 0.05
            alloc["reserve"]  -= 0.10

        elif regime == "ranging":
            # Ranging: VWAP (intraday) and options premium selling (F&O)
            alloc["intraday"] += 0.05
            alloc["fo"]       += 0.05
            alloc["swing"]    -= 0.10

        # --- VIX Adjustment ---
        if vix > 25:
            # High fear → flight to safety; reduce aggressive buckets
            reduction = 0.10
            alloc["fo"]       -= reduction * 0.6
            alloc["intraday"] -= reduction * 0.4
            alloc["reserve"]  += reduction

        # --- Performance-Based Adjustment ---
        # Bucket with highest 30-day Sharpe gets +5%; lowest gets -5%
        if strategy_perf:
            best   = max(strategy_perf, key=strategy_perf.get)
            worst  = min(strategy_perf, key=strategy_perf.get)
            if strategy_perf[best] > 1.0:    # Sharpe > 1 = worthy
                alloc[best]  = min(alloc[best]  + 0.05, 0.50)
                alloc[worst] = max(alloc[worst] - 0.05, 0.05)

        # --- Drawdown Penalty ---
        for bucket, dd_pct in drawdown_state.items():
            if dd_pct > 0.05:   # bucket in 5%+ drawdown
                reduction = min(dd_pct * 0.5, 0.10)   # reduce proportionally
                alloc[bucket]    -= reduction
                alloc["reserve"] += reduction

        # --- Normalize to 100% ---
        alloc["reserve"] = 0.05   # reserve is always exactly 5%
        active_total = 1.0 - 0.05
        active_alloc = {k: v for k, v in alloc.items() if k != "reserve"}
        total_active = sum(active_alloc.values())
        if total_active > 0:
            for k in active_alloc:
                alloc[k] = active_alloc[k] / total_active * active_total

        return {k: round(v * total_capital, 2) for k, v in alloc.items()}
```

---

## 5. INTRADAY CAPITAL RECYCLING

```
09:30  Intraday bucket = ₹X available

09:45  Trade 1 opened: ₹Y allocated
       Remaining available: ₹(X - Y)

11:30  Trade 1 closed: ₹Y + profit returned to bucket
       Available: ₹(X - Y + profit)
       → Available capital immediately re-deployable for next signal

15:15  All intraday positions closed
       Remaining intraday capital → returned to pool

06:00 (next day) → Re-assess and reallocate from pool
```

---

## 6. CAPITAL FLOW ACROSS BUCKETS

```python
CROSS_BUCKET_RULES = {
    # Rule: Intraday never borrows from Swing or LT
    "intraday_isolated": True,

    # Rule: Swing can borrow up to 10% from LT if high-conviction setup
    "swing_can_borrow_from_lt": 0.10,

    # Rule: F&O margin requirement triggers → pull from swing (not intraday)
    "fo_margin_call_source": "swing",

    # Rule: LT bucket only receives new capital; never sells to fund other buckets
    "lt_one_way": True,

    # Rule: Reserve is never touched by any strategy
    "reserve_untouchable": True,
}
```

---

## 7. CAPITAL STATE MODEL

```python
@dataclass
class CapitalState:
    mode:           str        # "paper" | "live"
    total_capital:  float
    timestamp:      datetime

    # Bucket allocations (target ₹)
    intraday_target:  float
    swing_target:     float
    fo_target:        float
    lt_target:        float
    reserve:          float

    # Bucket actuals (what is actually deployed)
    intraday_deployed:  float   # sum of open intraday positions
    swing_deployed:     float
    fo_deployed:        float   # current margin utilized
    lt_deployed:        float   # market value of LT holdings

    # Bucket available (target - deployed)
    @property
    def intraday_available(self) -> float:
        return self.intraday_target - self.intraday_deployed

    # Drawdown per bucket
    intraday_drawdown_pct:  float
    swing_drawdown_pct:     float
    fo_drawdown_pct:        float
    lt_drawdown_pct:        float
```

---

## 8. AGENT DECISION OUTPUT (logged + cached)

```json
{
  "date": "2025-07-01",
  "mode": "paper",
  "regime": "trending_up",
  "vix": 14.2,
  "total_capital": 125000.00,
  "allocation": {
    "intraday":  37500.00,
    "swing":     43750.00,
    "fo":        25000.00,
    "longterm":  12500.00,
    "reserve":    6250.00
  },
  "adjustment_reasons": [
    "trending_up regime: intraday +5%, swing +5%",
    "swing Sharpe(1.42) best performer: +5%",
    "fo drawdown 3.2%: no penalty yet"
  ]
}
```

---

## 9. COMPONENT MAP

```
backend/core/
├── capital_allocator.py       ← new (allocation logic)
├── capital_state.py           ← new (CapitalState dataclass + DB persistence)
└── bucket_monitor.py          ← new (real-time deployed vs available tracking)

backend/db/models.py
└── CapitalAllocation          ← new DB model (daily allocation record)
```

---

## 10. CAPITAL DASHBOARD (WebSocket)

```
Event: "capital_state"
Payload: {
  "total":   125000.00,
  "buckets": {
    "intraday":  { "target": 37500, "deployed": 12000, "available": 25500, "pnl_today": +340 },
    "swing":     { "target": 43750, "deployed": 38000, "available":  5750, "pnl_week":  +890 },
    "fo":        { "target": 25000, "deployed": 18000, "available":  7000, "pnl_expiry": -200 },
    "longterm":  { "target": 12500, "deployed": 11000, "available":  1500, "pnl_total": +2100 },
    "reserve":   { "target":  6250, "deployed":     0, "available":  6250 }
  }
}
Frequency: every 5 min
```
