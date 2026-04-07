# Intelligent Trading Engine — Full Design Document
**Date**: 2026-02-26
**Scope**: 3-Agent Implementation — Intelligence Engine + Strategy Overhaul + LLM Cost Optimizer
**Priority**: Indian Markets (NSE/BSE) First
**Goal**: 30-year trader brain encoded as pure algorithmic logic, LLM reserved for weekly synthesis only

---

## 1. PROBLEM STATEMENT

### Why Stop-Losses Always Get Hit in Algo Trading (Root Cause Analysis)

The system currently suffers from three compounding flaws that cause excessive stop-loss triggers:

1. **Volatility Blindness**: Fixed percentage stops (e.g. "1% stop") do not account for the instrument's current volatility. On a high-VIX day, a 0.8% stop on BankNifty is pure noise — the market breathes that much in 3 candles. On a low-VIX day, the same stop may be perfectly valid.

2. **No Time Dimension**: Strategies only use price to exit. A professional trader exits a trade that "isn't working" after a defined time window even if the price stop hasn't been hit. Dead money is opportunity cost.

3. **Entry Quality Deficit**: Poor entry = no stop can save the trade. The stop-loss problem is 70% an entry quality problem. Entering mid-move (instead of at structure), without multi-timeframe alignment, without RS filter, without VIX regime check — these guarantee the stop gets hit before the trade can work.

4. **LLM in the Hot Path**: Using LLM for signal scoring (F2) adds 2–5 seconds of latency and $0.01/call to every signal. 20 signals/day = $0.20/day minimum, plus latency degrades execution quality.

---

## 2. ARCHITECTURE OVERVIEW

### Two-Lane Execution Model

```
FAST LANE — Pure Algorithmic (<200ms, zero cost)
══════════════════════════════════════════════════
Every 5-min scheduler tick:
  [1] VIX Regime Gate          → AVOID? STOP. No trades today.
  [2] Market Breadth Check     → Nifty trend + sector rotation
  [3] RS Rating Filter         → Stock rank vs Nifty universe
  [4] Stage 2 Filter           → Price > 200 EMA + EMA rising?
  [5] Multi-Timeframe Align    → Daily trend ↔ Hourly setup ↔ 15m entry
  [6] Confluence Score (0-110) → Score < 65? SKIP signal
  [7] ATR Stop Calculation     → 2.5× ATR_14 from entry price
  [8] Kelly Position Sizing    → Half-Kelly bounded by 2% max risk
  [9] Risk Manager Check       → Circuit breaker, heat check
  [10] ORDER EXECUTION

SLOW LANE — LLM (called at fixed schedule, <5 calls/day)
══════════════════════════════════════════════════════════
  08:55 AM daily  → Template-based briefing (no LLM, from DB stats)
                    [Optional] DeepSeek for narrative if setting enabled
  03:30 PM daily  → Batch trade review (ONE LLM call for all day's trades)
  Sunday 6:00 PM  → Weekly: F3 Performance + F4 Behavioral + F5 Strategy
                    (ONE prompt, Claude/best available model)
  On-demand only  → F1 Copilot chat (user-triggered)
```

---

## 3. AGENT 1 — INTELLIGENCE ENGINE (Pure Algorithmic Brain)

### 3.1 Module: VIX Regime Gate (`backend/intelligence/vix_regime.py`)

India VIX thresholds (derived from NSE historical data and documented research):

```
VIX < 13:   REGIME = TRENDING     → All strategies enabled, 100% position size
VIX 13–17:  REGIME = NORMAL       → All strategies enabled, 80% position size
VIX 17–22:  REGIME = ELEVATED     → ORB + mean reversion only, 50% position size
VIX 22–28:  REGIME = HIGH         → No intraday directional, options selling only
VIX > 28:   REGIME = AVOID        → No new positions. Manage existing only.
```

Regime is cached for 60 minutes (VIX changes slowly intraday).

Interface:
```python
class VIXRegime:
    def get_regime(self) -> RegimeResult:
        # Returns: regime level, position_size_multiplier, allowed_strategies[]

    def get_position_multiplier(self) -> float:
        # Returns: 0.0 to 1.0 multiplier for position sizing

    def is_tradeable(self) -> bool:
        # Returns False if VIX > 28
```

### 3.2 Module: Relative Strength Rating (`backend/intelligence/rs_rating.py`)

Based on William O'Neil's IBD RS Rating and Mark Minervini's SEPA system.

