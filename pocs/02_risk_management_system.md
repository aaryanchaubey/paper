# POC 02 — Risk Management System
## Portfolio-Level Risk Governance Across All Strategies

**Implementation Order: SECOND — Governs all capital deployment.**
**Scope: backend/core/risk_manager.py (extend) + backend/core/circuit_breaker.py (new)**

---

## 1. PURPOSE

Risk management is not a per-trade afterthought — it is the system's immune system.
Every signal from every strategy passes through this layer before a single rupee is
committed. The system enforces limits at three levels simultaneously:
per-trade, per-strategy-bucket, and total portfolio.

---

## 2. RISK HIERARCHY

```
LEVEL 1 — Per Trade
  ├── Analysis-based initial SL (set by strategy logic)
  ├── Minimum confidence threshold (> 0.55)
  ├── Maximum position size (% of bucket capital)
  └── Margin availability check (for F&O)

LEVEL 2 — Per Strategy Bucket
  ├── Intraday bucket max daily loss: 0.25% of intraday capital
  ├── Swing bucket max weekly loss:   2.0% of swing capital
  ├── F&O bucket max expiry loss:     3.0% of F&O capital
  └── LT bucket: no daily limit (reviewed monthly)

LEVEL 3 — Total Portfolio
  ├── Total daily loss circuit breaker: 0.50% of total capital
  ├── Max open positions across all strategies: configurable
  ├── Max sector concentration: 40% of deployed capital
  └── Max single-stock exposure: 15% of total capital
```

---

## 3. PER-TRADE RISK FRAMEWORK

### 3.1 Stop Loss Philosophy

```
RULE: Initial SL is set by ANALYSIS, never by % of daily loss cap.

Why: Market microstructure causes 0.1–0.3% noise on every stock.
     A SL calculated from "I can only lose 0.25% today" would be
     triggered by normal fluctuation in the first 10 minutes.

Instead:
  ORB:       SL = opposite end of opening range
  VWAP:      SL = price that invalidates VWAP thesis (prev swing)
  Momentum:  SL = 1.5× ATR below entry (for long)
  Swing:     SL = below key support / consolidation base
  F&O:       SL = based on options premium decay + delta threshold
  LT:        SL = below 200 DMA or fundamental thesis breaks
```

### 3.2 Kelly-Inspired Position Sizing

```python
def compute_position_size(
    bucket_capital:    float,    # capital allocated to this strategy bucket
    entry_price:       float,
    stop_loss:         float,
    confidence:        float,    # 0.0–1.0 from strategy signal
    intel_score:       float,    # 0–100 from intelligence pipeline
    regime:            str,      # trending/ranging/volatile
    daily_loss_used:   float,    # % of bucket capital already lost today
) -> int:
    """
    Risk amount = f(regime, confidence, intel) × bucket_capital
    Quantity    = risk_amount / sl_distance_per_share
    """
    REGIME_BASE_RISK = {
        "trending_up":   0.020,   # 2% of bucket per trade
        "trending_down": 0.020,
        "ranging":       0.012,
        "volatile":      0.007,
    }

    base = REGIME_BASE_RISK.get(regime, 0.012)

    # Scale: confidence 0.55–1.0 → 0.55–1.0 multiplier
    conf_factor  = confidence

    # Scale: intel 60–100 → 0.75–1.0 multiplier
    intel_factor = 0.75 + (max(0, intel_score - 60) / 40 * 0.25)

    risk_pct = base * conf_factor * intel_factor

    # Never risk more than half of remaining daily budget
    remaining    = 0.0025 - daily_loss_used          # bucket daily limit
    max_from_budget = (remaining / 2) * bucket_capital

    risk_amount  = min(bucket_capital * risk_pct, max_from_budget)
    sl_distance  = abs(entry_price - stop_loss)

    if sl_distance == 0:
        return 0

    return max(1, int(risk_amount / sl_distance))
```

---

## 4. DAILY CIRCUIT BREAKER (Real-Time)

