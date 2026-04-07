# ALGO TRADING PLATFORM - MASTER PLAN

## Vision
Build a production-grade, fully pluggable algorithmic trading platform targeting 0.1–0.2% daily returns, compounding to 10 Crore capital goal. Everything configurable from UI. Zero vendor lock-in.

## Financial Goals
| Metric | Value |
|---|---|
| Daily Target | 0.1% – 0.2% average |
| Monthly Return | ~2.2% – 4.4% |
| Annual Return | ~26% – 53% |
| Starting Capital | ₹10,000 |
| Monthly Top-up | 10% of principal |
| Ultimate Goal | ₹10,00,00,000 (10 Crore) |

## Tech Stack (Best in Class)

### Backend
- **Runtime**: Python 3.12
- **Framework**: FastAPI (async)
- **Server**: Uvicorn + Gunicorn
- **ORM**: SQLAlchemy 2.0 (async)
- **Migrations**: Alembic
- **Task Queue**: APScheduler (replaces Celery — zero infra)
- **Scheduler**: APScheduler
- **WebSocket**: FastAPI native
- **Validation**: Pydantic v2
- **Security**: Cryptography (Fernet) for key encryption

### Frontend
- **Framework**: React 18 + TypeScript
- **Build**: Vite 5
- **UI Library**: Shadcn/UI
- **Styling**: Tailwind CSS v4
- **Charts**: TradingView Lightweight Charts v4
- **State**: Zustand
- **Server State**: TanStack Query v5
- **HTTP**: Axios
- **Real-time**: WebSocket native client
- **Icons**: Lucide React
- **Tables**: TanStack Table v8
- **Forms**: React Hook Form + Zod

### Database
- **Primary**: PostgreSQL 16
- **Cache L1**: cachetools TTLCache (memory, default, zero infra)
- **Cache L2**: DiskCache (file-based, persistent, zero infra)
- **Cache L3**: Redis 7 (optional, disabled by default, enable when scaling)
- **ORM**: SQLAlchemy 2.0 async
- **GUI**: DBeaver

### LLM Layer
- **Gateway**: LiteLLM (unified interface for all providers)
- **Providers**: Claude (Anthropic) | GPT-5+ (OpenAI) | DeepSeek | Gemini | Mistral
- **Config**: DB-stored, UI-changeable, encrypted keys

### Brokers (Pluggable)
| Mode | Provider | Cost |
|---|---|---|
| paper | Internal Simulation | Free |
| dhan | DhanHQ API | Free |
| shoonya | Finvasia Shoonya API | Free |
| zerodha | Kite Connect | ₹2,000/month |

### Infrastructure
- **Container**: Docker + Docker Compose
- **Reverse Proxy**: Nginx (production)
- **Monitoring**: Prometheus + Grafana (optional phase 2)

## The 5 Agents

### Agent 1 — LLM & AI Specialist
**File**: docs/agents/AGENT_1_LLM_SPECIALIST.md
**Responsibility**:
- LiteLLM gateway implementation
- All LLM provider integrations (Claude, GPT-5, DeepSeek, Gemini, Mistral)
- Prompt engineering for trading context
- Sentiment analysis engine
- Strategy insight generation
- Market analysis AI layer
- Fallback chain when provider fails
- LLM response parsing and structuring
- Token optimization

**Owns**:
- backend/llm/
- backend/prompts/
- backend/analysis/ai_insights.py

### Agent 2 — Backend & Strategy Engineer
**File**: docs/agents/AGENT_2_BACKEND_ENGINEER.md
**Responsibility**:
- FastAPI project architecture
- All broker adapters (Paper, Dhan, Shoonya, Zerodha)
- Strategy engine (ORB, VWAP, Momentum, extensible)
- Risk manager (daily loss limits, position sizing)
- Order lifecycle manager
- Position & P&L tracker
- Stock auto-discovery scanner
- WebSocket server for real-time push to UI
- Background market scheduler (open/close events)
- REST API endpoints

**Owns**:
- backend/brokers/
- backend/strategies/
- backend/core/
- backend/api/
- backend/data/

### Agent 3 — Frontend & UI Engineer
**File**: docs/agents/AGENT_3_FRONTEND_ENGINEER.md
**Responsibility**:
- React + TypeScript + Vite project setup
- Shadcn/UI + Tailwind component system
- TradingView Lightweight Charts integration
- Dashboard (P&L cards, daily summary, trade feed)
- Goal Tracker page (10 Cr target, milestone progress)
- Strategies Manager (toggle algos on/off, configure)
- Trade Log (filterable, sortable table)
- Settings Panel (broker, LLM, DB, risk all from UI)
- Real-time WebSocket data binding
- Responsive + dark mode

**Owns**:
- frontend/

### Agent 4 — Architect & DevOps
**File**: docs/agents/AGENT_4_ARCHITECT_DEVOPS.md
**Responsibility**:
- PostgreSQL schema design (all tables, indexes)
- SQLAlchemy model definitions
- Alembic migration scripts
- Redis configuration
- Docker + Docker Compose setup
- API key encryption/decryption (Fernet)
- Environment & secrets management
- DB pluggability layer (swap PostgreSQL → SQLite → MySQL from config)
- Performance optimization (query tuning, indexes)
- Backup and recovery strategy

**Owns**:
- backend/db/
- backend/security/
- docker/
- docker-compose.yml
- alembic/

### Agent 5 — Documentation Generator
**File**: docs/agents/AGENT_5_DOCS_GENERATOR.md
**Responsibility**:
- HLD, MLD, LLD for every module
- Functional specification documents
- OpenAPI/Swagger spec generation
- API documentation
- README per module
- Architecture Decision Records (ADRs)
- Data flow diagrams

