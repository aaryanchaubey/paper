# POC 04 — Intraday Fully Automated Trading
## Zero-Touch Bell-to-Bell Execution with Trailing SL + Target

**Implementation Order: FOURTH — Core intraday engine. Builds on 01, 02, 03.**
**Scope: backend/strategies/ + backend/core/trailing_manager.py**

---

## 1. CURRENT STRATEGIES (Implemented)

| Strategy | Logic | Entry Window | Daily Limit | SL Basis |
|----------|-------|-------------|-------------|---------|
| **ORB** | 15-min opening range breakout + volume confirm | 9:30–10:15 | 3 trades | Opposite end of range |
| **VWAP** | Price deviates ≥0.5% from VWAP → fade it | 9:30–15:15 | 5 trades | 1% from entry |
| **Momentum** | Gap ≥0.5% + RSI ≥60 + volume 2× → ride it | 9:30–11:00 | 4 trades | 1.5× ATR |

**Gaps in current implementation (all addressed in this POC):**
- Fixed SL/target → replaced with trailing SL + adaptive target
- No regime awareness → strategy selection matrix added
- No pre-market intelligence → Intel pipeline (POC 01) feeds stock selection
- No daily circuit breaker → Risk system (POC 02) enforces it
- Strategies work in isolation → Engine coordinates via execution plan

---

## 2. STRATEGIES TO ADD (Intraday)

| Strategy | Signal | Window | Edge Over Existing |
|----------|--------|--------|--------------------|
| **Supertrend Flip** | Direction change +1↔-1 | 9:30–14:00 | Catches sustained trend early |
| **MACD Pullback** | Histogram shrinks in trend direction | 10:00–14:00 | Low-risk continuation entry |
| **Bollinger Squeeze** | Band width contracts → volatility expansion | Any | Predicts big moves before they happen |
| **Heikin-Ashi Reversal** | HA color flip after 3+ same-color bars | 9:45–13:00 | Smoothed signal, fewer whipsaws |
| **Institutional Level Break** | PDH/PDL/Weekly pivot break + volume | 10:00–15:00 | Institutions defend these levels |

---

## 3. MARKET REGIME DETECTION (Pre-Market, No LLM)

```python
def detect_regime(nifty_daily: pd.DataFrame, vix: float, sgx_pct: float) -> str:
    adx        = TechnicalIndicators.adx(nifty_daily, period=14)["adx"].iloc[-1]
    return_5d  = (nifty_daily["close"].iloc[-1] / nifty_daily["close"].iloc[-6] - 1) * 100
    rsi        = TechnicalIndicators.rsi(nifty_daily["close"]).iloc[-1]

    if vix > 25:
        return "volatile"
    elif adx > 25 and return_5d > 1.5:
        return "trending_up"
    elif adx > 25 and return_5d < -1.5:
        return "trending_down"
    else:
        return "ranging"
```

---

## 4. STRATEGY SELECTION MATRIX

```python
STRATEGY_PRIORITY = {
    # (regime,         bias)       → [primary,         fallback_11am,  fallback_1pm]
    ("trending_up",   "bullish"):  ["ORB",             "Momentum",     "Supertrend"],
    ("trending_up",   "neutral"):  ["ORB",             "MACD_Pullback","Momentum"],
    ("trending_down", "bearish"):  ["ORB",             "Momentum",     "Supertrend"],
    ("ranging",       "bullish"):  ["VWAP",            "BollSqueeze",  "ORB"],
    ("ranging",       "bearish"):  ["VWAP",            "BollSqueeze",  "ORB"],
    ("ranging",       "neutral"):  ["VWAP",            "VWAP",         "VWAP"],
    ("volatile",      "bullish"):  ["Momentum",        "ORB",          "VWAP"],
    ("volatile",      "bearish"):  ["Momentum",        "ORB",          "VWAP"],
    ("volatile",      "neutral"):  ["VWAP",            "VWAP",         "VWAP"],
}
```

---

## 5. TRAILING STOP LOSS (Three Modes)

