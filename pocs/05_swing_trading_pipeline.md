# POC 05 — Swing Trading Pipeline
## 3-Day to 6-Week Holds: Fundamental + Technical + Sentiment Confluence

**Implementation Order: FIFTH — Requires Intel (01), Risk (02), Capital (03).**
**Scope: backend/swing/ (new module)**

---

## 1. PURPOSE

Swing trading occupies the middle ground between intraday noise and long-term
conviction. The agent holds positions across multiple sessions (3 days to 6 weeks),
capturing medium-term momentum and mean-reversion moves driven by earnings cycles,
sector rotation, and accumulation patterns.

This pipeline runs deeper research than intraday (30-min pre-market vs. 3-hour),
requires fundamental filters, and uses a completely different position management
model (multi-day trailing SL, weekend gap risk, earnings blackout periods).

---

## 2. WHAT MAKES A SWING CANDIDATE

### 2.1 Technical Setup Requirements (Stage Analysis — Minervini/Weinstein)

```python
SWING_TECHNICAL_CRITERIA = {
    # Price must be in a Stage 2 uptrend (for longs)
    "above_200_dma":        True,          # price > 200-day SMA
    "above_150_dma":        True,          # price > 150-day SMA
    "above_50_dma":         True,          # price > 50-day SMA
    "ma_sequence":          True,          # 50 DMA > 150 DMA > 200 DMA
    "200_dma_trending_up":  True,          # 200 DMA higher than 1 month ago

    # Consolidation / base pattern
    "consolidation_weeks":  (3, 26),       # base lasted 3–26 weeks
    "consolidation_depth":  0.35,          # base not deeper than 35%
    "tight_action":         True,          # weekly closes within tight range

    # Breakout confirmation
    "breakout_volume":      1.5,           # volume ≥ 1.5× 50-day avg
    "breakout_from_base":   True,          # price breaking out of base
    "rs_rank":              70,            # Relative Strength vs Nifty 500 ≥ 70th percentile

    # Trend quality
    "adr_pct":              (1.5, 8.0),   # Average Daily Range 1.5–8%
    "adx_14":               25,            # ADX ≥ 25 (trending, not choppy)
}
```

### 2.2 Fundamental Filters

```python
SWING_FUNDAMENTAL_CRITERIA = {
    # Earnings quality
    "eps_growth_qoq":        0.15,    # EPS growing ≥ 15% quarter-over-quarter
    "revenue_growth_qoq":    0.10,    # Revenue growing ≥ 10%
    "earnings_surprise":     0.0,     # Last earnings not a miss

    # Valuation (not too stretched)
    "pe_ratio":              (0, 80), # PE between 0 and 80
    "pb_ratio":              (0, 20),

    # Institutional interest
    "fii_holding_trend":     "increasing",  # FII holding increased last quarter
    "promoter_holding":      0.30,          # Promoter holds ≥ 30%
    "promoter_pledge":       0.20,          # Pledged shares < 20%

    # Avoid these:
    "no_recent_earnings":    14,  # don't enter within 14 days of results date
    "no_circuit_history":    True, # stocks that hit circuits frequently → skip
}
```

### 2.3 Sentiment Score (from Intel Pipeline)

```python
SWING_SENTIMENT_REQUIREMENTS = {
    "intel_score_min":       55,     # Overall intel score ≥ 55
    "news_direction":        "bullish",  # No bearish news catalyst in last 7 days
    "reddit_mention_trend":  "stable_or_rising",  # Not sudden spike (pump)
    "institutional_signal":  "neutral_or_buy",    # No large insider selling
}
```

---

## 3. RESEARCH PIPELINE (What Runs Pre-Market Sunday Night + Daily)

```
SUNDAY 22:00  Weekly Swing Research Run
               │
               ├── Step 1: Screen Nifty 500 for technical setup
               │     (200 DMA, Stage 2, consolidation, RS rank)
               │     Tool: existing indicators.py — 0 tokens
               │
               ├── Step 2: Fundamental filter pass
               │     Fetch: NSE quarterly results API
               │     Fetch: Promoter/FII shareholding data
               │     Compute: EPS growth, revenue growth, pledge %
               │     Tool: Rule-based — 0 tokens
               │
               ├── Step 3: Sentiment check
               │     From: Intel pipeline cache (POC 01)
               │     Add: 7-day news sentiment per candidate
               │     Tool: VADER — 0 tokens
               │
               ├── Step 4: LLM Deep-Dive (for top 10 candidates only)
               │     Input: Company name + last 2 quarters key metrics
               │            + recent news headlines + management commentary
               │     Output: { thesis, risk, confidence, catalyst }
               │     Tokens: ~2000 per company × 10 = 20,000 tokens
               │     Frequency: once per week (Sunday)
               │
               └── Step 5: Shortlist → SWING WATCHLIST (max 15 stocks)

DAILY 07:00   Light refresh:
               ├── Check: any earnings announcement this week for shortlisted stocks?
               │     If yes → add to BLACKOUT (no entry within 14 days)
               ├── Check: did any stock gap down significantly (>3%)?
               │     If yes → re-evaluate; may invalidate the setup
               └── Check: updated FII holding / block deal on shortlisted stocks?
```

---

## 4. ENTRY EXECUTION

