# Functional Specification

> **Project:** Paper Trading Platform
> **Version:** 1.0
> **Date:** 2026-02-24
> **Status:** Active

---

## Table of Contents

1. [User Stories](#1-user-stories)
2. [Paper vs Live Trading Rules](#2-paper-vs-live-trading-rules)
3. [Risk Management Rules](#3-risk-management-rules)
4. [Goal Tracking Methodology](#4-goal-tracking-methodology)
5. [Backtesting Workflow](#5-backtesting-workflow)
6. [Settings Change Behavior](#6-settings-change-behavior)
7. [Error Scenarios and User Messages](#7-error-scenarios-and-user-messages)

---

## 1. User Stories

### 1.1 Authentication

**US-001: User Login**
As a trader, I want to log in with my username and password
so that I can access my trading dashboard securely.

Acceptance Criteria:
- Given valid credentials, user receives JWT access + refresh tokens
- Given invalid credentials, user sees: Invalid username or password
- Given 5 failed attempts in 15 min, account is temporarily locked
- JWT access token expires in 1 hour; refresh token in 7 days
- All subsequent API calls require Authorization: Bearer JWT header

**US-002: Token Refresh**
As a trader with an expired access token, I want automatic token refresh
so that my session continues without re-login.

Acceptance Criteria:
- Frontend automatically calls POST /auth/refresh when 401 received
- If refresh token is also expired, user is redirected to login page
- Refresh token is rotated on each use (new token issued)

---

### 1.2 Trading Operations

**US-010: Start Trading**
As a trader, I want to start automated trading with a single button click
so that strategies begin executing on the next market tick.

Acceptance Criteria:
- At least one strategy must be enabled before trading can start
- Active broker credentials must be valid (verified at start)
- Market must be open (09:15-15:30 IST Mon-Fri, non-holiday)
- Dashboard shows real-time status: Trading Active
- WebSocket emits SYSTEM_STATUS event with trading_active=true
- First trade tick fires within the configured cycle interval

**US-011: Stop Trading**
As a trader, I want to stop automated trading immediately
so that no new orders are placed.

Acceptance Criteria:
- Stop is immediate: next scheduler tick is suppressed
- Orders currently being placed are NOT cancelled (already submitted)
- Open positions remain open; user must close manually
- WebSocket emits SYSTEM_STATUS with trading_active=false

**US-012: View Live Trades**
As a trader, I want to see all trades executed today in real-time
so that I can monitor my trading activity.

Acceptance Criteria:
- Trades list shows: symbol, side, qty, price, PnL, strategy, time
- New trades appear instantly via WebSocket without page refresh
- Filter by mode (paper/live), strategy, symbol, date range
- Paginated: 20 per page, sorted by time descending

**US-013: View Open Positions**
As a trader, I want to see all open positions with live PnL
so that I can decide whether to close any position.

Acceptance Criteria:
- Shows: symbol, qty, avg price, LTP, unrealized PnL, PnL%
- LTP and PnL update every N seconds (configured by tick interval)
- Manual close button available per position
- Paper and Live positions shown in separate tabs

---
### 1.3 Strategy Management

**US-020: Enable Strategy**
As a trader, I want to enable an ORB strategy
so that it starts generating trade signals.

Acceptance Criteria:
- Strategy config must be complete before enabling
- Enable takes effect on the very next trading cycle
- Dashboard strategy list shows ENABLED badge immediately
- WebSocket STRATEGY_ENABLED event sent to all connected clients

**US-021: Configure Strategy Parameters**
As a trader, I want to change ORB period from 15 to 30 minutes
so that signals use the new breakout window.

Acceptance Criteria:
- Parameter validation: ORB period must be 1-60 minutes
- Change takes effect on the next trading cycle (no restart)
- Config change is persisted in DB
- ORB high/low tracking resets after period change

**US-022: Disable Strategy with Open Positions**
As a trader, I want to disable a strategy that has open positions.

Acceptance Criteria:
- System shows warning: 2 open positions exist for ORB strategy
- System prevents disable until all positions are closed
- User can close all positions from the same dialog before disabling

---

### 1.4 Broker Management

**US-030: Switch Broker**
As a trader, I want to switch from Dhan to Zerodha
so that orders are placed through my preferred broker.

Acceptance Criteria:
- Credentials are validated before switch completes
- Existing open positions are NOT automatically transferred
- User is warned if there are pending orders during switch
- Switch completes within 15 seconds or shows error
- Next trading cycle uses new broker

**US-031: Test Broker Connection**
As a trader, I want to test my broker credentials
before saving them.

Acceptance Criteria:
- POST /api/v1/brokers/test-connection returns success or error within 10s
- On success: shows broker account name and available margin
- On failure: shows specific error (invalid key, IP not whitelisted, etc.)

---

### 1.5 Goal Management

**US-040: Create Daily PnL Goal**
As a trader, I want to set a daily PnL target of Rs 2000
so that I get notified when I achieve it.

Acceptance Criteria:
- Goal requires: name, type (DAILY_PNL), target (>0), period dates
- Progress bar shows real-time completion percentage
- Notification (WebSocket GOAL_COMPLETED) fires when target is reached
- Completed goals are archived but still visible in history

**US-041: Track Win Rate Goal**
As a trader, I want to track a 60% win rate goal for the week
so that I can measure strategy performance.

Acceptance Criteria:
- Win rate = closed winning trades / total closed trades * 100
- Only closed trades within goal period are counted
- Progress updates after each trade closes
- Minimum 5 trades required before win rate is shown

---

### 1.6 Backtesting

**US-050: Run Backtest**
As a trader, I want to backtest my ORB strategy on historical data
so that I can evaluate performance before going live.

Acceptance Criteria:
- Select: strategy, date range (max 1 year back), initial capital
- Backtest runs asynchronously; progress shown via WebSocket
- Results include: total PnL, win rate, max drawdown, Sharpe ratio
- Trade-by-trade breakdown downloadable as CSV
- Historical data sourced from Upstox or Alpha Vantage API

---
## 2. Paper vs Live Trading Rules

### 2.1 Operational Rules

**Rule P1: Independent Execution**
Paper and Live trading run fully independently.
A Live circuit breaker trip does NOT stop Paper trading.

**Rule P2: Shared Market Data**
Both modes use the same market data feed.
Market data is fetched once from the Live broker per tick.

**Rule P3: Paper Never Calls External Broker**
Paper mode fills orders immediately using the last known LTP.
No HTTP request is ever made to any external broker in Paper mode.

**Rule P4: Slippage Simulation**
Paper mode applies configurable slippage to simulate real execution.
Default: 2 basis points (0.02%) of LTP added to BUY, subtracted from SELL.

**Rule P5: Separate Risk Limits**
Paper mode has its own max_daily_loss and max_open_positions limits.
These are configured independently from Live mode limits.

**Rule P6: Data Isolation**
All Paper trades, positions, and PnL are tagged mode=paper in DB.
Dashboard P&L charts show Paper and Live data in separate views.

**Rule P7: Simultaneous Operation**
Both Paper and Live can be active at the same time.
Useful for running strategy comparison: same signal, different execution.

---

## 3. Risk Management Rules

### 3.1 Complete Risk Rule Enumeration

**Rule R1: Daily Loss Limit (Circuit Breaker)**
If cumulative realized + unrealized PnL for the day falls below
-max_daily_loss, ALL new orders are blocked immediately.
The circuit breaker remains tripped until:
  a) Manual reset by user via UI, or
  b) Automatic reset at market open next trading day

**Rule R2: Maximum Open Positions**
No new entry orders are placed if open_positions_count >= max_open_positions.
This applies per mode (paper and live counted separately).
Default: max_open_positions = 3 per mode.

**Rule R3: Maximum Trades Per Day Per Strategy**
Each strategy enforces its own max_trades_per_day limit.
ORB default: 2 trades per day (1 BUY breakout + 1 SELL breakdown).
VWAP default: 5 trades per day.
Momentum default: 3 trades per day.

**Rule R4: Stop Loss Enforcement**
Each strategy defines stop_loss_pct.
When position loss >= stop_loss_pct of entry price, close order is placed.
Stop loss is checked on every LTP update (each scheduler tick).

**Rule R5: Target Profit Enforcement**
Each strategy defines target_pct.
When position gain >= target_pct, close order is placed automatically.

**Rule R6: Market Hours Enforcement**
No new orders outside market hours: 09:15-15:30 IST Mon-Fri.
Public holidays are checked against NSE holiday calendar.
Pre-market (09:00-09:15) orders are queued, not immediately placed.

**Rule R7: Expiry Day Restrictions**
On weekly F&O expiry day (Thursday), no new positions after 15:00 IST.
This rule is configurable (can be disabled in settings).

**Rule R8: Daily Loss Warning Threshold**
At 80% of max_daily_loss, a WebSocket RISK_ALERT is sent.
Trading continues but user is visually warned on dashboard.

**Rule R9: Single Direction Per Symbol**
A strategy cannot hold simultaneous LONG and SHORT on the same symbol.
New entry signal in opposite direction triggers close of existing position.

**Rule R10: Broker Error Handling**
If a broker order fails 3 consecutive times for the same signal,
the strategy is auto-disabled and user is notified via WebSocket.
Manual re-enable required after investigating broker logs.

---
## 4. Goal Tracking Calculation Methodology

### 4.1 Goal Types and Computation

| Goal Type | Formula | Computed From | Update Trigger |
|-----------|---------|---------------|----------------|
| DAILY_PNL | SUM(pnl) WHERE date=today | trades table | On each trade close |
| WEEKLY_PNL | SUM(pnl) WHERE week=current | trades table | On each trade close |
| TRADE_COUNT | COUNT(trades) WHERE date=today | trades table | On each trade entry |
| WIN_RATE | wins/total*100 WHERE period | trades table | On each trade close |

### 4.2 Win Rate Calculation Detail

```text
wins  = COUNT(trades WHERE pnl > 0 AND closed_at BETWEEN period_start AND period_end)
total = COUNT(trades WHERE status=closed AND closed_at BETWEEN period_start AND period_end)

IF total < 5:
    progress = 0  (insufficient data)
ELSE:
    win_rate = wins / total * 100
    progress = win_rate  (target: e.g. 60.0)
```

### 4.3 Progress Percentage Display

```text
pct_complete = MIN(current_value / target_value * 100, 100.0)

Display rules:
  0-25%:   Red progress bar
  25-75%:  Yellow/orange progress bar
  75-99%:  Green progress bar
  100%:    Goal completed badge + confetti animation
```

---

## 5. Backtesting Workflow

### 5.1 Backtest Execution Sequence

```text
[1] User submits backtest request:
    {strategy_id, start_date, end_date, initial_capital}

[2] Validation:
    - Date range max 365 days
    - start_date < end_date
    - initial_capital > 10000
    - Strategy must exist and have valid config

[3] Create BacktestRun record in DB (status=pending)
[4] Queue async task (Celery or asyncio background task)
[5] Return job_id to client immediately (202 Accepted)

[6] Background worker fetches OHLCV data day-by-day
[7] For each candle: run strategy.evaluate(candle)
[8] Simulate fills using PaperBroker logic
[9] Track positions, PnL, drawdown
[10] Update progress: Redis HSET backtest:status:{job_id} pct N
[11] WebSocket broadcasts progress to UI
[12] On completion: store results in BacktestRun.result JSONB
```

### 5.2 Backtest Result Schema

```python
class BacktestResult(BaseModel):
    total_pnl:        float
    total_trades:     int
    winning_trades:   int
    losing_trades:    int
    win_rate:         float
    max_drawdown:     float
    max_drawdown_pct: float
    sharpe_ratio:     float
    avg_win:          float
    avg_loss:         float
    profit_factor:    float  # gross_profit / gross_loss
    final_capital:    float
    cagr:             float
    trades:           list[TradeSnapshot]
```

---
## 6. Settings Change Behavior

### 6.1 Immediate Effect (No Restart Required)

| Setting Key | Effect | When Applied |
|-------------|--------|--------------|
| max_daily_loss | Risk check uses new value | Next trade attempt |
| max_open_positions | Enforced from next tick | Next trade attempt |
| cycle_interval_seconds | Scheduler rescheduled | Within 5 seconds |
| active_broker | BrokerFactory.reload() called | Immediately |
| llm_provider | LLMService.reload() called | Immediately |
| llm_enabled | LLM calls enabled/disabled | Next trade |
| strategy.{id}.enabled | Strategy registered/deregistered | Next tick |
| slippage_bps | PaperBroker uses new value | Next paper order |
| risk_warning_threshold_pct | Alert at new threshold | Next risk check |

### 6.2 Requires Restart

| Setting Key | Reason | User Message |
|-------------|--------|--------------|
| database_url | DB pool must be recreated | App restart required |
| redis_url | Redis pool must be recreated | App restart required |
| jwt_secret | Invalidates all sessions | All users will be logged out |
| encryption_key | Re-encrypt all stored keys | Migration script required |

### 6.3 Settings That Cannot Be Changed While Trading

The following settings return 409 Conflict if trading is active:
- active_broker (safe: pauses trading first, then switches)
- max_daily_loss (could retroactively breach limit)

---

## 7. Error Scenarios and User-Facing Messages

### 7.1 Authentication Errors

| Error Code | HTTP Status | User Message |
|------------|-------------|--------------|
| INVALID_CREDENTIALS | 401 | Invalid username or password. |
| ACCOUNT_LOCKED | 423 | Account locked. Try again in 15 minutes. |
| TOKEN_EXPIRED | 401 | Session expired. Please log in again. |
| INVALID_TOKEN | 401 | Invalid token. Please log in again. |
| FORBIDDEN | 403 | You do not have permission to perform this action. |

### 7.2 Trading Errors

| Error Code | HTTP Status | User Message |
|------------|-------------|--------------|
| MARKET_CLOSED | 409 | Market is closed. Trading will resume at 09:15 IST. |
| NO_STRATEGIES_ENABLED | 409 | Enable at least one strategy before starting. |
| BROKER_NOT_CONFIGURED | 409 | Configure broker credentials in Settings. |
| DAILY_LOSS_EXCEEDED | 403 | Daily loss limit reached. Trading halted. |
| MAX_POSITIONS | 403 | Maximum open positions reached. Close a position first. |
| BROKER_API_FAILURE | 503 | Broker API error. Order not placed. Retrying. |
| CIRCUIT_BREAKER_OPEN | 403 | Trading halted: daily loss limit exceeded. |

### 7.3 Settings Errors

| Error Code | HTTP Status | User Message |
|------------|-------------|--------------|
| VALIDATION_ERROR | 422 | Invalid value for {field}: {reason} |
| BROKER_INVALID_CREDS | 400 | Cannot connect to {broker}. Check API key and secret. |
| BROKER_IP_BLOCKED | 400 | IP not whitelisted. Add server IP in broker portal. |
| LLM_CONNECT_FAILED | 400 | Cannot connect to {provider}. Check API key. |
| SWITCH_IN_PROGRESS | 409 | Broker switch already in progress. Please wait. |

### 7.4 Strategy Errors

| Error Code | HTTP Status | User Message |
|------------|-------------|--------------|
| CONFIG_INCOMPLETE | 400 | Complete strategy configuration before enabling. |
| HAS_OPEN_POSITIONS | 409 | Close {n} open position(s) before disabling {name}. |
| STRATEGY_NOT_FOUND | 404 | Strategy not found. |
| STRATEGY_ERROR_STATE | 409 | Strategy is in error state. Acknowledge error first. |

---

*End of Functional Specification*