```python
class TrailingSLMode(str, Enum):
    ATR_BASED  = "atr"        # default: SL trails by 1.5× ATR
    SUPERTREND = "supertrend" # SL = Supertrend line value
    SWING_LOW  = "swing_low"  # SL = 3-bar swing low (long) or swing high (short)

def compute_trailing_sl(trade, candles, mode=TrailingSLMode.ATR_BASED) -> float:
    df  = candles_to_df(candles)
    atr = TechnicalIndicators.atr_series(df).iloc[-1]
    ltp = candles[-1]["close"]

    if mode == TrailingSLMode.ATR_BASED:
        new_sl = ltp - 1.5 * atr if trade.side == "BUY" else ltp + 1.5 * atr

    elif mode == TrailingSLMode.SUPERTREND:
        new_sl = TechnicalIndicators.supertrend(df)["supertrend"].iloc[-1]

    elif mode == TrailingSLMode.SWING_LOW:
        new_sl = df["low"].iloc[-3:].min() if trade.side == "BUY" \
                 else df["high"].iloc[-3:].max()

    # SL only moves in the trade's favour — never widened
    current_sl = float(trade.stop_loss or 0)
    if trade.side == "BUY":
        return max(new_sl, current_sl)    # only moves up for longs
    else:
        return min(new_sl, current_sl)    # only moves down for shorts
```

---

## 6. TRAILING TARGET (Adaptive Expansion)

```python
def compute_trailing_target(trade, candles) -> float:
    df    = candles_to_df(candles)
    ltp   = candles[-1]["close"]
    atr   = TechnicalIndicators.atr_series(df).iloc[-1]
    rsi   = TechnicalIndicators.rsi(df["close"]).iloc[-1]
    entry = float(trade.entry_price)

    move_pct = (ltp - entry) / entry if trade.side == "BUY" \
               else (entry - ltp) / entry

    # Expand target when momentum is confirmed
    if move_pct > 0.005:  # > 0.5% move from entry
        return ltp + atr if trade.side == "BUY" else ltp - atr

    # Overbought/oversold → don't expand, let target get hit
    if trade.side == "BUY"  and rsi > 78:
        return float(trade.target or 0)
    if trade.side == "SELL" and rsi < 22:
        return float(trade.target or 0)

    # Default: keep current target
    return float(trade.target or 0)
```

---

## 7. STRATEGY SWITCHING LOGIC

```
TRIGGER                              ACTION
──────────────────────────────────────────────────────────────
Primary window ends, no signal       Switch to fallback strategy
Regime changes intraday              Cancel pending entries; re-select strategy
VIX spikes > 20 mid-session         Tighten all SL to 1× ATR; no new entries
Daily loss 0.15%                     DEFENSIVE: VWAP only, size × 0.5
Daily loss 0.20%                     MONITOR: manage open, no new entries
Daily loss 0.25%                     HALT: close all, stop for day
Trade open > 3 hours, P&L < -0.05%  Time-based exit (market lost interest)
14:45 reached                        Tighten SL to lock ≥50% of open gain
```

---

## 8. FULL INTRADAY TIMELINE

```
06:00  Intel pipeline runs (POC 01)
08:30  Execution plan created per stock (strategy + levels + SL/target)
09:15  Opening range monitoring begins (ORB setups)
09:30  StrategyEngine.run() every 5 min
09:31  PositionMonitor.run() every 1 min (trailing SL + target)
11:00  Fallback strategy activates for stocks with no primary signal
11:30  Midday scan (existing job) — refreshes watchlist
13:00  Second fallback or skip if still no signal
14:45  Tighten all SL on profitable trades
15:15  EOD close — square off all positions
15:30  EOD summary + P&L record
```

---

## 9. COMPONENT MAP (New vs Existing)

```
backend/strategies/
├── base.py              ← extend: add trailing SL/target interface
├── orb.py               ✓ exists
├── vwap.py              ✓ exists
├── momentum.py          ✓ exists
├── supertrend_flip.py   ← new
├── macd_pullback.py     ← new
├── bollinger_squeeze.py ← new
├── ha_reversal.py       ← new
├── level_break.py       ← new
└── engine.py            ← extend: plan-aware, regime-aware, circuit-breaker-aware

backend/core/
├── trailing_manager.py  ← new (trailing SL + target computation)
├── circuit_breaker.py   ← new (from POC 02)
└── regime_monitor.py    ← new (30-min intraday regime re-check)
```

---

## 10. TOKEN USAGE

```
OPERATION                              TOKENS
────────────────────────────────────────────────
Regime detection                       0
Strategy selection                     0
Trailing SL/target computation         0
Circuit breaker checks                 0
All technical indicators               0
────────────────────────────────────────────────
LLM calls in intraday session          0
(LLM runs only in pre-market via POC 01)
────────────────────────────────────────────────
```
