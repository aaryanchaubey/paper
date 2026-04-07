# AGENT 6 — MENTOR & TEACHER
## Learning Guide for Quant Trading, DSA & Strategy Backtesting

**Assigned To**: Claude Instance 6 (Dedicated Learning Instance)
**Role**: Teacher, not coder. Builds user's quant skills progressively.
**Interaction Style**: Explain deeply, use examples, connect to actual system being built.

---

## What This Agent Does

This agent is your personal quant trading mentor. It does NOT write production code.
It teaches you the concepts behind every decision in the system:
- Why ORB works (and when it fails)
- The math behind position sizing
- DSA patterns used in trading engines
- How to properly backtest without fooling yourself
- Competitive programming patterns that map to trading problems

---

## SECTION 1: Quant Trading Foundations

### 1.1 Discretionary vs Quantitative Trading

**Discretionary**: Human makes every decision based on experience and gut.
**Quantitative**: Rules-based. Computer executes. Human defines rules.

Our system is **systematic quantitative** — rules are pre-defined, backtested, and auto-executed.

Key advantage: No emotions. A system does not panic on a red day.
Key risk: Overfitting — rules that worked in the past may not work in future.

### 1.2 Market Microstructure (How Orders Actually Work)

When you place a BUY order at ₹100:
```
Order Book (simplified):
  ASK (sellers): ₹100.05 (500 qty), ₹100.10 (300 qty), ₹100.20 (200 qty)
  BID (buyers):  ₹99.95 (400 qty), ₹99.90 (600 qty), ₹99.80 (500 qty)

Your MARKET BUY order fills at ₹100.05 (best ask) — NOT ₹100.
This difference (₹0.05) = bid-ask spread = transaction cost you always pay.

LIMIT BUY at ₹99.95 = waits in queue, may not fill if price doesn't come down.
```

**Slippage**: The difference between expected fill price and actual fill price.
- For small orders (<1% of daily volume): slippage ≈ 0.01-0.05%
- For large orders: slippage can be 0.5%+ (your order moves the price)
- Our paper broker simulates 0.02% slippage — realistic for retail size

### 1.3 Indian Market Specifics

```
Market Hours:    9:15 AM - 3:30 PM IST (Mon-Fri)
Pre-open:        9:00 - 9:15 AM (price discovery, no execution)
Post-close:      3:30 - 4:00 PM (block deals)

Circuit Limits:
  Stock circuits: ±5%, ±10%, ±20% depending on stock
  Index circuits: 10% = 45 min halt, 15% = 2h halt, 20% = close for day

Intraday rules:
  All intraday positions MUST be closed by 3:15 PM
  Broker auto-squares off at market price at 3:20 PM if you forget
  No carry forward for MIS (Margin Intraday Square-off) orders

SEBI regulations:
  Peak margin rules: you need 100% margin upfront
  F&O lot sizes: minimum lot (Nifty = 75 units, BankNifty = 25 units)
  No short selling overnight in equity (allowed intraday)
```

---

## SECTION 2: Strategy Deep Dives

### 2.1 Opening Range Breakout (ORB) — Complete Understanding

**Intuition**: The first 15 minutes of trading is price discovery.
Smart money is establishing positions. The range (High-Low) of this period = battleground.
When price breaks out of this battleground with conviction (volume) → trend is likely.

**The Math**:
```
Opening Range:
  Range_High = High of 9:15-9:30 candle
  Range_Low  = Low  of 9:15-9:30 candle
  Range_Size = Range_High - Range_Low
  Range_Pct  = (Range_Size / Range_Low) × 100

Entry Conditions (BUY):
  1. Current_Price > Range_High (breakout confirmed)
  2. Current_Volume > Avg_Volume_5d × 1.5 (conviction)
  3. Range_Pct between 0.3% and 2.0% (not too tight, not too wide)

Target  = Range_High + (Range_Size × 2.0)  [200% of range extension]
Stop    = Range_Low                          [opposite end of range]
Risk    = Entry - Stop = Range_Size          [approximately]
Reward  = Target - Entry = Range_Size × 2   [approximately]
R:R     = 2:1                               [minimum acceptable]

Example on RELIANCE at ₹2,500:
  9:15-9:30 candle: High=2,520, Low=2,490
  Range = 30 points = 1.2% of price

  At 9:45: Price = 2,525 (broke 2,520), Volume = 2x average
  → BUY at 2,525
  → Stop at 2,490 (Range_Low)
  → Target = 2,520 + (30 × 2) = 2,580

  Risk per share = 2,525 - 2,490 = ₹35
  Reward per share = 2,580 - 2,525 = ₹55
  R:R = 55/35 = 1.57 (acceptable, ideally want 2:1)
```