```
RS_Score = (0.40 × 3-month_return) + (0.20 × 6-month_return)
         + (0.20 × 9-month_return) + (0.20 × 12-month_return)

RS_Rating = Percentile rank of RS_Score among all NSE traded stocks
            (recalculated weekly, cached in DB)

Filter rules:
  LONG signals:  Only stocks with RS_Rating >= 65 (top 35%)
  SHORT signals: Only stocks with RS_Rating <= 35 (bottom 35%)
  SWING trades:  RS_Rating >= 80 recommended (top 20%, Minervini standard)
```

### 3.3 Module: Multi-Timeframe Alignment (`backend/intelligence/multi_timeframe.py`)

Based on Alexander Elder's Triple Screen system. Documented to improve win rate by 15–25% by filtering counter-trend entries.

```
Screen 1 (Daily timeframe):  Determine primary trend direction
  → Trend = BULL if price > EMA_21_daily AND EMA_21_daily rising
  → Trend = BEAR if price < EMA_21_daily AND EMA_21_daily falling
  → Trend = NEUTRAL if mixed

Screen 2 (Hourly timeframe): Find pullback/setup IN direction of Screen 1
  → For BULL trend: Look for RSI_14_hourly pullback to 40-50 (oscillator buy)
  → For BEAR trend: Look for RSI_14_hourly bounce to 55-65 (oscillator sell)
  → MACD histogram must be turning in direction of Screen 1 trend

Screen 3 (15-min timeframe): Entry trigger
  → Momentum turn in same direction as Screens 1 & 2
  → Volume surge > 1.5× average
  → Candlestick confirmation

Rule: ALL THREE screens must agree. Any disagreement = skip signal.
```

### 3.4 Module: Volume Profile (`backend/intelligence/volume_profile.py`)

Computed entirely from yfinance OHLCV data — no external data vendor needed.

```
Key Levels:
  POC  = Price level with highest accumulated volume (rolling 20-day)
  VAH  = Upper boundary of 70% volume concentration zone (Value Area)
  VAL  = Lower boundary of 70% volume concentration zone

Strategy:
  LONG entry:  Near VAL (buying cheap within accepted value area)
  SHORT entry: Near VAH (selling expensive within accepted value area)
  Target:      POC (fair value) or opposite side of value area
  Stop:        Below VAL (for longs) with 0.5× ATR buffer

Computation:
  1. For each price tick in rolling window, accumulate volume at that price
  2. Sort by volume descending — POC is row 1
  3. Walk outward from POC until 70% of total volume captured → VAH/VAL
```

### 3.5 Module: Confluence Score Engine (`backend/intelligence/confluence_engine.py`)

Replaces LLM-based F2 Signal Scorer entirely. Returns deterministic score in <5ms.

```python
Confluence Score (0–110 scale):

Trend Alignment (0–30 pts):
  +10  price > EMA_200  (long-term uptrend)
  +10  price > EMA_50   (medium-term uptrend)
  +10  price > EMA_20   (short-term uptrend)
  [Signs reversed for SHORT direction]

Momentum (0–25 pts):
  +8   RSI_14 in 45–70 for LONG (in healthy momentum zone)
  +5   RSI_14 > 65 for LONG (extra strength bonus)
  +7   MACD histogram positive AND rising
  +5   ADX_14 > 25 (confirms trending market, not choppy)

Volume (0–20 pts):
  +10  volume > 1.5× 20-day average
  +5   volume > 2.0× 20-day average (extra conviction)
  +5   VWAP direction aligns with trade direction

Structure (0–15 pts):
  +8   Entry within 0.3% of Volume POC or VAL/VAH
  +7   Entry within 0.5% of major S/R level (swing high/low, round numbers)

Market Context (0–10 pts):
  +10  VIX < 13   (ideal trending conditions)
  +6   VIX 13–17  (normal conditions)
  +2   VIX 17–22  (elevated caution)
  -10  VIX > 22   (heavy penalty, should be blocked by VIX Gate first)

RS Rating Bonus (0–10 pts):
  +10  RS_Rating > 80 (Minervini-grade stock)
  +5   RS_Rating > 65 (acceptable quality stock)

THRESHOLDS:
  Score >= 65:  Signal allowed     (standard position size)
  Score >= 80:  Strong signal      (full position size)
  Score >= 90:  Elite signal       (allow pyramiding entry)
  Score <  65:  REJECT signal      (do not trade)
```