**Owns**:
- docs/ (everything)

## Project Folder Structure
```
algo-trading/
├── MASTER_PLAN.md
├── README.md
├── docker-compose.yml
├── docker-compose.dev.yml
├── .env.example
│
├── backend/
│   ├── main.py
│   ├── config.py
│   ├── requirements.txt
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── router.py
│   │   ├── dashboard.py
│   │   ├── trades.py
│   │   ├── strategies.py
│   │   ├── settings.py
│   │   ├── goals.py
│   │   ├── llm.py
│   │   └── websocket.py
│   │
│   ├── brokers/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── paper.py
│   │   ├── dhan.py
│   │   ├── shoonya.py
│   │   ├── zerodha.py
│   │   └── factory.py
│   │
│   ├── strategies/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── orb.py
│   │   ├── vwap.py
│   │   ├── momentum.py
│   │   ├── gap_and_go.py
│   │   └── factory.py
│   │
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── litellm_client.py
│   │   ├── providers.py
│   │   └── factory.py
│   │
│   ├── prompts/
│   │   ├── sentiment.py
│   │   ├── strategy_insight.py
│   │   ├── trade_analysis.py
│   │   └── market_summary.py
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── risk_manager.py
│   │   ├── order_manager.py
│   │   ├── portfolio.py
│   │   ├── pnl_tracker.py
│   │   ├── goal_tracker.py
│   │   └── scheduler.py
│   │
│   ├── data/
│   │   ├── __init__.py
│   │   ├── fetcher.py
│   │   ├── realtime.py
│   │   ├── scanner.py
│   │   └── indicators.py
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── models.py
│   │   ├── session.py
│   │   ├── factory.py
│   │   └── crud/
│   │       ├── trades.py
│   │       ├── settings.py
│   │       ├── goals.py
│   │       └── strategies.py
│   │
│   ├── security/
│   │   ├── __init__.py
│   │   ├── encryption.py
│   │   └── auth.py
│   │
│   └── tests/
│       ├── test_brokers.py
│       ├── test_strategies.py
│       ├── test_risk.py
│       └── test_llm.py
│
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── tailwind.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── router.tsx
│       │
│       ├── pages/
│       │   ├── Dashboard.tsx
│       │   ├── GoalTracker.tsx
│       │   ├── Strategies.tsx
│       │   ├── Trades.tsx
│       │   ├── Settings.tsx
│       │   └── LLMConsole.tsx
│       │
│       ├── components/
│       │   ├── layout/
│       │   │   ├── Sidebar.tsx
│       │   │   ├── Header.tsx
│       │   │   └── Layout.tsx
│       │   ├── charts/
│       │   │   ├── CandlestickChart.tsx
│       │   │   ├── PnLChart.tsx
│       │   │   └── CapitalGrowthChart.tsx
│       │   ├── dashboard/
│       │   │   ├── PnLCard.tsx
│       │   │   ├── DailyStats.tsx
│       │   │   ├── LiveTrades.tsx
│       │   │   └── MarketStatus.tsx
│       │   ├── goals/
│       │   │   ├── GoalMeter.tsx
│       │   │   ├── MilestoneCard.tsx
│       │   │   └── ProjectionChart.tsx
│       │   └── settings/
│       │       ├── BrokerConfig.tsx
│       │       ├── LLMConfig.tsx
│       │       ├── RiskConfig.tsx
│       │       └── DBConfig.tsx
│       │
│       ├── store/
│       │   ├── useAppStore.ts
│       │   ├── useTradeStore.ts
│       │   └── useSettingsStore.ts
│       │
│       ├── services/
│       │   ├── api.ts
│       │   ├── websocket.ts
│       │   └── queries/
│       │       ├── trades.ts
│       │       ├── dashboard.ts
│       │       └── settings.ts
│       │
│       └── types/
│           ├── trade.ts
│           ├── strategy.ts
│           ├── settings.ts
│           └── goal.ts
│
├── docs/
│   ├── HLD.md
│   ├── MLD.md
│   ├── LLD.md
│   ├── functional/
│   │   └── FUNCTIONAL_SPEC.md
│   ├── api/
│   │   └── API_DOCS.md
│   └── agents/
│       ├── AGENT_1_LLM_SPECIALIST.md
│       ├── AGENT_2_BACKEND_ENGINEER.md
│       ├── AGENT_3_FRONTEND_ENGINEER.md
│       ├── AGENT_4_ARCHITECT_DEVOPS.md
│       └── AGENT_5_DOCS_GENERATOR.md
│
└── alembic/
    ├── alembic.ini
    ├── env.py
    └── versions/
```

## Development Phases

### Phase 0 — Setup (Agent 4)
- PostgreSQL running locally (DBeaver connected) — Docker DISABLED (Phase 2)
- Redis OPTIONAL — default cache is in-memory (zero infra)
- Database schema created
- Project scaffolding
- Environment configuration

### Phase 1 — Core Backend (Agent 2)
- FastAPI skeleton
- DB models + CRUD
- Paper broker (full simulation)
- ORB strategy (first algo)
- Risk manager
- REST APIs

### Phase 2 — LLM Layer (Agent 1)
- LiteLLM gateway
- All provider configs
- Sentiment analysis
- Market insights API

### Phase 3 — Frontend (Agent 3)
- React app scaffold
- Dashboard + charts
- Settings panel (all pluggable)
- Goal tracker
- Real-time WebSocket binding

### Phase 4 — Integration
- End-to-end paper trading flow
- All agents’ work connected
- Testing suite

### Phase 5 — Live Brokers
- Dhan adapter
- Shoonya adapter
- Zerodha adapter (when capital ready)

### Phase 6 — Polish
- Performance optimization
- Documentation completion
- Deployment setup