# HIGH LEVEL DESIGN (HLD)
## Algo Trading Platform

**Version**: 1.0
**Status**: Draft
**Owner**: Agent 5 (Docs) + Architecture Review

---

## 1. System Overview

The platform is a multi-component, event-driven algorithmic trading system. It connects real-time market data, pluggable trading strategies, AI-powered analysis, and multiple broker APIs through a unified backend. A React-based dashboard provides full operational control.

```
┌─────────────────────────────────────────────────────────────────────┐
│                     ALGO TRADING PLATFORM                           │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                    REACT FRONTEND (Vite + TS)                 │  │
│  │  Dashboard | Charts | GoalTracker | Strategies | Settings     │  │
│  └──────────────────────┬──────────────────────────────────────┘  │
│                          │ REST API + WebSocket                    │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                   FASTAPI BACKEND                            │  │
│  │                                                              │  │
│  │  ┌────────────┐  ┌─────────────┐  ┌────────────────────┐ │  │
│  │  │  Strategy  │  │    Risk     │  │    Order Manager     │ │  │
│  │  │  Engine    │  │   Manager   │  │                      │ │  │
│  │  │ ORB|VWAP|Mo │  │ Limits|Size │  │ Entry|Exit|Cancel    │ │  │
│  │  └─────┬──────┘  └──────┬──────┘  └──────┬─────────────┘ │  │
│  │        │                 │                     │             │  │
│  │  ┌─────▼───────────────▼───────────────────▼─────┐   │  │
│  │  │              BROKER ADAPTER LAYER                    │   │  │
│  │  │  [Paper] [Dhan] [Shoonya] [Zerodha]                 │   │  │
│  │  └────────────────────────────────────────────────────┘   │  │
│  │                                                              │  │
│  │  ┌────────────┐  ┌─────────────┐  ┌────────────────────┐ │  │
│  │  │  LLM Layer │  │  Data Layer │  │   Goal Tracker       │ │  │
│  │  │  LiteLLM   │  │  Market Feed│  │   10 Cr Engine       │ │  │
│  │  │  Gateway   │  │  WebSocket  │  │                      │ │  │
│  │  └────────────┘  └─────────────┘  └────────────────────┘ │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                          │                                          │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                  DATA STORES                                  │  │
│  │  PostgreSQL (primary) │ Redis (cache + queue) │ [Pluggable]  │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                          │                                          │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │                EXTERNAL SERVICES                              │  │
│  │  Dhan API | Shoonya API | Zerodha Kite | NSE/BSE Feeds       │  │
│  │  Anthropic | OpenAI | DeepSeek | Gemini | Mistral (via LiteLLM)│ │
│  └──────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. Core Components

### 2.1 Frontend Layer
- **Technology**: React 18, TypeScript, Vite 5, Shadcn/UI, Tailwind v4
- **Responsibility**: User interface, real-time data display, settings management
- **Communication**: REST (TanStack Query) + WebSocket (Zustand store updates)
- **Key Pages**: Dashboard, Goal Tracker, Strategies, Trades, Settings, LLM Console

### 2.2 Backend API Layer
- **Technology**: FastAPI, Python 3.12, Uvicorn, Pydantic v2
- **Responsibility**: Business logic orchestration, API serving, WebSocket hub
- **Pattern**: Repository pattern for DB, Factory pattern for plugins, Event-driven for trading

### 2.3 Strategy Engine
- **Pattern**: Plugin architecture — each strategy implements BaseStrategy
- **Strategies**: ORB (Opening Range Breakout), VWAP Mean Reversion, Momentum/Gap-Go
- **Lifecycle**: Scanner → Signal → Risk Check → Order → Monitor → Exit

### 2.4 Risk Manager
- **Daily loss circuit breaker**: Stop all trading if daily loss > threshold
- **Position sizing**: Kelly criterion / fixed fraction
- **Max concurrent positions**: Configurable
- **Per-trade stop loss**: Mandatory, set at entry

### 2.5 Broker Adapter Layer
- **Pattern**: Abstract base class, factory returns configured instance
- **Interface**: Same methods (place_order, cancel_order, get_positions, get_pnl)
- **Modes**: paper (simulation) → dhan → shoonya → zerodha
- **Switch**: Single config change in Settings UI → restarts adapter

### 2.6 LLM Layer (LiteLLM Gateway)
- **Gateway**: LiteLLM routes to any provider with one interface
- **Providers**: Anthropic (Claude), OpenAI (GPT-5+), DeepSeek, Google (Gemini), Mistral
- **Config**: Provider + model + API key stored in DB (encrypted), editable from UI
- **Use Cases**: Sentiment analysis, strategy insights, trade review, market summary
- **Fallback**: If primary provider fails → auto-switch to secondary

### 2.7 Data Layer
- **Historical**: yfinance + broker historical APIs for backtesting
- **Real-time**: WebSocket ticker from active broker
- **Stock Scanner**: Runs pre-market, ranks stocks by momentum/volume/gap

### 2.8 Goal Tracker
- **Target**: ₹10,00,00,000 (10 Crore)
- **Milestones**: ₹50K → ₹1L → ₹5L → ₹10L → ₹25L → ₹50L → ₹1Cr → ₹5Cr → ₹10Cr
- **Tracking**: Daily capital snapshots, growth rate, projection to goal date
- **Visual**: Progress meter, projection chart, milestone badges

### 2.9 Database Layer
- **Primary**: PostgreSQL 16
- **ORM**: SQLAlchemy 2.0 async
- **Migration**: Alembic
- **Pluggable**: Factory supports PostgreSQL | SQLite | MySQL via connection string in settings
- **Cache**: Redis for real-time data, session state, Celery queue

---

## 3. Data Flow

### Trading Cycle (Intraday)
```
09:00 Pre-market:
  Stock Scanner runs → ranks top 20 stocks by criteria
  LLM generates market sentiment brief
  Risk Manager loads daily limits