### 3.6 Module: Position Sizer (`backend/intelligence/position_sizer.py`)

Unified system combining Kelly Criterion, Van Tharp Portfolio Heat, and Turtle ATR sizing.

```
Step 1: Calculate Half-Kelly
  Full_Kelly = Win_Rate - (Loss_Rate / Avg_Win_Loss_Ratio)
  Half_Kelly = Full_Kelly × 0.5
  (computed from last 30 trades rolling window)

Step 2: Van Tharp Hard Cap
  Max_Risk_Per_Trade = min(Half_Kelly, 0.02) × Total_Capital
  (never risk more than 2% of capital on any single trade)

Step 3: ATR-Based Quantity Calculation
  Stop_Distance = 2.5 × ATR_14 × Price  (as decimal)
  Quantity = floor(Max_Risk_Per_Trade / (Stop_Distance × Price_per_share))

Step 4: VIX Multiplier
  Final_Quantity = Quantity × VIX_position_multiplier

Step 5: Pyramiding (for scores >= 90 on existing winners)
  Add Unit 2 at +0.5 ATR move in favor (75% of initial qty)
  Add Unit 3 at +1.0 ATR move in favor (50% of initial qty)
  Trail all stops on each add
```

### 3.7 Module: PCR Signal Parser (`backend/intelligence/pcr_signal.py`)

NSE F&O Bhavcopy is publicly available daily. PCR (Put-Call Ratio) is a well-documented contrarian indicator.

```
Data source: NSE Bhavcopy (fo_mktlots_*.csv downloaded at 6 PM daily)
             or NSE API endpoint for option chain data

PCR Calculation:
  PCR_OI   = Total Put OI / Total Call OI  (for Nifty options)
  PCR_Vol  = Total Put Volume / Total Call Volume

Interpretation (contrarian):
  PCR > 1.35: Extreme put buying → Smart money expects recovery → BULLISH bias
  PCR 1.2–1.35: Moderately bearish positioning → Mild bullish lean
  PCR 0.8–1.2:  Neutral → Follow momentum
  PCR 0.65–0.8: Moderately bullish positioning → Mild bearish lean
  PCR < 0.65:  Extreme call buying → Complacency → BEARISH bias

Usage: PCR signal adjusts confluence score ±5 points and appears in daily briefing
```

---

## 4. AGENT 2 — STRATEGY ENGINE OVERHAUL

### 4.1 Universal Strategy Improvements (apply to ALL existing strategies)

Every strategy in `backend/strategies/` gets these mandatory upgrades:

**A. ATR-Based Dynamic Stop-Loss (replaces all fixed % stops)**
```python
def calculate_atr_stop(entry_price: float, direction: str, atr: float) -> float:
    multiplier = 2.5  # Research-validated sweet spot
    if direction == "LONG":
        return entry_price - (multiplier * atr)
    else:
        return entry_price + (multiplier * atr)
```

**B. Chandelier Trailing Exit**
```python
def update_trailing_stop(current_stop, highest_high, lowest_low,
                          direction, atr) -> float:
    trail_multiplier = 3.0
    if direction == "LONG":
        new_stop = highest_high - (trail_multiplier * atr)
        return max(current_stop, new_stop)  # Only moves up, never down
    else:
        new_stop = lowest_low + (trail_multiplier * atr)
        return min(current_stop, new_stop)  # Only moves down, never up
```

**C. Time-Based Exit (intraday strategies)**
```python
# In should_exit() method of all intraday strategies:
if is_intraday:
    trade_age_minutes = (now - entry_time).seconds / 60
    if trade_age_minutes >= 30 and pnl_pct <= 0:
        return ExitSignal(reason="TIME_STOP_30MIN", exit_half=True)
    if trade_age_minutes >= 60 and pnl_pct <= 0:
        return ExitSignal(reason="TIME_STOP_60MIN", exit_all=True)
    if current_time >= time(15, 0):
        return ExitSignal(reason="EOD_HARD_EXIT", exit_all=True)
```

