# POC 06 — Futures & Options (F&O) Automation
## Greeks-Aware Strategy Selection, Margin Management, Expiry-Driven Execution

**Implementation Order: SIXTH — Most complex instrument. Requires 01–03.**
**Scope: backend/fo/ (new module)**

---

## 1. PURPOSE

F&O is not just "leveraged intraday". It is a completely different instrument class
with its own pricing model (Black-Scholes), time decay (Theta), volatility sensitivity
(Vega), and expiry calendar constraints. The agent must understand Greeks, IV rank,
expiry cycles, and margin requirements before deploying any capital here.

Used for: hedging existing equity positions, generating income (premium selling),
directional bets with defined risk (option buying), and index-level exposure.

---

## 2. INSTRUMENTS COVERED

```python
FO_INSTRUMENTS = {
    "nifty_futures":    "NIFTY (lot size 25)",
    "banknifty_futures":"BANKNIFTY (lot size 15)",
    "stock_futures":    "F&O eligible stocks (Nifty 500 F&O list)",
    "nifty_options":    "Weekly + Monthly NIFTY calls and puts",
    "banknifty_options":"Weekly + Monthly BANKNIFTY calls and puts",
    "stock_options":    "Monthly options on large-cap F&O stocks",
}

EXPIRY_CALENDAR = {
    "nifty_weekly":    "Every Thursday",
    "banknifty_weekly":"Every Wednesday",
    "monthly":         "Last Thursday of each month",
}
```

---

## 3. OPTIONS STRATEGY SELECTION MATRIX

```python
OPTIONS_STRATEGY_MATRIX = {
    # (regime,          vix_range,  bias)         → strategy
    ("trending_up",    (0, 15),    "bullish"):    "long_call",
    ("trending_up",    (0, 15),    "neutral"):    "bull_call_spread",
    ("trending_down",  (0, 15),    "bearish"):    "long_put",
    ("trending_down",  (0, 15),    "neutral"):    "bear_put_spread",
    ("ranging",        (0, 18),    "neutral"):    "short_strangle",   # premium selling
    ("ranging",        (0, 18),    "bullish"):    "covered_call",     # if holding equity
    ("volatile",       (18, 30),   "neutral"):    "iron_condor",      # range-bound with defined risk
    ("volatile",       (30, 99),   "neutral"):    "long_straddle",    # directional but VIX driven
    ("volatile",       (30, 99),   "bearish"):    "long_put",
    ("any",            (0, 99),    "hedge"):      "protective_put",   # portfolio hedge
}
```

### 3.1 Strategy Definitions

```python
STRATEGY_SPECS = {
    "long_call": {
        "legs":    [("BUY", "CE", "ATM+1")],     # Slightly OTM call
        "rationale": "Bullish with defined risk",
        "max_loss":  "premium paid",
        "max_gain":  "unlimited",
        "greek_target": {"delta": 0.4, "theta": "negative (acceptable)"},
        "hold_until": "75% gain or 50% loss of premium OR 1 day before expiry",
    },

    "bull_call_spread": {
        "legs":    [("BUY", "CE", "ATM"), ("SELL", "CE", "ATM+2")],
        "rationale": "Defined risk, lower cost, capped gain",
        "max_loss":  "net premium paid",
        "max_gain":  "spread width - net premium",
        "greek_target": {"delta": 0.25, "theta": "near-neutral"},
    },

    "short_strangle": {
        "legs":    [("SELL", "CE", "OTM+2"), ("SELL", "PE", "OTM-2")],
        "rationale": "Collect premium in low-VIX ranging market",
        "max_loss":  "unlimited (must have hard SL)",
        "max_gain":  "premium collected",
        "greek_target": {"delta": "near 0", "theta": "positive (desired)"},
        "exit_rule":    "Close if combined position loses 2× premium collected",
        "iv_condition": "Only when IV Rank < 30 (low IV = cheap options to buy back)",
    },

    "iron_condor": {
        "legs": [
            ("SELL", "CE", "OTM+2"), ("BUY", "CE", "OTM+4"),
            ("SELL", "PE", "OTM-2"), ("BUY", "PE", "OTM-4"),
        ],
        "rationale": "Limited risk premium collection in volatile range-bound market",
        "max_loss":  "spread width - net premium",
        "max_gain":  "net premium collected",
        "greek_target": {"delta": "near 0", "theta": "positive", "gamma": "low"},
        "iv_condition": "IV Rank 30–60 (elevated IV = rich premium)",
        "exit_rule":    "Close when 50% of max profit achieved",
    },

    "long_straddle": {
        "legs":    [("BUY", "CE", "ATM"), ("BUY", "PE", "ATM")],
        "rationale": "Profit from big move in either direction (VIX spike events)",
        "max_loss":  "total premium paid",
        "max_gain":  "unlimited",
        "iv_condition": "Only when IV Rank < 25 (cheap straddle before expected event)",
        "hold_until": "Event occurs (results/RBI/Budget) then close",
    },

    "protective_put": {
        "legs":    [("BUY", "PE", "ATM-1")],     # Slightly OTM put
        "rationale": "Hedge existing equity position; like insurance",
        "sizing":  "1 put per 75 shares (Nifty lot = 25, hedge 3 lots for 75 shares)",
        "hold":    "Until hedge no longer needed or equity SL triggered",
    },
}
```

