# Mid-Level Design (MLD)

> **Project:** Paper Trading Platform
> **Version:** 1.0
> **Date:** 2026-02-24
> **Status:** Active

---

## Table of Contents

1. [Overview](#1-overview)
2. [Service-to-Service Communication Flows](#2-communication-flows)
3. [Module Interaction Diagrams](#3-module-interaction-diagrams)
4. [Data Flows](#4-data-flows)
5. [API Contract Overview](#5-api-contract-overview)
6. [WebSocket Message Formats](#6-websocket-message-formats)
7. [Redis Key Patterns](#7-redis-key-patterns)
8. [Paper vs Live Parallel Execution](#8-paper-vs-live)
9. [Broker Switch Flow](#9-broker-switch-flow)
10. [LLM Provider Switch Flow](#10-llm-provider-switch-flow)
11. [Strategy Enable/Disable Flow](#11-strategy-flow)

---

## 1. Overview

The Paper Trading Platform is a FastAPI-based backend that orchestrates:
- Real-time market data ingestion from brokers (Dhan, Shoonya, Zerodha, Paper)
- Strategy execution engine (ORB, VWAP, Momentum)
- LLM-assisted trade analysis via LiteLLM
- WebSocket push to React frontend
- Persistent state in PostgreSQL and ephemeral state in Redis
- Goal tracking, risk management, and backtesting

All components communicate through well-defined async boundaries.
APScheduler drives the trading cycle; Redis pub/sub coordinates
cross-process events; WebSockets deliver real-time updates to the UI.

---
## 2. Service-to-Service Communication Flows

### 2.1 High-Level Service Map

```text
+----------------------------------------------+
+              React Frontend                  +
+  Vite + React-Query + Zustand + WebSocket    +
+--------+---------------------+---------------+
         + REST/JSON            + WebSocket
         v                      v
+----------------------------------------------+
+         FastAPI Application Server           +
+  Auth    Trading   Settings   WS-Manager     +
+  ==========================================  +
+  Scheduler  StrategyEngine  LLMService       +
+  BrokerFactory  RiskManager  GoalTracker     +
+--------+-----------+-----------+------------+
         +           +           +
         v           v           v
    PostgreSQL      Redis    External APIs
    SQLAlchemy   State+PS  Dhan/Shoonya/Zerodha
```

### 2.2 Internal Service Communication Matrix

| Caller | Callee | Protocol | Purpose |
|--------|--------|----------|---------|
| Scheduler | StrategyEngine | In-process | Trigger evaluation each tick |
| StrategyEngine | BrokerFactory | In-process | Place/cancel orders |
| StrategyEngine | LLMService | In-process async | Request trade rationale |
| StrategyEngine | RiskManager | In-process | Pre-trade risk check |
| StrategyEngine | WebSocketManager | In-process | Push events to UI |
| RiskManager | Redis | TCP | Read/write daily PnL counters |
| GoalTracker | PostgreSQL | TCP | Persist goal progress records |
| BrokerFactory | External Broker | HTTPS | Submit orders, fetch quotes |
| LLMService | LiteLLM Proxy | HTTPS | Generate AI analysis text |
| Any Router | Redis | TCP | Cache frequently-read settings |

---
## 3. Module Interaction Diagrams

### 3.1 Scheduler -> Strategy -> Broker

```text
APScheduler fires (every N seconds)
        +
        v
  StrategyEngine.run_cycle()
        +
        +---> BrokerFactory.get_quote(symbol)
        +         PaperBroker (sim) or LiveBroker (real)
        +
        +---> strategy.should_enter(market_data)
        +         [True] -> RiskManager.pre_trade_check()
        +                   [pass] -> LLMService.analyze() [async]
        +---> BrokerFactory.place_order(signal)
        +---> WebSocketManager.broadcast(trade_event)
```

### 3.2 Settings Change Propagation

```text
Frontend PUT /api/v1/settings/{key}
        +
        v
  SettingsRouter.update()
        +---> Pydantic validation
        +---> PostgreSQL UPDATE settings SET value=? WHERE key=?
        +---> Redis DEL settings:{key}
        +---> If broker:   BrokerFactory.reload()
        +---> If LLM:      LLMService.reload()
        +---> If strategy: StrategyEngine.reload_config()
        +---> WebSocket broadcast: SETTINGS_UPDATED
```

---
## 4. Data Flows

### 4.1 Trading Cycle Data Flow

```text
MARKET OPEN 09:15 IST
[1] APScheduler fires: trading_cycle
[2] Fetch enabled strategies from Redis: strategies:enabled
[3] For each strategy:
    - Broker.get_quote(symbol) -> {ltp, open, high, low, volume}
    - Cache: market_data:{symbol} TTL=60s
[4] strategy.evaluate(data) -> BUY or SELL or HOLD
    HOLD -> wait for next tick
    BUY/SELL ->
[5] RiskManager.check(signal)
    - daily_pnl vs max_daily_loss
    - open_positions_count vs max_positions
    FAIL -> log + WebSocket RISK_ALERT
    PASS ->
[6] LLMService.analyze() -> rationale string [async]
[7] Broker.place_order() -> order_id
[8] INSERT trades; UPDATE positions in PostgreSQL
[9] Redis INCRBYFLOAT daily_pnl; INCR open_positions_count
[10] WebSocket TRADE_EXECUTED event broadcasted
```

### 4.2 Settings Change Data Flow

```text
PUT /api/v1/settings
-> Pydantic validate
-> PostgreSQL UPDATE
-> Redis DEL cache key
-> [requires_restart=False] in-process service reload
-> [requires_restart=True]  WebSocket RESTART_REQUIRED
```

### 4.3 LLM Call Data Flow

```text
StrategyEngine -> LLMService.analyze(context)
[1] Build prompt: {symbol, signal, price, indicators}
[2] Redis GET llm_cache:{hash(prompt)}
    HIT  -> return cached (zero API cost)
    MISS -> POST litellm-proxy/v1/chat/completions
[3] Timeout/Error -> return static fallback text
[4] Parse response choices[0].message.content
[5] Redis SET llm_cache:{hash} EX 300
[6] INSERT INTO llm_logs (prompt_hash, response, model, latency_ms)
[7] Return content string to StrategyEngine
```

### 4.4 Goal Update Data Flow

```text
Trade Executed Event -> GoalTracker.on_trade(trade)
[1] SELECT goals WHERE status=active
[2] Compute progress per goal_type:
    DAILY_PNL:   SUM(pnl) today
    WEEKLY_PNL:  SUM(pnl) this week
    TRADE_COUNT: COUNT(trades) today
    WIN_RATE:    wins / total * 100
[3] UPDATE goals SET current_value=progress
[4] If achieved: status=COMPLETED; WebSocket GOAL_COMPLETED
    Else: WebSocket GOAL_PROGRESS with pct_complete
[5] Redis HSET goals:progress:{user_id} EX 3600
```

---
## 5. API Contract Overview

### 5.1 Design Principles

- Base path: /api/v1
- Auth: Authorization: Bearer JWT on all protected routes
- Content-Type: application/json
- Pagination: ?page=1&page_size=20
- Timestamps: ISO-8601 UTC
- Sorting: ?sort_by=created_at&order=desc
- Filtering: ?status=open&mode=live

### 5.2 Standard Error Envelope

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "qty must be positive",
    "details": {"field": "qty"},
    "request_id": "uuid-string",
    "timestamp": "2026-02-24T09:30:00Z"
  }
}
```

### 5.3 Module to Endpoint Mapping

| Module | Prefix | Key Operations |
|--------|--------|----------------|
| Auth | /api/v1/auth | login, refresh, logout |
| Trading | /api/v1/trading | start, stop, status, cycle-info |
| Trades | /api/v1/trades | list, get, cancel |
| Positions | /api/v1/positions | list, get, close |
| Strategies | /api/v1/strategies | list, get, enable, disable, config |
| Brokers | /api/v1/brokers | list, select, test-connection |
| LLM | /api/v1/llm | list-providers, select, test |
| Settings | /api/v1/settings | get-all, get, update, reset |
| Goals | /api/v1/goals | list, create, get, update, delete |
| Backtest | /api/v1/backtest | run, status, results, list, delete |
| Dashboard | /api/v1/dashboard | summary, pnl-chart, metrics |

---
## 6. WebSocket Message Formats

### 6.1 Connection Details

```text
URL:      ws://host/ws?token=JWT
Protocol: JSON text frames only
Heartbeat: Client PING every 30s -> Server PONG reply
On-open:  Server sends SYSTEM_STATUS immediately
Reconnect: Exponential backoff 1s, 2s, 4s, 8s, max 30s
```

### 6.2 Event Type Reference

| Event | Direction | Trigger |
|-------|-----------|---------|
| TRADE_EXECUTED | Srv->Client | Trade placed successfully |
| POSITION_UPDATE | Srv->Client | LTP changes unrealized PnL |
| POSITION_CLOSED | Srv->Client | Position fully closed |
| RISK_ALERT | Srv->Client | Risk threshold approached or breached |
| GOAL_PROGRESS | Srv->Client | Goal progress changed after trade |
| GOAL_COMPLETED | Srv->Client | Goal target reached |
| CYCLE_TICK | Srv->Client | Each scheduler tick completes |
| SYSTEM_STATUS | Srv->Client | Connection open or status changed |
| SETTINGS_UPDATED | Srv->Client | Settings key updated via API |
| STRATEGY_ENABLED | Srv->Client | Strategy enabled via API |
| STRATEGY_DISABLED | Srv->Client | Strategy disabled via API |
| ERROR | Srv->Client | Non-fatal error notification |
| SUBSCRIBE | Client->Srv | Subscribe to symbol feed |
| UNSUBSCRIBE | Client->Srv | Unsubscribe from symbol feed |
| PING/PONG | Both | Heartbeat keep-alive |

### 6.3 Sample Event Payloads

#### TRADE_EXECUTED
```json
{
  type: TRADE_EXECUTED,
  payload: {
    trade_id: 550e8400-e29b-41d4-a716-446655440000,
    symbol: NIFTY50,
    side: BUY,
    qty: 50,
    price: 22450.50,
    strategy: ORB,
    broker: dhan,
    mode: live,
    order_id: dhan_ord_123456,
    llm_rationale: Strong breakout above opening range high,
    timestamp: 2026-02-24T09:30:05Z
  }
}
```

#### POSITION_UPDATE
```json
{
  type: POSITION_UPDATE,
  payload: {
    position_id: uuid,
    symbol: BANKNIFTY,
    qty: 25,
    avg_price: 48200.00,
    ltp: 48350.00,
    unrealized_pnl: 3750.00,
    pnl_pct: 0.31,
    mode: live
  }
}
```

#### RISK_ALERT
```json
{
  type: RISK_ALERT,
  payload: {
    alert_type: DAILY_LOSS_LIMIT,
    current_loss: 4800.00,
    limit: 5000.00,
    pct_used: 96.0,
    action: TRADING_HALTED,
    mode: live
  }
}
```

#### SYSTEM_STATUS
```json
{
  type: SYSTEM_STATUS,
  payload: {
    trading_active: true,
    broker: dhan,
    llm_provider: openai,
    paper_active: false,
    live_active: true,
    market_open: true,
    circuit_breaker_live: false,
    enabled_strategies: [ORB, VWAP]
  }
}
```

---
## 7. Redis Key Patterns

### 7.1 Naming Convention

```text
{namespace}:{entity}:{identifier}

Examples:
  market_data:NIFTY50
  daily_pnl:live:2026-02-24
  strategy:config:orb-uuid-1234
  circuit_breaker:live
  llm_cache:sha256hash
```

### 7.2 Complete Key Catalogue

| Key Pattern | Type | TTL | Description |
|-------------|------|-----|-------------|
| settings:{key} | String | 300s | Cached value; invalidated on write |
| settings:all | Hash | 300s | Full settings map for bulk reads |
| market_data:{symbol} | Hash | 60s | Latest OHLCV quote |
| daily_pnl:paper:{YYYY-MM-DD} | String | 86400s | Paper daily PnL atomic float |
| daily_pnl:live:{YYYY-MM-DD} | String | 86400s | Live daily PnL atomic float |
| daily_trade_count:{YYYY-MM-DD} | String | 86400s | Trades executed today |
| open_positions_count:paper | String | None | Paper positions atomic counter |
| open_positions_count:live | String | None | Live positions atomic counter |
| strategies:enabled | Set | None | Set of enabled strategy IDs |
| strategy:config:{id} | Hash | None | Strategy config key-value pairs |
| broker:active | String | None | Active broker name |
| llm:provider | String | None | Active LLM provider name |
| llm_cache:{hash} | String | 300s | Cached LLM response |
| goals:progress:{user_id} | Hash | 3600s | Goal ID to pct_complete mapping |
| circuit_breaker:live | String | None | 1 when live loss limit breached |
| circuit_breaker:paper | String | None | 1 when paper loss limit breached |
| ws:connections | Set | None | Active WebSocket connection IDs |
| session:{token_hash} | Hash | 3600s | JWT session data |
| backtest:status:{job_id} | Hash | 7200s | Backtest job status and progress |
| rate_limit:{ip} | String | 60s | Request count; TTL resets per minute |

### 7.3 Rationale: Redis vs PostgreSQL

| Key | Why Redis |
|-----|-----------|
| market_data | Sub-second refresh; TTL auto-purges stale ticks |
| daily_pnl | INCRBYFLOAT atomic; no race on concurrent trades |
| circuit_breaker | Read every trade; O(1) microsecond access |
| llm_cache | Avoids duplicate API cost for identical prompts |
| strategies:enabled | SISMEMBER O(1); read every scheduler tick |
| rate_limit | TTL auto-resets; no cron cleanup needed |
| session | JWT expiry matches Redis TTL exactly |

---
## 8. Paper vs Live Parallel Execution

### 8.1 Execution Architecture

```text
              StrategyEngine.run_cycle(mode=both)
                        +
          +-------------+-------------+
          +                           +
    PAPER Execution             LIVE Execution
    Broker: PaperBroker         Broker: DhanBroker
    DB mode: paper              DB mode: live
    Slippage: 2bps sim          Slippage: real
    Fill: immediate             Fill: async confirm
    Risk: paper limits          Risk: live limits
          +                           +
          +-------------+-------------+
                        +
              WebSocket broadcast
              {mode: paper} or {mode: live}
```

### 8.2 Parallel Execution Rules

1. Market data fetched once per tick, shared between both modes
2. Signal evaluation runs once; dispatched to both execution contexts
3. Paper broker NEVER calls any external broker HTTP API
4. Paper fills are immediate with configurable slippage (default 2 bps)
5. Live fills are async; position opens after broker confirmation
6. Risk checks use completely separate Redis counters per mode
7. Circuit breaker is independent: live CB does not affect paper mode
8. PnL isolated in Redis (separate keys) and PostgreSQL (mode column)
9. UI shows Paper / Live as separate tabs with independent figures
10. Backtesting reuses PaperBroker logic on historical OHLCV data

### 8.3 Data Isolation in PostgreSQL

```sql
SELECT * FROM trades WHERE mode = chr(39)+chr(112)+chr(97)+chr(112)+chr(101)+chr(114)+chr(39);
SELECT * FROM positions WHERE mode = chr(39)+chr(108)+chr(105)+chr(118)+chr(101)+chr(39);
SELECT SUM(pnl) FROM trades WHERE mode = chr(39)+chr(112)+chr(97)+chr(112)+chr(101)+chr(114)+chr(39);
```

---
## 9. Broker Switch Flow

### 9.1 Sequence

```text
PUT /api/v1/settings/active_broker  body: value=zerodha
[1] Validate broker in [paper, dhan, shoonya, zerodha]
[2] Load encrypted broker credentials from DB
[3] Decrypt with AES-256 ENCRYPTION_KEY
[4] BrokerFactory.validate_credentials(broker, creds)
    FAIL -> 400: Invalid credentials for zerodha
    PASS -> continue
[5] If trading_active:
    - Pause new order submissions
    - Cancel pending orders on OLD broker
    - Wait for confirmations (timeout=10s)
[6] UPDATE settings SET value=zerodha WHERE key=active_broker
[7] Redis SET broker:active zerodha
[8] BrokerFactory.reload() -> ZerodhaBroker instance
[9] Redis DEL market_data:* (stale quotes from old broker)
[10] WebSocket SETTINGS_UPDATED event
```

### 9.2 Error Handling During Broker Switch

| Scenario | Behaviour |
|----------|-----------|
| Invalid credentials | 400 error; old broker stays active |
| Broker API unreachable | 503 error; old broker stays; WebSocket ERROR |
| Pending orders not cancellable | Warning; switch proceeds after 10s timeout |
| First quote from new broker fails | Retry 3x; if all fail, WebSocket ERROR |
| Concurrent switch in progress | 409 Conflict; one switch at a time |

---
## 10. LLM Provider Switch Flow

### 10.1 Sequence

```text
PUT /api/v1/settings/llm_provider  body: value=anthropic
[1] Validate: provider in [openai, anthropic, google, local]
[2] Load encrypted API key from DB for this provider
[3] Decrypt with ENCRYPTION_KEY
[4] LLMService.test_connection(provider, api_key)
    FAIL -> 400: Cannot connect to anthropic
    PASS -> continue
[5] UPDATE settings SET value=anthropic WHERE key=llm_provider
[6] Redis SET llm:provider anthropic
[7] Redis DEL llm_cache:* (all cached responses now invalid)
[8] LLMService.reload(provider, api_key)
[9] WebSocket SETTINGS_UPDATED event
```

### 10.2 Provider Mapping

| UI Name | LiteLLM Model String | Notes |
|---------|----------------------|-------|
| openai | gpt-4o | Default; best overall |
| anthropic | claude-opus-4-6 | Best reasoning quality |
| google | gemini/gemini-2.0-flash | Fastest response |
| local | ollama/llama3.2 | No API key required |

### 10.3 Fallback Chain on Provider Failure

```text
Primary fails (3 retries, exponential backoff 1s/2s/4s)
-> openai/gpt-4o-mini (cheaper, more available)
-> Static: LLM unavailable. Trade on technical signal only.
```

---
## 11. Strategy Enable/Disable Flow

### 11.1 Enable Flow

```text
PUT /api/v1/strategies/{id}/enable
[1] Fetch from DB; validate config fields complete
[2] UPDATE strategies SET enabled=true
[3] Redis SADD strategies:enabled {id}
[4] Redis HSET strategy:config:{id} {all config fields}
[5] StrategyEngine.register(strategy_instance)
[6] WebSocket STRATEGY_ENABLED event
```

### 11.2 Disable Flow

```text
PUT /api/v1/strategies/{id}/disable
[1] COUNT open positions for this strategy
    EXISTS -> 409: Close positions before disabling
    NONE   -> continue
[2] UPDATE strategies SET enabled=false
[3] Redis SREM strategies:enabled {id}
[4] Redis DEL strategy:config:{id}
[5] StrategyEngine.deregister(id)
[6] WebSocket STRATEGY_DISABLED event
```

### 11.3 Configuration Update

```text
PUT /api/v1/strategies/{id}/config
[1] Validate with strategy-specific Pydantic schema
[2] UPDATE strategy_configs SET config=? WHERE strategy_id=?
[3] Redis HSET strategy:config:{id} {updated fields}
[4] StrategyEngine.reload_strategy_config(id) if enabled
[5] WebSocket STRATEGY_CONFIG_UPDATED event
```

### 11.4 Strategy State Machine

```text
CREATED -> configure() -> DISABLED -> enable() -> ENABLED
ENABLED  -> disable()  -> DISABLED  [no open positions required]
ENABLED  -> error      -> ERROR     [repeated order failures]
ERROR    -> ack()      -> DISABLED
```

---

*End of Mid-Level Design Document*