```python
SWING_ENTRY_RULES = {
    "entry_trigger":     "pivot_breakout",  # Price breaks above base pivot point
    "entry_time":        "10:00–11:30",     # Not at open (let price settle)
    "entry_buffer":      0.003,             # 0.3% above pivot (avoid false breaks)
    "volume_confirm":    1.5,               # Volume ≥ 1.5× avg at time of entry

    "max_entries_per_day":  2,              # Don't chase; quality over quantity
    "max_swing_positions":  8,              # Portfolio level (from POC 03)

    "position_type":     "equity_delivery", # Not intraday; delivery basis
    "avoid_friday_entry": True,             # Weekend gap risk; prefer Mon–Thu entries
}
```

---

## 5. POSITION MANAGEMENT (Multi-Day Trailing)

### 5.1 Initial Stop Loss

```python
SWING_INITIAL_SL = {
    "method":       "below_base",           # SL = below the breakout base low
    "min_distance": 0.05,                   # At least 5% from entry (swing needs room)
    "max_distance": 0.12,                   # Never more than 12% (too wide)
    "use_weekly_low": True,                 # SL = prior week's low (strong structural level)
}
```

### 5.2 Trailing Stop Loss (Multi-Day)

```python
SWING_TRAILING_SL = {
    "method":           "weekly_close_based",
    "trigger":          "profit > 5%",   # Start trailing only after 5% gain
    "trail_to":         "prior_week_low",  # Trail SL to close of prior week's low
    "tighten_at":       0.15,             # At 15% gain: trail to 10-day EMA
    "tighten_at_2":     0.25,             # At 25% gain: trail to 21-day EMA
    "eod_check_only":   True,             # Check trailing only at 15:00 IST, not intraday
}
```

### 5.3 Target Management

```python
SWING_TARGETS = {
    "method":           "measured_move",   # Height of base projected above breakout
    "target_1":         0.15,             # Take 33% off at 15% gain
    "target_2":         0.25,             # Take 33% off at 25% gain
    "target_3":         "trail",          # Let final 34% run with trailing SL
    "pyramid_rule":     True,             # Add to position on 1st pullback if thesis intact
}
```

### 5.4 Earnings Blackout

```python
def check_earnings_blackout(symbol: str, entry_date: date) -> bool:
    """
    Return True if symbol has an earnings announcement within 14 days.
    Swing positions must NOT be initiated in this window.
    Existing positions: tighten SL to lock in gain before results.
    """
    results_date = get_next_results_date(symbol)
    if results_date and (results_date - entry_date).days <= 14:
        return True   # blackout period
    return False
```

---

## 6. OVERNIGHT AND WEEKEND RISK

```python
SWING_OVERNIGHT_RULES = {
    "max_single_position_pct": 0.12,    # Never more than 12% of swing capital in one stock
    "reduce_before_weekend":   0.50,    # Reduce position size by 50% on Friday 14:30
    "reenter_monday":          True,    # Re-enter remaining 50% Monday if thesis intact
    "vix_overnight_limit":     22,      # If VIX > 22 Friday: exit all; re-enter Monday
    "sector_event_blackout":   True,    # Exit before sector-specific events (Budget, RBI)
}
```

---

## 7. SWING STRATEGY PERFORMANCE TRACKING

```python
SWING_METRICS = {
    # Per-position
    "holding_days":         int,
    "max_adverse_excursion": float,   # worst drawdown during the hold (MFE)
    "max_favorable_excursion": float, # best gain during the hold (MAE)
    "exit_reason":          str,      # "target_1"|"target_2"|"trail_sl"|"blackout_exit"

    # Portfolio-level
    "avg_holding_days":     float,
    "batting_average":      float,    # win rate
    "avg_winner_pct":       float,
    "avg_loser_pct":        float,
    "profit_factor":        float,
    "30d_return_vs_nifty":  float,    # alpha vs benchmark
}
```

---

## 8. LLM CALL TEMPLATE (Weekly Deep-Dive)

```python
SWING_LLM_PROMPT = """SWING_RESEARCH [{symbol}]:
FINANCIALS: Revenue {rev_growth}% QoQ | EPS {eps_growth}% QoQ | PE {pe} | ROE {roe}%
TECHNICAL: Stage2={stage2} | RS_Rank={rs} | Consolidation={weeks}wks | ADX={adx}
NEWS (last 7d): {headlines_snippet}
MANAGEMENT: {mgmt_commentary_snippet}
→ JSON: {{"thesis":"<20 words","risk":"<15 words","confidence":0.0-1.0,"hold_weeks":1-12}}"""

# Input: ~400 tokens per company
# Output: ~80 tokens
# 10 companies/week = 4800 tokens total
```

---

## 9. COMPONENT MAP

```
backend/swing/
├── __init__.py
├── screener.py          # Technical Stage 2 screening
├── fundamental.py       # EPS, revenue, promoter, FII data fetch + score
├── sentiment.py         # Reads from Intel pipeline (POC 01)
├── researcher.py        # Weekly LLM deep-dive (top 10 candidates)
├── entry_manager.py     # Entry execution rules + timing
├── position_manager.py  # Multi-day trailing SL + target management
├── earnings_calendar.py # Blackout period tracker
├── overnight_risk.py    # Friday reduction + Monday re-entry logic
└── models.py            # SwingCandidate, SwingPosition dataclasses
```

---

## 10. WEEKLY TOKEN BUDGET

```
OPERATION                          TOKENS      FREQUENCY
───────────────────────────────────────────────────────
Technical screening (Nifty 500)    0           Daily
Fundamental filter                 0           Daily
Sentiment (from Intel cache)       0           Daily
LLM deep-dive (10 stocks)          ~4,800      Weekly (Sunday)
Daily refresh check                0           Daily
───────────────────────────────────────────────────────
TOTAL PER WEEK                     ~4,800
TOTAL PER MONTH                    ~19,200
───────────────────────────────────────────────────────
```