---

## 4. GREEKS MANAGEMENT

### 4.1 Portfolio-Level Greeks Targets

```python
GREEKS_LIMITS = {
    # Delta: directional exposure (1 delta = 1 share equivalent)
    "net_delta_max":      50,    # Max 50 shares equivalent net exposure
    "net_delta_min":     -50,

    # Theta: daily time decay (positive = earning; negative = paying)
    "theta_target":     "positive or near-zero",
    "theta_min":        -500,    # Don't bleed more than ₹500/day in theta

    # Vega: volatility sensitivity (positive = profits from VIX rise)
    "vega_max":          2000,   # Max ₹2000 gain per 1% VIX rise
    "vega_min":         -2000,

    # Gamma: rate of delta change (high gamma = risky near expiry)
    "gamma_limit_near_expiry": "reduce all gamma-heavy positions 2 DTE",
}
```

### 4.2 IV Rank & Percentile (Key Decision Input)

```python
def compute_iv_rank(symbol: str, current_iv: float, lookback_days: int = 252) -> float:
    """
    IV Rank = (current_IV - 52w_low_IV) / (52w_high_IV - 52w_low_IV) × 100

    IV Rank  0–30:  Low IV → Prefer option BUYING strategies
    IV Rank 30–60:  Normal → Both buying and selling work
    IV Rank 60–100: High IV → Prefer option SELLING (premium collection)
    """
    hist_ivs  = get_historical_iv(symbol, lookback_days)
    iv_52w_lo = min(hist_ivs)
    iv_52w_hi = max(hist_ivs)
    return (current_iv - iv_52w_lo) / (iv_52w_hi - iv_52w_lo) * 100

# This single number determines buy vs sell strategy choice.
```

---

## 5. STRIKE SELECTION LOGIC

```python
def select_strike(
    spot_price:   float,
    expiry_date:  date,
    option_type:  str,       # "CE" | "PE"
    position:     str,       # "ATM" | "OTM+1" | "OTM+2" etc.
) -> float:
    """
    ATM    = nearest strike to spot
    OTM+1  = 1 strike OTM (CE: above spot; PE: below spot)
    OTM+2  = 2 strikes OTM
    ITM-1  = 1 strike ITM

    Delta guideline:
      ATM ≈ 0.50 delta
      OTM+1 ≈ 0.35 delta
      OTM+2 ≈ 0.20 delta
    """
    dte = (expiry_date - date.today()).days
    # Use wider strikes when DTE > 7 (more time = wider ranges expected)
    step_multiplier = 1 if dte <= 7 else 2

    if option_type == "CE":
        otm_offset = int(position.replace("OTM+", "").replace("ATM", "0")) if "OTM" in position else 0
        return round_to_strike(spot_price + otm_offset * STRIKE_GAP * step_multiplier)
    # ... analogous for PE
```

---

## 6. EXPIRY-AWARE POSITION MANAGEMENT

```python
EXPIRY_RULES = {
    # 7+ DTE: Normal management
    "dTE_gt_7": {
        "trailing_sl": "50% of premium paid",
        "target_exit": "75% of max profit",
        "add_positions": True,
    },

    # 3–7 DTE: Heightened caution
    "dTE_3_to_7": {
        "no_new_short_gamma": True,    # Don't sell new options (gamma risk high)
        "tighten_sl": "30% of remaining premium",
        "close_far_otm": True,         # Close any position < 5% of max value
    },

    # 1–2 DTE: Aggressive management
    "dTE_1_to_2": {
        "close_all_short_options": True,  # Don't hold short options into expiry
        "hold_long_options_only_if": "ITM or near ATM with profit",
        "theta_bleed_too_fast": True,
    },

    # Expiry day (DTE = 0)
    "dTE_0": {
        "close_all_by": "14:00 IST",   # No positions into expiry settlement
        "exercise_itm_longs": False,   # Cash-settled in India; auto-handled
    },
}
```

---

## 7. MARGIN MANAGEMENT