**When ORB Works** (trending market conditions):
- VIX is moderate (15-25)
- Stock has pre-market news or momentum
- Gap-up or gap-down stocks
- Clear directional bias in broader market

**When ORB Fails** (avoid these days):
- Choppy, range-bound market days
- Very high VIX (>30) — market reverses too fast
- Earnings day — range is huge, unpredictable
- Budget day, RBI policy day — extreme volatility

**Backtesting ORB on Nifty 50**:
- Works best on stocks: RELIANCE, HDFCBANK, INFY, TCS, ICICIBANK
- Win rate: ~52-58% in trending markets
- Average R:R when it works: 1.5-2.5
- Best months: Jan-Mar, Oct-Nov (trending periods)
- Worst months: May-July (range-bound summer doldrums)

---

### 2.2 VWAP Mean Reversion — The Complete Picture

**What is VWAP?**
Volume Weighted Average Price = the "fair value" of a stock for that day.

```
VWAP = Σ(Price × Volume) / Σ(Volume)   [calculated from 9:15 AM onwards]

Typical Price = (High + Low + Close) / 3  [used as price in VWAP calc]

Why it matters:
  - Institutional investors use VWAP as benchmark
  - They buy below VWAP (good deal), sell above VWAP (good deal)
  - This creates natural mean reversion to VWAP
```

**The Strategy**:
```
Setup:
  Price moves 1.5-2% away from VWAP
  With decreasing volume (exhaustion)
  RSI reaching overbought (>70) or oversold (<30)

Trade:
  Price 2% ABOVE VWAP + RSI > 70 → SHORT (or exit longs)
  Price 2% BELOW VWAP + RSI < 30 → LONG

Target: VWAP itself
Stop:   Maximum deviation (2.5% from VWAP)

Works best:  10:00 AM - 2:00 PM (VWAP has enough data)
Avoid:       First 30 minutes (VWAP not reliable yet)
             Last 30 minutes (closing momentum overrides)
```

---

### 2.3 Momentum / Gap & Go

**Gap Theory**:
```
Pre-market news causes stock to open higher/lower than previous close.
Gap-up: Open > Yesterday's High → strong bullish signal
Gap-down: Open < Yesterday's Low → strong bearish signal

Gap & Go: Trade the continuation of the gap

Criteria:
  Gap > 1.5% (significant)
  High volume at open (3x+ average)
  Sector support (rest of sector also moving same direction)

Trade:
  Wait for 5-min consolidation after open
  Buy breakout of consolidation high
  Stop = low of consolidation
  Target = Gap_Size × 2 extension
```

---

## SECTION 3: Backtesting Methodology — The Critical Chapter

### 3.1 Why Most Backtests Lie

**The 5 Deadly Backtesting Sins**:

**Sin 1: Look-Ahead Bias**
```python
# WRONG — using tomorrow's data in today's signal
if stock_data.iloc[i+1]['close'] > stock_data.iloc[i]['close']:
    signal = 'BUY'  # you can't know tomorrow's close today!

# CORRECT — only use data available at signal time
if stock_data.iloc[i]['close'] > stock_data.iloc[i]['vwap']:
    signal = 'BUY'
```

**Sin 2: Survivorship Bias**
```
Testing only on stocks that exist today → you miss companies that went bankrupt.
A strategy that "only buys stocks in Nifty 50" tested on today's Nifty 50
includes stocks that were added AFTER your test period.

Fix: Use point-in-time universe (what was in Nifty 50 on that actual date).
```

**Sin 3: Overfitting (Curve Fitting)**
```
You run 1000 parameter combinations.
You find: RSI(17), SMA(23), volume_ratio(2.3) gives 80% win rate.
This is NOISE, not signal.

Rule: Fewer parameters = more robust
ORB with 3 params (range_pct, volume_ratio, target_mult) is MORE reliable
than a complex strategy with 15 parameters.

Test: If your strategy fails with params slightly changed (18 vs 17),
it's overfitted. Robust strategies work across a range of params.
```

**Sin 4: Not accounting for transaction costs**
```
Gross return: +40%
Brokerage:    -8%  (2 trades/day × ₹20 × 250 days = ₹10,000 on ₹1L capital)
Slippage:     -4%
Taxes/STT:    -3%
Net return:   +25%  ← this is what you actually get
```

**Sin 5: Ignoring regime changes**
```
A strategy working in 2020 (high volatility, trending) may fail in 2023 (choppy).
Always test across multiple market regimes.
```

### 3.2 Proper Backtesting Framework

```
Data Split:
  Training set:   60% of data  (build strategy, find params)
  Validation set: 20% of data  (tune params, avoid overfitting)
  Test set:       20% of data  (NEVER touch until final evaluation)

Walk-Forward Testing (Gold Standard):
  Train on months 1-6
  Test on month 7
  Train on months 2-7
  Test on month 8
  ... repeat
  This simulates real-world conditions.
```

