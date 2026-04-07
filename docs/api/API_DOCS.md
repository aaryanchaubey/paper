# API Documentation

> **Project:** Paper Trading Platform
> **Version:** 1.0
> **Date:** 2026-02-24
> **Base URL:** http://localhost:8000/api/v1

---

## Table of Contents

1. [Authentication](#1-authentication)
2. [Trading Control](#2-trading-control)
3. [Trades](#3-trades)
4. [Positions](#4-positions)
5. [Strategies](#5-strategies)
6. [Brokers](#6-brokers)
7. [LLM Providers](#7-llm-providers)
8. [Settings](#8-settings)
9. [Goals](#9-goals)
10. [Backtest](#10-backtest)
11. [Dashboard](#11-dashboard)
12. [WebSocket Events](#12-websocket-events)
13. [Authentication Format](#13-authentication-format)
14. [Error Response Format](#14-error-response-format)
15. [Rate Limiting](#15-rate-limiting)
16. [Example curl Commands](#16-example-curl-commands)

---

## 1. Authentication

### POST /auth/login
Login and obtain JWT tokens.

**Request:**
```python
POST /api/v1/auth/login
Content-Type: application/json

{
  username: trader1,
  password: mypassword123
}
```

**Response 200:**
```python
{
  access_token:  eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...,
  refresh_token: dXNlcjp0b2tlbjEyMzQ...,
  token_type:    bearer,
  expires_in:    3600
}
```

**Response 401:**
```python
{
  error: { code: INVALID_CREDENTIALS, message: Invalid username or password }
}
```

### POST /auth/refresh
Refresh expired access token.

**Request:**
```python
POST /api/v1/auth/refresh
{ refresh_token: dXNlcjp0b2tlbjEyMzQ... }
```

### POST /auth/logout
Invalidate current session. Requires Authorization header.

---
## 2. Trading Control

### POST /trading/start
Start automated trading. Requires JWT.

**Request:** No body required.

**Response 200:**
```python
{
  status:   started,
  message:  Trading started successfully.,
  broker:   dhan,
  strategies_active: [ORB, VWAP]
}
```

**Response 409:** Market closed, no strategies enabled, or already running.

### POST /trading/stop
Stop automated trading immediately.

**Response 200:**
```python
{ status: stopped, message: Trading stopped. Open positions remain active. }
```

### GET /trading/status
Get current trading engine status.

**Response 200:**
```python
{
  trading_active:        true,
  broker:                dhan,
  llm_provider:          openai,
  paper_active:          false,
  live_active:           true,
  market_open:           true,
  circuit_breaker_live:  false,
  circuit_breaker_paper: false,
  enabled_strategies:    [ORB, VWAP],
  daily_pnl_live:        1250.50,
  daily_pnl_paper:       2100.00
}
```

---

## 3. Trades

### GET /trades
List trades with optional filters.

**Query Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| page | int | 1 | Page number |
| page_size | int | 20 | Results per page (max 100) |
| mode | str | all | paper, live, or all |
| strategy_id | uuid | null | Filter by strategy |
| symbol | str | null | Filter by symbol |
| date_from | date | null | Start date YYYY-MM-DD |
| date_to | date | null | End date YYYY-MM-DD |
| status | str | all | open, closed, cancelled, all |
| sort_by | str | created_at | Field to sort by |
| order | str | desc | asc or desc |

**Response 200:**
```python
{
  items: [
    {
      id:            550e8400-e29b-41d4-a716-446655440000,
      symbol:        NIFTY50,
      side:          BUY,
      qty:           50,
      entry_price:   22450.50,
      exit_price:    22580.00,
      pnl:           6475.00,
      status:        closed,
      mode:          live,
      broker:        dhan,
      strategy_name: ORB,
      llm_rationale: Strong breakout above ORB high with volume confirmation,
      created_at:    2026-02-24T09:30:05Z
    }
  ],
  total: 142, page: 1, page_size: 20, total_pages: 8
}
```

### GET /trades/{trade_id}
Get single trade by ID. Returns 404 if not found.

---
## 4. Positions

### GET /positions
List open positions.

**Query Parameters:** mode (paper/live/all), symbol

**Response 200:**
```python
{
  items: [
    {
      id:             uuid,
      symbol:         BANKNIFTY,
      qty:            25,
      avg_price:      48200.00,
      ltp:            48350.00,
      unrealized_pnl: 3750.00,
      pnl_pct:        0.31,
      mode:           live,
      status:         open,
      strategy_name:  VWAP,
      opened_at:      2026-02-24T10:15:00Z
    }
  ],
  total_unrealized_pnl: 3750.00
}
```

### POST /positions/{position_id}/close
Manually close an open position at market price.

**Response 200:**
```python
{ message: Position closed, realized_pnl: 3750.00 }
```

---

## 5. Strategies

### GET /strategies
List all strategies.

**Response 200:**
```python
{
  items: [
    { id: uuid, name: My ORB, type: ORB, enabled: true, config: {...} }
  ],
  total: 3
}
```

### PUT /strategies/{id}/enable
Enable a strategy. Returns 409 if config incomplete.

### PUT /strategies/{id}/disable
Disable a strategy. Returns 409 if open positions exist.

### PUT /strategies/{id}/config
Update strategy configuration.

**Request (ORB example):**
```python
{
  orb_period_minutes: 30,
  stop_loss_pct:      0.5,
  target_pct:         1.0,
  lot_size:           50,
  max_trades_per_day: 2
}
```

---

## 6. Brokers

### GET /brokers
List available brokers and active broker.

```python
{
  active: dhan,
  available: [
    { name: paper,   label: Paper Trading,   configured: true },
    { name: dhan,    label: Dhan,            configured: true },
    { name: shoonya, label: Shoonya/Finvasia, configured: false },
    { name: zerodha, label: Zerodha Kite,    configured: false }
  ]
}
```

### POST /brokers/test-connection
Test broker connection with given credentials.

**Request:**
```python
{ broker: zerodha, api_key: abc123, api_secret: xyz789 }
```

**Response 200:**
```python
{ connected: true, account_name: Trader Name, available_margin: 150000.00 }
```

---
## 7. LLM Providers

### GET /llm/providers
List available LLM providers.

```python
{
  active: openai,
  available: [
    { name: openai,    model: gpt-4o,                 configured: true },
    { name: anthropic, model: claude-opus-4-6,        configured: false },
    { name: google,    model: gemini/gemini-2.0-flash, configured: false },
    { name: local,     model: ollama/llama3.2,        configured: true }
  ]
}
```

### POST /llm/test
Test LLM provider connection.

**Request:** { provider: anthropic, api_key: sk-ant-abc123 }
**Response 200:** { connected: true, model: claude-opus-4-6, latency_ms: 850 }

---

## 8. Settings

### GET /settings
Get all settings (sensitive values masked).

```python
{
  settings: [
    { key: max_daily_loss,       value: 5000,      value_type: float,  requires_restart: false },
    { key: max_open_positions,   value: 3,         value_type: int,    requires_restart: false },
    { key: cycle_interval_secs,  value: 30,        value_type: int,    requires_restart: false },
    { key: active_broker,        value: dhan,      value_type: str,    requires_restart: false },
    { key: llm_provider,         value: openai,    value_type: str,    requires_restart: false },
    { key: llm_enabled,          value: true,      value_type: bool,   requires_restart: false },
    { key: dhan_api_key,         value: [ENCRYPTED], value_type: str,  encrypted: true },
    { key: slippage_bps,         value: 2,         value_type: int,    requires_restart: false }
  ]
}
```

### PUT /settings/{key}
Update a single setting.

**Request:** { value: 10000 }
**Response 200:** { key: max_daily_loss, value: 10000, requires_restart: false }

---

## 9. Goals

### GET /goals
List all goals with progress.

### POST /goals
Create a new goal.

**Request:**
```python
{
  name:         Daily PnL Target,
  goal_type:    DAILY_PNL,
  target_value: 2000.0,
  period_start: 2026-02-24,
  period_end:   2026-02-24
}
```

**Response 201:**
```python
{
  id:            uuid,
  name:          Daily PnL Target,
  goal_type:     DAILY_PNL,
  target_value:  2000.0,
  current_value: 0.0,
  pct_complete:  0.0,
  status:        active,
  period_start:  2026-02-24,
  period_end:    2026-02-24
}
```

### GET /goals/{id}
Get goal by ID with current progress.

### DELETE /goals/{id}
Delete a goal (only if not completed).

---
## 10. Backtest

### POST /backtest/run
Submit a backtest job.

**Request:**
```python
{
  strategy_id:     uuid,
  start_date:      2026-01-01,
  end_date:        2026-02-24,
  initial_capital: 100000.0
}
```

**Response 202 Accepted:**
```python
{ job_id: uuid, status: pending, message: Backtest queued successfully }
```

### GET /backtest/{job_id}/status
Poll backtest job status.

```python
{ job_id: uuid, status: running, progress_pct: 45 }
```

### GET /backtest/{job_id}/results
Get completed backtest results.

```python
{
  job_id:         uuid,
  status:         completed,
  result: {
    total_pnl:        18500.00,
    total_trades:     42,
    win_rate:         61.9,
    max_drawdown:     -4200.00,
    max_drawdown_pct: -4.2,
    sharpe_ratio:     1.85,
    profit_factor:    2.3,
    final_capital:    118500.00,
    cagr:             22.1
  }
}
```

### GET /backtest
List all backtest runs (paginated).

### DELETE /backtest/{job_id}
Delete a backtest run and its results.

---

## 11. Dashboard

### GET /dashboard/summary
Get today trading summary for dashboard cards.

```python
{
  live: {
    daily_pnl:         1250.50,
    open_positions:    2,
    trades_today:      5,
    win_rate_today:    60.0
  },
  paper: {
    daily_pnl:         2100.00,
    open_positions:    3,
    trades_today:      8,
    win_rate_today:    75.0
  }
}
```

### GET /dashboard/pnl-chart
Get PnL time series for charting.

**Query Params:** mode (paper/live), period (today/week/month/year)

```python
{
  mode:   live,
  period: today,
  data: [
    { ts: 2026-02-24T09:30:00Z, pnl: 650.00 },
    { ts: 2026-02-24T10:15:00Z, pnl: 1250.50 }
  ]
}
```

---
## 12. WebSocket Events

### Connection

```text
ws://host:8000/ws?token=JWT_ACCESS_TOKEN

On connection: server sends SYSTEM_STATUS immediately
Heartbeat: client sends {type: PING} every 30s
```

### Events Reference

| Event | Direction | Key Fields in Payload |
|-------|-----------|-----------------------|
| TRADE_EXECUTED | S->C | trade_id, symbol, side, qty, price, mode, strategy |
| POSITION_UPDATE | S->C | position_id, symbol, ltp, unrealized_pnl, pnl_pct |
| POSITION_CLOSED | S->C | position_id, symbol, realized_pnl |
| RISK_ALERT | S->C | alert_type, current_loss, limit, pct_used, action |
| GOAL_PROGRESS | S->C | goal_id, name, current, target, pct_complete |
| GOAL_COMPLETED | S->C | goal_id, name, completed_at |
| CYCLE_TICK | S->C | tick_number, timestamp, symbols_scanned |
| SYSTEM_STATUS | S->C | trading_active, broker, llm_provider, market_open |
| SETTINGS_UPDATED | S->C | key, value, requires_restart |
| STRATEGY_ENABLED | S->C | strategy_id, name |
| STRATEGY_DISABLED | S->C | strategy_id, name |
| ERROR | S->C | code, message, severity, timestamp |
| SUBSCRIBE | C->S | symbols: [NIFTY50, BANKNIFTY] |
| UNSUBSCRIBE | C->S | symbols: [BANKNIFTY] |
| PING | C->S | (none) |
| PONG | S->C | ts (ISO timestamp) |

---

## 13. Authentication Format

All protected endpoints require:

```text
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

JWT Payload structure:
```python
{
  sub:  user-uuid,
  username: trader1,
  exp:  1740700000,
  iat:  1740696400,
  type: access
}
```

WebSocket auth: pass token as query param: ws://host/ws?token=ACCESS_TOKEN

---

## 14. Error Response Format

All errors return a consistent JSON envelope:

```python
{
  error: {
    code:       string,   // Machine-readable error code
    message:    string,   // Human-readable message
    details:    object,   // Optional field-level details
    request_id: string,   // UUID for support tracing
    timestamp:  string    // ISO-8601 UTC
  }
}
```

Common HTTP Status Codes:
| Status | Meaning | When Used |
|--------|---------|-----------|
| 200 | OK | Successful GET, PUT |
| 201 | Created | Successful POST (resource created) |
| 202 | Accepted | Async job submitted (backtest) |
| 400 | Bad Request | Invalid input values |
| 401 | Unauthorized | Missing or invalid JWT |
| 403 | Forbidden | Valid JWT but insufficient permission |
| 404 | Not Found | Resource does not exist |
| 409 | Conflict | Business rule violation |
| 422 | Unprocessable Entity | Pydantic validation failed |
| 429 | Too Many Requests | Rate limit exceeded |
| 500 | Internal Server Error | Unexpected server error |
| 503 | Service Unavailable | Broker or external API down |

---
## 15. Rate Limiting

Rate limiting is applied per IP address using Redis counters.

| Endpoint Group | Limit | Window | Reset |
|----------------|-------|--------|-------|
| POST /auth/login | 10 requests | 15 minutes | Rolling |
| All other auth endpoints | 30 requests | 1 minute | Rolling |
| GET endpoints | 120 requests | 1 minute | Rolling |
| POST/PUT endpoints | 60 requests | 1 minute | Rolling |
| POST /backtest/run | 5 requests | 10 minutes | Rolling |
| WebSocket connections | 5 concurrent | per user | Until disconnect |

Rate limit headers returned on every response:
```text
X-RateLimit-Limit:     60
X-RateLimit-Remaining: 45
X-RateLimit-Reset:     1740696460
```

On limit exceeded: HTTP 429 with Retry-After header.

---

## 16. Example curl Commands

### Login
```text
curl -X POST http://localhost:8000/api/v1/auth/login 
  -H Content-Type: application/json 
  -d {username: trader1, password: mypassword123}
```

### Start Trading
```text
curl -X POST http://localhost:8000/api/v1/trading/start 
  -H Authorization: Bearer YOUR_JWT_TOKEN
```

### List Trades (Live, Today)
```text
curl http://localhost:8000/api/v1/trades?mode=live&date_from=2026-02-24 
  -H Authorization: Bearer YOUR_JWT_TOKEN
```

### Enable ORB Strategy
```text
curl -X PUT http://localhost:8000/api/v1/strategies/STRATEGY_UUID/enable 
  -H Authorization: Bearer YOUR_JWT_TOKEN
```

### Update Strategy Config
```text
curl -X PUT http://localhost:8000/api/v1/strategies/STRATEGY_UUID/config 
  -H Authorization: Bearer YOUR_JWT_TOKEN 
  -H Content-Type: application/json 
  -d {orb_period_minutes: 30, stop_loss_pct: 0.5, target_pct: 1.0}
```

### Switch Active Broker
```text
curl -X PUT http://localhost:8000/api/v1/settings/active_broker 
  -H Authorization: Bearer YOUR_JWT_TOKEN 
  -H Content-Type: application/json 
  -d {value: zerodha}
```

### Run Backtest
```text
curl -X POST http://localhost:8000/api/v1/backtest/run 
  -H Authorization: Bearer YOUR_JWT_TOKEN 
  -H Content-Type: application/json 
  -d {strategy_id: UUID, start_date: 2026-01-01, end_date: 2026-02-24, initial_capital: 100000}
```

### Create Daily PnL Goal
```text
curl -X POST http://localhost:8000/api/v1/goals 
  -H Authorization: Bearer YOUR_JWT_TOKEN 
  -H Content-Type: application/json 
  -d {name: Daily Target, goal_type: DAILY_PNL, target_value: 2000.0, period_start: 2026-02-24, period_end: 2026-02-24}
```

### Connect WebSocket (using wscat)
```text
wscat -c ws://localhost:8000/ws?token=YOUR_JWT_TOKEN

# After connection, server sends SYSTEM_STATUS
# Send heartbeat:
> {type: PING}

# Subscribe to symbols:
> {type: SUBSCRIBE, payload: {symbols: [NIFTY50, BANKNIFTY]}}
```

---

*End of API Documentation*