```python
MARGIN_WORKFLOW = {
    "pre_trade_check": {
        "fetch_span_margin": True,   # SPAN + Exposure margin from broker
        "free_margin_required": 1.3, # Maintain 30% buffer above SPAN requirement
    },

    "intraday_monitoring": {
        "check_every": "5 min",
        "margin_utilization_alert": 0.70,  # Alert at 70% utilization
        "margin_call_action":       0.85,  # Close cheapest position at 85%
    },

    "overnight_f&o": {
        "allowed": True,
        "overnight_margin_extra": 0.50,  # NSE requires 50% extra for overnight
        "max_overnight_positions": 3,
        "hedge_required": True,          # Naked overnight short options not allowed
    },
}
```

---

## 8. FUTURES USAGE RULES

```python
FUTURES_RULES = {
    # Futures used for:
    "uses": [
        "directional_bet_with_leverage",  # vs options for defined risk trades
        "hedging_equity_portfolio",       # short futures to hedge long equity
        "arbitrage",                      # spot-futures spread when > 0.5% premium
    ],

    "sizing": {
        "max_lots":      2,          # Never more than 2 lots per position
        "margin_pct":    0.15,       # 15% of F&O bucket per futures position
        "use_stop_loss": True,       # Hard SL always; futures have unlimited loss
        "trailing_sl_method": "atr", # Same as intraday (1.5× ATR)
    },

    "avoid": [
        "holding_futures_into_expiry_week_without_rollover_plan",
        "naked_short_futures_without_hedge",
        "futures_on_illiquid_stocks",    # only Nifty/BankNifty/large-caps
    ],
}
```

---

## 9. F&O RESEARCH PIPELINE

```
DAILY 07:30   FO Pre-Market Assessment
               ├── Fetch: India VIX (yfinance ^INDIAVIX)
               ├── Compute: IV Rank for Nifty, BankNifty, top F&O stocks
               ├── Fetch: Options chain data (OI, volume, PCR)
               ├── Compute: Put-Call Ratio (PCR) — sentiment indicator
               │   PCR > 1.2 → oversold (potential bounce)
               │   PCR < 0.8 → overbought (potential fall)
               ├── Identify: Max pain level (where most OI expires worthless)
               ├── Select: Strategy from matrix (regime × VIX × bias)
               └── Create: Execution plan (strike, expiry, lots, SL)
```

### 9.1 Options Chain Analysis

```python
def analyze_options_chain(symbol: str, expiry: date) -> dict:
    """
    Key metrics derived from options chain:
    - PCR (Put-Call Ratio): total put OI / total call OI
    - Max Pain: strike where total OI loss is minimized at expiry
    - Support/Resistance via OI: high OI = strong support (PE) or resistance (CE)
    - Unusual activity: volume > 3× OI = institutional positioning
    """
    chain = fetch_options_chain(symbol, expiry)

    pcr = chain["put_oi"].sum() / chain["call_oi"].sum()
    max_pain = compute_max_pain(chain)
    support_strikes  = chain.nlargest(3, "put_oi")["strike"].tolist()
    resistance_strikes = chain.nlargest(3, "call_oi")["strike"].tolist()

    return {
        "pcr": round(pcr, 2),
        "max_pain": max_pain,
        "support": support_strikes,
        "resistance": resistance_strikes,
        "iv_skew": chain["call_iv"].mean() - chain["put_iv"].mean(),
    }
```

---

## 10. COMPONENT MAP

```
backend/fo/
├── __init__.py
├── strategy_selector.py    # Matrix-based strategy selection
├── strike_selector.py      # ATM/OTM strike computation
├── greeks_engine.py        # Real-time Greeks monitoring
├── iv_calculator.py        # IV Rank + IV Percentile
├── options_chain.py        # Chain fetch, PCR, max pain, OI walls
├── expiry_manager.py       # DTE-based position rules
├── margin_monitor.py       # Real-time margin utilization
├── futures_manager.py      # Futures-specific logic
├── fo_risk_manager.py      # F&O-specific risk checks
└── models.py               # FoPosition, OptionsChain, Greeks dataclasses

backend/core/
└── scheduler.py            # Add: fo_morning_scan (07:30), expiry_check (09:00, 13:00)
```

---

## 11. TOKEN USAGE

```
OPERATION                              TOKENS
──────────────────────────────────────────────
VIX fetch + IV Rank computation        0
Options chain analysis (PCR, max pain) 0
Greeks computation                     0
Strategy selection matrix              0
Strike selection                       0
Margin checks                          0
──────────────────────────────────────────────
LLM calls in F&O session               0
(No LLM needed — all quantitative)
──────────────────────────────────────────────
```