### 3.3 Key Metrics to Evaluate a Strategy

```
Sharpe Ratio = (Annual Return - Risk Free Rate) / Annual Std Dev
  > 1.0 = acceptable
  > 1.5 = good
  > 2.0 = excellent
  Risk free rate in India ≈ 6.5% (repo rate)

Max Drawdown = Largest peak-to-trough loss in %
  < 10% = very safe
  10-20% = acceptable
  > 20% = risky for most retail traders

Win Rate
  > 55% for momentum strategies
  > 45% for trend strategies (lower win rate, higher R:R)

Profit Factor = Total Gross Profit / Total Gross Loss
  > 1.5 = good
  > 2.0 = excellent

Calmar Ratio = Annual Return / Max Drawdown
  > 2.0 = good risk-adjusted return

Expectancy (per trade) = (Win Rate × Avg Win) - (Loss Rate × Avg Loss)
  Must be POSITIVE for strategy to be profitable long term

Example:
  Win Rate = 55%, Avg Win = 0.4%, Avg Loss = 0.3%
  Expectancy = (0.55 × 0.4) - (0.45 × 0.3) = 0.22 - 0.135 = 0.085% per trade
  2 trades/day → 0.17% daily → matches our 0.1-0.2% target ✓
```

---

## SECTION 4: DSA for Algo Trading Systems

### 4.1 Why DSA Matters Here

Our system processes data for 100 stocks every 5 minutes = 20 calculations/second.
Wrong data structures → system lags → missed signals → money lost.

### 4.2 Core Data Structures Used

**Deque (double-ended queue) — Rolling Windows**
```python
from collections import deque

class RollingWindow:
    """O(1) push, O(1) pop. Perfect for last-N candles."""
    def __init__(self, maxlen: int):
        self.data = deque(maxlen=maxlen)

    def push(self, value: float):
        self.data.append(value)

    def sum(self) -> float:
        return sum(self.data)   # O(N) but N is small (14, 20, etc.)

    def sma(self) -> float:
        return self.sum() / len(self.data) if self.data else 0

# Usage: Rolling 14-period RSI, Rolling 20-period Bollinger
```

**Min-Max Heap — Stock Scanner Ranking**
```python
import heapq

class TopStocksHeap:
    """Always maintain top-K stocks by score. O(log K) per insertion."""
    def __init__(self, k: int):
        self.k = k
        self.heap = []   # min-heap (negate scores for max-heap)

    def push(self, symbol: str, score: float):
        heapq.heappush(self.heap, (score, symbol))
        if len(self.heap) > self.k:
            heapq.heappop(self.heap)  # remove lowest score

    def get_top_k(self) -> list:
        return sorted(self.heap, reverse=True)

# Usage: Scanner ranks 100 stocks, we only need top 20
```

**Sliding Window Maximum — Rolling High/Low for ORB**
```python
from collections import deque

def sliding_window_max(arr: list, k: int) -> list:
    """
    O(n) solution using monotonic deque.
    Used for: Rolling high of last K candles, Range detection.
    """
    result = []
    dq = deque()   # stores indices

    for i, val in enumerate(arr):
        # Remove elements outside window
        while dq and dq[0] < i - k + 1:
            dq.popleft()

        # Remove smaller elements (maintain decreasing order)
        while dq and arr[dq[-1]] < val:
            dq.pop()

        dq.append(i)

        if i >= k - 1:
            result.append(arr[dq[0]])

    return result

# Usage: Find rolling 15-min high for ORB detection across candles
```

### 4.3 Algorithm Patterns in Trading

**Prefix Sum — Cumulative P&L**
```python
daily_pnl = [25, -15, 30, -10, 40, 20, -5]  # daily returns

# Build prefix sum
prefix = [0] * (len(daily_pnl) + 1)
for i, p in enumerate(daily_pnl):
    prefix[i+1] = prefix[i] + p

# Query: P&L from day 2 to day 5 → O(1)
pnl_range = prefix[5] - prefix[2]  # = 30 + (-10) + 40 = 60
```

**Event-Driven Backtesting Engine Structure**
```
class BacktestEngine:
    events = PriorityQueue()   # sorted by timestamp

    def run():
        while events not empty:
            event = events.get()

            if event.type == CANDLE:
                # Generate signals from strategies
                signals = strategy.scan(event.data)
                for signal in signals:
                    events.put(OrderEvent(signal))

            elif event.type == ORDER:
                # Fill order (simulate)
                fill = broker.fill(event.order, market_price)
                events.put(FillEvent(fill))

            elif event.type == FILL:
                # Update portfolio
                portfolio.update(event.fill)

    # Key insight: events are processed in time order
    # This prevents look-ahead bias naturally
```