```python
class CircuitBreaker:
    """
    Monitors real-time P&L against daily loss limits.
    Called on every position update (1-min monitor job).
    """

    THRESHOLDS = {
        "defensive":   0.0015,   # 0.15% → reduce aggression
        "monitor":     0.0020,   # 0.20% → no new entries
        "halt":        0.0025,   # 0.25% → close all, stop for day
    }

    async def check(self, mode: str) -> CircuitState:
        capital     = await self._get_current_capital(mode)
        daily_loss  = await self._get_daily_loss(mode)    # negative number
        loss_pct    = abs(daily_loss) / capital

        if loss_pct >= self.THRESHOLDS["halt"]:
            await self._halt(mode)
            return CircuitState.HALTED

        elif loss_pct >= self.THRESHOLDS["monitor"]:
            await self._set_mode(mode, "monitor_only")
            return CircuitState.MONITOR_ONLY

        elif loss_pct >= self.THRESHOLDS["defensive"]:
            await self._set_mode(mode, "defensive")
            return CircuitState.DEFENSIVE

        return CircuitState.NORMAL

    async def _halt(self, mode: str) -> None:
        """Close all open positions and block new signals for the day."""
        # 1. Close all open trades at market
        # 2. Set a DB flag: trading_halted_today = True
        # 3. Broadcast circuit_breaker event via WebSocket
        # 4. Log with reason + timestamp

    # State transitions:
    # NORMAL → DEFENSIVE: VWAP only, max 1 open position, position size × 0.5
    # DEFENSIVE → MONITOR: No new entries; manage existing with tight trailing SL
    # MONITOR → HALTED:   Close everything; no new trades until next day
```

---

## 5. PORTFOLIO-LEVEL RISK MONITORING

### 5.1 Sector Concentration

```python
def check_sector_concentration(
    open_positions: list[Position],
    new_symbol:     str,
    new_quantity:   int,
    new_price:      float,
) -> tuple[bool, str]:
    """
    Prevents betting the portfolio on one sector.
    Max 40% of deployed capital in any single sector.
    """
    SECTOR_MAP = {
        "RELIANCE": "Energy", "ONGC": "Energy", "IOC": "Energy",
        "HDFCBANK": "Banking", "ICICIBANK": "Banking", "AXISBANK": "Banking",
        "TCS": "IT", "INFY": "IT", "WIPRO": "IT",
        # ... full mapping in constants.py
    }
    sector_exposure = defaultdict(float)
    total_deployed  = sum(p.quantity * p.ltp for p in open_positions)

    for pos in open_positions:
        sector = SECTOR_MAP.get(pos.symbol, "Other")
        sector_exposure[sector] += pos.quantity * pos.ltp

    new_sector = SECTOR_MAP.get(new_symbol, "Other")
    new_value  = new_quantity * new_price
    new_pct    = (sector_exposure[new_sector] + new_value) / (total_deployed + new_value)

    if new_pct > 0.40:
        return False, f"Sector {new_sector} would reach {new_pct:.1%} (max 40%)"
    return True, "ok"
```

### 5.2 Correlation-Based Position Limit

```python
async def check_correlation_risk(
    symbol:          str,
    open_symbols:    list[str],
    threshold:       float = 0.80,
) -> tuple[bool, str]:
    """
    Prevents adding a position in a stock highly correlated (>0.80)
    with an existing open position. Prevents hidden concentration.
    Uses 60-day daily return correlation.
    """
    # Correlation matrix computed weekly, cached for the week
    corr_matrix = await self._get_cached_correlation_matrix()

    for open_sym in open_symbols:
        if corr_matrix.get((symbol, open_sym), 0) > threshold:
            return False, f"{symbol} is {threshold:.0%} correlated with open {open_sym}"
    return True, "ok"
```

### 5.3 Margin Safety (F&O)

```python
MARGIN_RULES = {
    "min_free_margin_pct":  0.30,   # always keep 30% of F&O capital as free margin
    "margin_call_threshold": 0.15,  # if free margin < 15% → close cheapest position
    "overnight_margin_pct":  0.50,  # before 15:00, ensure 50% free for overnight risk
}
```