09:15 Market Open:
  Strategies activate → monitor scanner results
  ORB: waits for first 15-min candle to form

09:30 Signal Generation:
  Strategy detects breakout → generates Signal
  Risk Manager validates (within limits?) → APPROVED/REJECTED
  Order Manager places order via active Broker Adapter

During Trade:
  Real-time price via WebSocket → updates position
  Trailing stop / target monitoring
  P&L updates pushed to UI via WebSocket

Exit:
  Target hit / Stop hit / End of day (3:15 PM)
  Order Manager sends exit order
  P&L recorded in DB
  LLM reviews trade (post analysis)

15:30 EOD:
  Daily P&L summary calculated
  Goal tracker updated
  Capital balance updated
  LLM generates daily report
```

---

## 4. Pluggability Matrix

| Component | Options | Switch Mechanism |
|---|---|---|
| Broker | paper, dhan, shoonya, zerodha | Settings UI → DB → factory |
| LLM Provider | claude, gpt, deepseek, gemini, mistral | Settings UI → DB → factory |
| LLM Model | any model from provider | Settings UI → DB |
| Database | postgresql, sqlite, mysql | Settings UI → env → factory |
| Strategy | orb, vwap, momentum, custom | Strategies UI toggle |
| Risk Params | all params | Settings UI → DB |

---

## 5. Security Design
- All API keys encrypted at rest using Fernet symmetric encryption
- Master encryption key stored in environment variable (never in DB)
- JWT authentication for API access
- Broker credentials per-broker, isolated
- No plaintext secrets in logs

---

## 6. Technology Decisions

| Decision | Choice | Reason |
|---|---|---|
| Backend framework | FastAPI | Async, fast, auto OpenAPI docs, Pydantic |
| Frontend | React + TS | Type safety, ecosystem, component reuse |
| UI components | Shadcn/UI | Unstyled base, full control, beautiful defaults |
| Charts | TradingView Lightweight Charts | Professional trading charts, free, performant |
| LLM gateway | LiteLLM | One interface for all LLM providers |
| DB ORM | SQLAlchemy 2.0 | Async support, pluggable dialects |
| State management | Zustand | Lightweight, no boilerplate |
| Data fetching | TanStack Query | Caching, real-time sync, devtools |