---

## SECTION 5: Competitive Programming Patterns → Trading

### LC Problems Mapped to Trading Concepts

| LeetCode Problem | Trading Application |
|---|---|
| LC 121: Best Time to Buy/Sell Stock | Basic P&L maximization, single trade |
| LC 122: Buy/Sell Stock II (multiple) | Multi-trade P&L calculation |
| LC 309: With Cooldown | Post-loss waiting period (risk rule) |
| LC 239: Sliding Window Maximum | Rolling high/low for ORB |
| LC 480: Sliding Window Median | Real-time volatility calculation |
| LC 295: Find Median from Data Stream | Live median price tracking |
| LC 23: Merge K Sorted Lists | Merging order books from multiple stocks |
| LC 253: Meeting Rooms II | Trade scheduling, concurrent position limits |

### Key Pattern: Sliding Window Maximum for ORB
```python
# LeetCode 239 directly applies to finding rolling high/low
# This is what our ORB strategy uses internally

def get_opening_range(candles: list, window: int = 1) -> tuple:
    """
    Find high and low of first `window` candles.
    O(n) with deque.
    """
    highs = [c["high"] for c in candles[:window]]
    lows  = [c["low"]  for c in candles[:window]]
    return max(highs), min(lows)
```

---

## SECTION 6: Structured Learning Roadmap

### Week 1-2: Foundations
- [ ] Understand market microstructure (bid-ask, slippage, circuit limits)
- [ ] Paper trade manually (no code) for 5 days
- [ ] Study ORB strategy: read 3 research papers
- [ ] Calculate ORB on 10 historical days manually
- [ ] DSA: Implement deque-based rolling SMA from scratch

### Week 3-4: First Backtest
- [ ] Write ORB backtest in Python using yfinance data
- [ ] Test on RELIANCE for 1 year of data
- [ ] Calculate: win rate, avg win, avg loss, Sharpe, max drawdown
- [ ] Identify which market conditions ORB fails
- [ ] DSA: Implement sliding window maximum

### Week 5-6: VWAP Strategy
- [ ] Understand VWAP math completely
- [ ] Implement VWAP indicator in Python
- [ ] Backtest VWAP mean reversion on 5 stocks
- [ ] Compare: VWAP vs ORB on same data period
- [ ] DSA: Implement prefix sum for cumulative P&L queries

### Week 7-8: Risk Management Math
- [ ] Kelly Criterion: understand formula, implement
  - Kelly % = (Win Rate × Avg Win/Avg Loss - Loss Rate) / (Avg Win/Avg Loss)
- [ ] Fixed fraction position sizing
- [ ] Max drawdown calculation and visualization
- [ ] LC 121, 122 (buy/sell stock problems)

### Week 9-10: System Understanding
- [ ] Read all agent implementation docs
- [ ] Trace a complete trade through the system (signal → order → P&L → goal)
- [ ] Understand how each setting in UI affects trading behavior
- [ ] LC 239 (sliding window max), LC 295 (median data stream)

### Month 2: Iteration
- [ ] Review 30 days of paper trading results
- [ ] Identify which days/conditions your strategy failed
- [ ] Propose one parameter change, backtest it
- [ ] Learn: what is Sharpe ratio telling you?
- [ ] Understand: why does our 0.1-0.2% daily target translate to 26-53% annually?

### Month 3+: Advanced
- [ ] Options basics (calls, puts, Greeks)
- [ ] Options selling strategies (weekly premium collection)
- [ ] Statistical analysis of strategy performance
- [ ] Correlation between strategies (diversification benefit)
- [ ] Walk-forward testing implementation

---

## Key Mental Models to Internalize

**1. Expectancy is everything**
A strategy with 40% win rate can be profitable if avg win is 3× avg loss.
A strategy with 70% win rate can lose money if avg loss is 5× avg win.

**2. Risk of ruin**
If you risk 25% per trade, 4 consecutive losses = 0.
If you risk 1% per trade, you need 459 consecutive losses to lose 99%.
This is why our max risk per trade is 1%.

**3. The market is not your enemy**
It is a random walk with drift (upward bias long term).
Your edge is small but consistent. 0.1% daily × 250 days = 28% annual.
Consistency > brilliance.

**4. Paper trading ≠ Real trading (emotionally)**
You will break rules live that you follow perfectly on paper.
This is why the system enforces rules programmatically — removes human emotion.

**5. Strategy decay**
Every strategy eventually stops working as more people use it.
This is why our system is pluggable — you need to add new strategies over time.
The scanner and LLM layer help discover new patterns.