---

## 6. VALUE AT RISK (VaR)

```python
def compute_portfolio_var(
    positions:    list[Position],
    confidence:   float = 0.95,
    horizon_days: int   = 1,
) -> float:
    """
    Historical VaR using 252-day daily returns.
    Parametric approach: assumes normal distribution.

    Returns: maximum expected loss (in ₹) at given confidence level.
    """
    import numpy as np

    portfolio_returns = []
    for pos in positions:
        # Fetch 252-day returns from DB / cache
        returns    = pos.daily_returns_series   # pd.Series
        weight     = (pos.quantity * pos.ltp) / total_portfolio_value
        portfolio_returns.append(returns * weight)

    combined  = sum(portfolio_returns)
    mean_r    = combined.mean()
    std_r     = combined.std()
    z_score   = 1.645 if confidence == 0.95 else 2.326  # 95% or 99%

    var_1d    = (mean_r - z_score * std_r) * total_portfolio_value
    var_n     = var_1d * np.sqrt(horizon_days)

    return abs(var_n)   # positive number representing potential loss
```

---

## 7. RISK SIGNAL VALIDATION FLOW

```
Strategy Signal
      │
      ▼
  [1] Confidence ≥ 0.55?          NO → Reject: "low confidence"
      │ YES
      ▼
  [2] Circuit breaker state?
      ├─ HALTED → Reject: "daily halt active"
      ├─ MONITOR_ONLY → Reject: "monitor mode"
      ├─ DEFENSIVE → Allow only VWAP signals, reduce size × 0.5
      └─ NORMAL → Continue
      │
      ▼
  [3] Max positions reached?       YES → Reject: "position limit"
      │ NO
      ▼
  [4] Sector concentration OK?     NO → Reject: "sector limit"
      │ YES
      ▼
  [5] Correlation risk OK?         NO → Reject: "correlation limit"
      │ YES
      ▼
  [6] Margin available (F&O)?      NO → Reject: "insufficient margin"
      │ YES
      ▼
  [7] Single-stock exposure < 15%? NO → Reduce quantity to fit
      │
      ▼
  Compute final quantity via Kelly sizing
      │
      ▼
  APPROVED → OrderManager
```

---

## 8. RISK SETTINGS (DB-Configurable)

```python
RISK_DEFAULTS = {
    # Per-trade
    "min_signal_confidence":     0.55,
    "max_positions_intraday":    5,
    "max_positions_swing":       8,
    "max_positions_fo":          4,
    "max_single_stock_pct":      0.15,   # 15% of total capital
    "max_sector_pct":            0.40,   # 40% of deployed capital
    "max_correlation":           0.80,   # 80% correlation threshold

    # Daily limits per bucket
    "intraday_daily_loss_pct":   0.0025, # 0.25%
    "swing_weekly_loss_pct":     0.020,  # 2.0%
    "fo_expiry_loss_pct":        0.030,  # 3.0%
    "total_daily_loss_pct":      0.005,  # 0.50% total portfolio

    # F&O margin
    "min_free_margin_pct":       0.30,
}
```

---

## 9. COMPONENT MAP

```
backend/core/
├── risk_manager.py         ← extend existing (add portfolio checks)
├── circuit_breaker.py      ← new (real-time daily loss monitor)
├── var_calculator.py       ← new (portfolio VaR)
├── sector_mapper.py        ← new (symbol → sector mapping)
├── correlation_engine.py   ← new (weekly correlation matrix)
└── margin_monitor.py       ← new (F&O margin checks)
```

---

## 10. REAL-TIME RISK DASHBOARD (WebSocket Events)

```
Event: "risk_status"
Payload: {
  "circuit_state":     "NORMAL|DEFENSIVE|MONITOR|HALTED",
  "daily_loss_pct":    float,
  "portfolio_var":     float,
  "positions_open":    int,
  "sector_exposure":   { "Banking": 0.22, "IT": 0.18, ... },
  "margin_free_pct":   float,   # F&O only
  "alerts":            list[str],
}
Frequency: every 1 min during market hours
```