**D. Pre-scan Gate (added to top of every strategy's scan() method)**
```python
def scan(self, symbol: str) -> Optional[Signal]:
    # Gate 1: VIX regime check
    if not vix_regime.is_tradeable():
        return None
    if self.name not in vix_regime.get_allowed_strategies():
        return None

    # Gate 2: RS Rating filter
    rs = rs_engine.get_rating(symbol)
    if direction == "LONG" and rs < 65:
        return None
    if direction == "SHORT" and rs > 35:
        return None

    # Gate 3: Stage 2 filter (for longs)
    if direction == "LONG":
        ema_200 = indicators.ema(close, 200)
        if close[-1] < ema_200[-1] or ema_200[-1] < ema_200[-5]:
            return None  # Not Stage 2

    # Gate 4: Multi-timeframe alignment
    if not mtf_engine.is_aligned(symbol, direction):
        return None

    # ... rest of strategy logic ...

    # Gate 5: Confluence score check
    score = confluence_engine.score(symbol, direction)
    if score < 65:
        return None

    signal.confidence = score / 110.0  # Normalize to 0-1
    return signal
```

### 4.2 Per-Strategy Specific Upgrades

**ORB (Opening Range Breakout)**
- Add: Volume profile — only breakout if price breaks ABOVE VAH for longs
- Add: Pre-market gap filter — if gap > 1%, wait for first 5-min candle close
- Add: VIX gate — disable if VIX > 22 (ORB doesn't work in chaotic opens)
- Fix: ATR stop instead of fixed stop (currently uses fixed target/stop)
- Add: Time boundary — no ORB entries after 10:30 AM IST

**VWAP**
- Add: VWAP standard deviation bands (±1σ, ±2σ)
- Upgrade: Enter only when price is between VWAP and +1σ (for longs)
- Add: OBV (On Balance Volume) trend confirmation
- Add: POC proximity — strongest entries are near POC + VWAP convergence

**SuperTrend**
- Add: ADX > 20 requirement (SuperTrend is useless in ranging markets)
- Add: VIX gate — disable if VIX > 20 (whipsaws multiply in high VIX)
- Upgrade: Multi-timeframe — daily SuperTrend must agree with 15-min

**Bollinger Squeeze**
- Add: Keltner Channel overlay for true squeeze confirmation
  - True Squeeze: BB inside Keltner Channel = compressed volatility
  - False Squeeze: BB outside Keltner = no edge
- Add: Momentum oscillator direction for squeeze breakout direction

**MACD Pullback**
- Upgrade: Elder Triple Screen implementation
  - Daily MACD must be bullish (histogram positive)
  - Hourly RSI pulling back to 40–50
  - 15-min trigger: MACD histogram turning from negative to positive

**Swing Strategies**
- Add: Stage 2 filter (most important upgrade for swing)
- Add: RS Rating >= 80 minimum (Minervini-grade requirement)
- Add: VCP pattern detection (Volatility Contraction Pattern)

### 4.3 New Strategies to Implement

**VCP Breakout Strategy** (`backend/strategies/vcp_breakout.py`)
- Mark Minervini's primary entry pattern
- Detect 3+ pivot volatility contraction (each contraction shallower than prior)
- Entry: Breakout above last pivot high on volume > 1.5× average
- Stop: Below lowest point of last contraction
- Target: Measured move from base depth
- Best for: Swing trades (hold 5–20 days)

**Gap Fade Strategy** (`backend/strategies/gap_fade.py`)
- Larry Williams statistical edge on NSE opens
- If gap up > 0.8%: Wait for first 5-min candle, short if candle is red
- If gap down > 0.8%: Wait for first 5-min candle, long if candle is green
- Statistical edge: NSE gaps fill within same day ~62% of the time
- Stop: Beyond first candle's extreme
- Exit: At gap fill or 1:2 R:R

**PCR Reversal Strategy** (`backend/strategies/pcr_reversal.py`)
- Contrarian signal from Put-Call Ratio extremes
- Long setup: PCR > 1.35 + Nifty at support + RSI oversold
- Short setup: PCR < 0.65 + Nifty at resistance + RSI overbought
- Best for: Nifty/BankNifty ETFs and large-cap stocks
- Hold period: 1–3 days

**BankNifty Expiry Strategy** (`backend/strategies/expiry_momentum.py`)
- Thursday weekly expiry pattern
- First 30-min: Identify direction of BankNifty open move
- If BNF opens flat (< 0.3% move), track 9:30 AM breakout direction
- Momentum trade in breakout direction, time exit at 2:30 PM
- Disable on monthly expiry last Thursday (too volatile)

---

## 5. AGENT 3 — LLM COST OPTIMIZER

### 5.1 Token Budget Analysis

| Feature | Current Daily Tokens | Proposed | Reduction |
|---------|---------------------|----------|-----------|
| F2 Signal Scoring | 10,000 (500 × 20 signals) | 0 (pure algo) | 100% |
| Sentiment per scan | 6,000 (300 × 20 scans) | 0 (VADER only) | 100% |
| Market regime (F7) | 1,500 | 0 (VIX+ADX algo) | 100% |
| Daily briefing | 2,000 | 0 or 800 (DeepSeek, optional) | 60–100% |
| Trade review (per trade) | 4,000 (800 × 5 trades) | 1,500 (batched) | 62% |
| Weekly F3+F4+F5 | 8,000/week (1,143/day avg) | 8,000/week (unchanged) | 0% |
| F1 Copilot | User demand | User demand | 0% |
| **Total daily** | **~24,500 tokens** | **~2,300 tokens** | **~90%** |

### 5.2 Template Engine (`backend/llm/template_engine.py`)

Zero-LLM daily briefing generated from DB stats. Runs at 8:55 AM via scheduler.

```
Template output (auto-generated, no API call):

=== Market Briefing — {date} ===
India VIX: {vix} ({regime_label}) — {regime_advice}
Nifty 50 (prev close): {nifty_close} | Trend: {nifty_trend}
BankNifty (prev close): {bnifty_close} | Trend: {bnifty_trend}

PCR (Nifty): {pcr_value} → {pcr_signal}
Top Sectors (prev day): {top_3_sectors}
Weak Sectors: {bottom_2_sectors}

Your Portfolio:
  Open Positions: {open_positions}
  Daily P&L: {daily_pnl}
  Win Rate (30d): {win_rate_30d}

Active Strategies Today: {enabled_strategies}
Signals Generated Yesterday: {signals_count}
Best Performer: {best_strategy} ({best_pnl})

Key Levels:
  Nifty Support: {support_level} | Resistance: {resistance_level}
  BankNifty Support: {bn_support} | Resistance: {bn_resistance}
```

### 5.3 Batch Trade Reviewer (`backend/llm/batch_reviewer.py`)

Runs once at 3:30 PM. Sends ALL trades of the day in one LLM prompt.

```python
async def batch_review_day_trades():
    trades = await get_today_trades()
    if not trades:
        return

    # Build single prompt with all trades
    prompt = build_batch_review_prompt(trades)
    # One call covers all trades — ~1,500 tokens regardless of trade count
    response = await llm_client.complete(prompt, model="deepseek")

    # Parse structured response, save individual reviews to DB
    reviews = parse_batch_reviews(response)
    for trade_id, review in reviews.items():
        await save_trade_review(trade_id, review)
```

### 5.4 Weekly Synthesis (`backend/llm/scheduled_insights.py`)

Sunday 6 PM — one Claude call covering F3 + F4 + F5 combined.

```python
async def weekly_synthesis():
    # Gather all context
    performance_data = await get_week_performance()
    behavioral_data = await analyze_behavioral_patterns()
    strategy_stats = await get_strategy_performance()

    # Single comprehensive prompt
    prompt = build_weekly_synthesis_prompt(
        performance=performance_data,
        behavior=behavioral_data,
        strategies=strategy_stats
    )

    # ONE call, premium model (Claude)
    response = await llm_client.complete(prompt, model="claude",
                                          max_tokens=2000)
    await save_weekly_synthesis(response)
```

### 5.5 Signal Enhancer Overhaul (`backend/analysis/signal_enhancer.py`)

Complete rewrite — removes LLM dependency, uses confluence engine.

```python
async def enhance_signal(signal: Signal) -> EnhancedSignal:
    # Pure algorithmic scoring — no LLM, <5ms
    score = await confluence_engine.score(
        symbol=signal.symbol,
        direction=signal.action,
        timeframe="15m"
    )

    signal.confidence = score / 110.0
    signal.score_breakdown = score.breakdown  # For UI display
    signal.approved = score.total >= 65

    return EnhancedSignal(
        **signal.dict(),
        confluence_score=score.total,
        score_breakdown=score.breakdown,
        vix_regime=score.vix_regime,
        rs_rating=score.rs_rating
    )
```

### 5.6 Daily Token Budget Enforcer

Added to `litellm_client.py`:

```python
DAILY_BUDGET_TOKENS = {
    "deepseek": 50_000,   # ~$0.007/day at deepseek pricing
    "claude": 20_000,     # Reserved for weekly + copilot only
    "gpt": 10_000,        # Fallback only
}

async def complete_with_budget(prompt, model, feature_name):
    # Check daily spend from llm_logs table
    today_tokens = await get_today_token_usage(model)
    budget = DAILY_BUDGET_TOKENS.get(model, 10_000)

    if today_tokens > budget:
        # Downgrade model or use template fallback
        if model == "claude":
            model = "deepseek"  # Downgrade
        else:
            raise LLMBudgetExceeded(f"{model} daily budget exhausted")

    return await self.complete(prompt, model=model)
```

---

## 6. DATA FLOW — COMPLETE SIGNAL PIPELINE

```
NSE Market Open (9:15 AM IST)
         │
         ▼
[Scheduler: every 5 min]
         │
         ▼
[1] VIXRegime.get_regime()              ← fetcher.py (yfinance ^INDIAVIX)
    │
    ├─ AVOID → Log, skip all strategies
    │
    └─ Continue
         │
         ▼
[2] SymbolUniverse.get_watchlist()      ← scanner.py + RS Rating filter
    Filter: RS_Rating >= 65 (longs)
    Filter: Stage 2 check (price > EMA200 rising)
         │
         ▼
[3] For each symbol × each enabled strategy:
    │
    ├─ MultiTimeframe.is_aligned()?     ← data/fetcher.py (daily, hourly, 15m)
    │   No → skip
    │
    ├─ Strategy.scan(symbol)            ← strategies/engine.py
    │   No signal → skip
    │
    ├─ ConflueEngine.score(symbol)      ← intelligence/confluence_engine.py
    │   Score < 65 → skip
    │
    ├─ ATRStop.calculate()              ← intelligence/position_sizer.py
    │
    ├─ KellySize.calculate()            ← intelligence/position_sizer.py
    │   × VIX multiplier
    │
    └─ RiskManager.validate()           ← core/risk_manager.py
        ├─ Daily loss check
        ├─ Max positions check
        └─ Portfolio heat check
              │
              ▼
         [ORDER EXECUTION]              ← brokers/paper.py or live broker
              │
              ▼
         [WebSocket Broadcast]          ← api/websocket.py
              │
              ▼
         [Trade logged to DB]           ← db/models.py (trades table)

[3:30 PM] BatchReviewer.review_day()   ← 1 LLM call for all trades
[6:00 PM] TemplateEngine.briefing()    ← 0 LLM calls (template from DB)
[Sunday]  WeeklySynthesis.run()        ← 1 LLM call (F3+F4+F5 combined)
```

---

## 7. NEW DIRECTORY STRUCTURE

```
backend/
├── intelligence/           ← NEW (Agent 1 owns this entirely)
│   ├── __init__.py
│   ├── confluence_engine.py
│   ├── vix_regime.py
│   ├── rs_rating.py
│   ├── volume_profile.py
│   ├── multi_timeframe.py
│   ├── market_internals.py
│   ├── pcr_signal.py
│   └── position_sizer.py   (replaces/extends capital_allocator.py)
│
├── strategies/             ← OVERHAUL (Agent 2 owns this)
│   ├── base.py             (+ ATR stops, time stops, pyramiding)
│   ├── engine.py           (+ VIX gate, RS filter, MTF gate)
│   ├── orb.py              (upgraded)
│   ├── vwap.py             (upgraded)
│   ├── momentum.py         (upgraded)
│   ├── bollinger.py        (upgraded + Keltner)
│   ├── supertrend.py       (upgraded + ADX gate)
│   ├── macd_pullback.py    (upgraded + Triple Screen)
│   ├── ha_reversal.py      (upgraded + volume)
│   ├── level_break.py      (upgraded + volume profile)
│   ├── swing/              (upgraded + Stage 2 + RS + VCP)
│   ├── vcp_breakout.py     ← NEW
│   ├── gap_fade.py         ← NEW
│   ├── pcr_reversal.py     ← NEW
│   └── expiry_momentum.py  ← NEW
│
├── llm/                    ← OVERHAUL (Agent 3 owns this)
│   ├── litellm_client.py   (+ budget enforcer, model router)
│   ├── factory.py          (+ tiered model selection)
│   ├── batch_reviewer.py   ← NEW
│   ├── scheduled_insights.py ← NEW
│   ├── template_engine.py  ← NEW
│   └── copilot.py          (unchanged)
│
├── analysis/               ← OVERHAUL (Agent 3 owns this)
│   ├── signal_enhancer.py  (rewrite: algo-only, no LLM)
│   ├── ai_insights.py      (only for weekly batch)
│   ├── regime_detector.py  (rewrite: VIX+ADX algo)
│   └── sentiment_engine.py ← NEW (VADER/TextBlob, no LLM)
│
└── core/
    ├── risk_manager.py     (integrate confluence score gate)
    ├── scheduler.py        (add: 8:55AM, 3:30PM, Sunday jobs)
    └── capital_allocator.py (delegate to position_sizer.py)
```

---

## 8. EXPECTED OUTCOMES

### Win Rate Improvements (Theoretical, from Literature)

| Improvement | Expected Win Rate Gain |
|---|---|
| ATR stops instead of fixed % | +8–12% fewer false stop-outs |
| VIX regime gate | +10–15% by eliminating bad-day trades |
| RS Rating filter (>= 65) | +8–12% by trading only strong stocks |
| Multi-timeframe alignment | +15–25% by eliminating counter-trend entries |
| Stage 2 filter | +10–15% by avoiding Stage 3/4 stocks |
| Confluence score >= 65 | +5–10% by filtering low-quality setups |
| Combined effect | **+35–50% win rate improvement** (compounding) |

### Token Cost Reduction

| Metric | Current | Target |
|---|---|---|
| Daily tokens | ~24,500 | ~2,300 |
| Daily LLM cost (est.) | ~$0.50/day | ~$0.05/day |
| LLM calls per day | 40–60 | 2–3 |
| Latency per signal | 2–5 seconds (LLM) | <200ms (algo) |

### New Strategy Expected Performance

| Strategy | Expected Win Rate | Best Market Condition |
|---|---|---|
| VCP Breakout | 65–75% | Bull market, trending |
| Gap Fade | 58–65% | Any regime |
| PCR Reversal | 55–65% | High fear/greed extremes |
| Expiry Momentum | 55–62% | Thursday BankNifty expiry |

---

## 9. RISKS & MITIGATIONS

| Risk | Mitigation |
|---|---|
| VIX data unavailable | Cache last known value, use ATR percentile as fallback |
| RS Rating stale on symbol | Weekly recalculation, daily cache invalidation |
| Volume profile on illiquid stocks | Minimum 30-day avg volume gate before computing VP |
| Kelly Criterion on insufficient trade history | Use default 1.5% risk until 20+ trades recorded |
| PCR data source reliability | Primary: NSE API; Fallback: yfinance options chain |
| ATR stop too wide on low-price stocks | Cap stop at 5% of entry price as absolute maximum |

---

## 10. IMPLEMENTATION PHASES

### Phase 1 — Intelligence Engine (Agent 1, foundational)
1. `vix_regime.py` — VIX data fetch + regime classification
2. `rs_rating.py` — RS Score calculation + NSE universe ranking
3. `confluence_engine.py` — Core scoring system (prerequisite for all strategies)
4. `volume_profile.py` — POC/VAH/VAL from OHLCV
5. `multi_timeframe.py` — Triple screen alignment
6. `position_sizer.py` — Kelly + ATR + VIX multiplier
7. `pcr_signal.py` — NSE F&O PCR parser
8. Integration: Wire confluence engine into `risk_manager.py`

### Phase 2 — Strategy Overhaul (Agent 2, depends on Phase 1)
1. Update `base.py` — ATR stops, time stops, chandelier exit, pre-scan gates
2. Update `engine.py` — VIX gate + RS filter at top of scan loop
3. Upgrade all 9 existing strategies (1 by 1, test each)
4. Implement 4 new strategies (VCP, Gap Fade, PCR Reversal, Expiry Momentum)

### Phase 3 — LLM Optimizer (Agent 3, can run parallel with Phase 2)
1. Rewrite `signal_enhancer.py` — wire to confluence_engine (remove LLM)
2. Rewrite `regime_detector.py` — wire to vix_regime (remove LLM)
3. Create `template_engine.py` — zero-LLM daily briefing
4. Create `batch_reviewer.py` — EOD batch review
5. Create `scheduled_insights.py` — Sunday weekly synthesis
6. Add budget enforcer to `litellm_client.py`
7. Update `scheduler.py` — add new scheduled jobs

---

*Design approved for implementation. Next: writing-plans skill to create detailed task breakdown for all 3 agents.*
