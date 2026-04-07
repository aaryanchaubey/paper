# AGENT 4 — ARCHITECT & DEVOPS
## Implementation Guide

**Assigned To**: Claude Instance 4
**Stack**: PostgreSQL 16, Redis 7, SQLAlchemy 2.0, Alembic, Docker, Fernet
**Owns**: backend/db/, backend/security/, docker/, alembic/, docker-compose.yml

---

## Mission
Build the entire infrastructure foundation:
- PostgreSQL schema + SQLAlchemy models
- DB pluggability (PostgreSQL → SQLite → MySQL via config)
- Redis caching layer
- API key encryption (Fernet)
- Docker + Docker Compose
- Alembic migrations
- Environment config management
- Backup strategy

---

## PostgreSQL Schema (Complete)

```sql
-- Run in DBeaver after connecting to algo_trading database

-- Settings (powers ALL pluggability from UI)
CREATE TABLE settings (
    id SERIAL PRIMARY KEY,
    key VARCHAR(100) UNIQUE NOT NULL,
    value TEXT,
    type VARCHAR(20) DEFAULT 'string',
    description TEXT,
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Seed default settings
INSERT INTO settings (key, value, type, description) VALUES
('active_mode',             'paper',       'string',  'Default mode shown in UI'),
('paper_provider',          'internal',    'string',  'Paper broker: internal|dhan_paper|kite_free'),
('live_provider',           'dhan',        'string',  'Live broker: dhan|shoonya|zerodha'),
('active_llm',              'litellm',     'string',  'LLM: claude|gpt|deepseek|gemini|mistral|litellm'),
('llm_model',               'auto',        'string',  'Model name or auto'),
('llm_api_key',             '',            'secret',  'Primary LLM API key (Fernet encrypted)'),
('paper_capital',           '10000',       'number',  'Virtual capital INR'),
('live_capital',            '10000',       'number',  'Real capital INR'),
('initial_capital',         '10000',       'number',  'Starting capital for goal calc'),
('monthly_topup',           '1000',        'number',  '10% of 10000 principal monthly'),
('max_daily_loss_pct',      '0.5',         'number',  'Daily loss circuit breaker %'),
('max_positions',           '3',           'number',  'Max concurrent open positions'),
('max_trade_capital_pct',   '20',          'number',  'Max % capital per single trade'),
('risk_per_trade_pct',      '1.0',         'number',  'Risk % of capital per trade'),
('min_signal_confidence',   '0.60',        'number',  'Minimum strategy confidence 0-1'),
('target_daily_pct',        '0.15',        'number',  'Daily profit target %'),
('db_type',                 'postgresql',  'string',  'DB: postgresql|sqlite|mysql'),
('goal_target',             '10000000',    'number',  '10 Crore target');

-- Broker credentials (encrypted, per broker per mode)
CREATE TABLE broker_credentials (
    id SERIAL PRIMARY KEY,
    broker VARCHAR(50) NOT NULL,
    mode VARCHAR(10) NOT NULL,
    credentials_encrypted TEXT,
    is_active BOOLEAN DEFAULT false,
    last_tested TIMESTAMP,
    test_status VARCHAR(20),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(broker, mode)
);

-- Strategies
CREATE TABLE strategies (
    id SERIAL PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL,
    display_name VARCHAR(100),
    description TEXT,
    paper_enabled BOOLEAN DEFAULT false,
    live_enabled BOOLEAN DEFAULT false,
    params JSONB DEFAULT '{}',
    total_trades_paper INT DEFAULT 0,
    wins_paper INT DEFAULT 0,
    total_trades_live INT DEFAULT 0,
    wins_live INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

INSERT INTO strategies (name, display_name, description, params) VALUES
('orb',      'Opening Range Breakout', 'First 15-min candle breakout strategy',
 '{"timeframe":"15m","target_multiplier":2.0,"min_range_pct":0.3,"max_range_pct":2.0,"volume_multiplier":1.5}'),
('vwap',     'VWAP Mean Reversion',   'Trade price deviations from VWAP',
 '{"deviation_pct":1.5,"timeframe":"5m","entry_window_start":"10:00","entry_window_end":"14:00"}'),
('momentum', 'Gap & Go Momentum',     'Trade stocks gapping up with momentum',
 '{"min_gap_pct":1.5,"volume_ratio":2.0,"timeframe":"5m"}');

-- Trades (paper + live in one table, mode column separates)
CREATE TABLE trades (
    id SERIAL PRIMARY KEY,
    trade_id VARCHAR(50) UNIQUE NOT NULL,
    mode VARCHAR(10) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    strategy VARCHAR(50),
    side VARCHAR(5) NOT NULL,
    quantity INT NOT NULL,
    entry_price FLOAT NOT NULL,
    exit_price FLOAT,
    stop_loss FLOAT,
    target FLOAT,
    entry_time TIMESTAMP NOT NULL,
    exit_time TIMESTAMP,
    status VARCHAR(20) DEFAULT 'OPEN',
    pnl FLOAT DEFAULT 0,
    pnl_pct FLOAT DEFAULT 0,
    brokerage FLOAT DEFAULT 0,
    net_pnl FLOAT DEFAULT 0,
    signal_confidence FLOAT,
    exit_reason VARCHAR(50),
    broker_order_id VARCHAR(100),
    llm_review JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX idx_trades_mode        ON trades(mode);
CREATE INDEX idx_trades_symbol      ON trades(symbol);
CREATE INDEX idx_trades_entry_time  ON trades(entry_time DESC);
CREATE INDEX idx_trades_status      ON trades(status);
CREATE INDEX idx_trades_strategy    ON trades(strategy);

-- Daily P&L (separate paper + live columns)
CREATE TABLE daily_pnl (
    id SERIAL PRIMARY KEY,
    date DATE UNIQUE NOT NULL,
    paper_pnl FLOAT DEFAULT 0,
    paper_pnl_pct FLOAT DEFAULT 0,
    paper_trades INT DEFAULT 0,
    paper_wins INT DEFAULT 0,
    paper_capital_eod FLOAT DEFAULT 0,
    live_pnl FLOAT DEFAULT 0,
    live_pnl_pct FLOAT DEFAULT 0,
    live_trades INT DEFAULT 0,
    live_wins INT DEFAULT 0,
    live_capital_eod FLOAT DEFAULT 0,
    market_mood VARCHAR(20),
    llm_summary TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Capital history (for goal tracking chart)
CREATE TABLE capital_history (
    id SERIAL PRIMARY KEY,
    date DATE NOT NULL,
    mode VARCHAR(10) NOT NULL,
    capital FLOAT NOT NULL,
    daily_pnl FLOAT DEFAULT 0,
    cumulative_pnl FLOAT DEFAULT 0,
    peak_capital FLOAT DEFAULT 0,
    drawdown_pct FLOAT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(date, mode)
);

-- Goal
CREATE TABLE goals (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) DEFAULT '10 Crore Goal',
    target_amount FLOAT DEFAULT 10000000,
    initial_capital FLOAT NOT NULL,
    start_date DATE NOT NULL,
    estimated_completion DATE,
    current_live_capital FLOAT DEFAULT 0,
    current_paper_capital FLOAT DEFAULT 0,
    progress_pct FLOAT DEFAULT 0,
    daily_growth_rate FLOAT DEFAULT 0,
    monthly_topup FLOAT DEFAULT 1000,
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Milestones
CREATE TABLE goal_milestones (
    id SERIAL PRIMARY KEY,
    label VARCHAR(50) NOT NULL,
    target_amount FLOAT NOT NULL,
    achieved BOOLEAN DEFAULT false,
    achieved_date DATE,
    achieved_capital FLOAT,
    mode VARCHAR(10) DEFAULT 'live',
    created_at TIMESTAMP DEFAULT NOW()
);

INSERT INTO goal_milestones (label, target_amount) VALUES
('₹50K',  50000),
('₹1L',   100000),
('₹5L',   500000),
('₹10L',  1000000),
('₹25L',  2500000),
('₹50L',  5000000),
('₹1Cr',  10000000),
('₹5Cr',  50000000),
('₹10Cr', 100000000);

-- LLM Providers
CREATE TABLE llm_providers (
    id SERIAL PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL,
    display_name VARCHAR(100),
    default_model VARCHAR(100),
    api_key_encrypted TEXT,
    base_url TEXT,
    is_active BOOLEAN DEFAULT false,
    fallback_order INT DEFAULT 99,
    total_calls BIGINT DEFAULT 0,
    total_tokens BIGINT DEFAULT 0,
    total_cost_usd FLOAT DEFAULT 0,
    last_used TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

INSERT INTO llm_providers (name, display_name, default_model, fallback_order) VALUES
('litellm',  'LiteLLM (Custom Key)', 'anthropic/claude-opus-4-6', 1),
('claude',   'Anthropic Claude',     'claude-opus-4-6',            2),
('gpt',      'OpenAI GPT',           'gpt-4o',                     3),
('deepseek', 'DeepSeek',             'deepseek-chat',              4),
('gemini',   'Google Gemini',        'gemini-1.5-pro',             5),
('mistral',  'Mistral AI',           'mistral-large-latest',       6);

-- LLM call logs
CREATE TABLE llm_logs (
    id SERIAL PRIMARY KEY,
    provider VARCHAR(50),
    model VARCHAR(100),
    call_type VARCHAR(50),
    prompt_tokens INT DEFAULT 0,
    completion_tokens INT DEFAULT 0,
    total_tokens INT DEFAULT 0,
    cost_usd FLOAT DEFAULT 0,
    response_time_ms INT,
    success BOOLEAN DEFAULT true,
    error_message TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX idx_llm_logs_created ON llm_logs(created_at DESC);
CREATE INDEX idx_llm_logs_provider ON llm_logs(provider);
```

---

## SQLAlchemy Models (backend/db/models.py)

```python
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Date, JSON, BigInteger, Text, UniqueConstraint, Index
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()

class Setting(Base):
    __tablename__ = "settings"
    id          = Column(Integer, primary_key=True)
    key         = Column(String(100), unique=True, nullable=False)
    value       = Column(Text)
    type        = Column(String(20), default="string")
    description = Column(Text)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class BrokerCredential(Base):
    __tablename__ = "broker_credentials"
    id                     = Column(Integer, primary_key=True)
    broker                 = Column(String(50), nullable=False)
    mode                   = Column(String(10), nullable=False)
    credentials_encrypted  = Column(Text)
    is_active              = Column(Boolean, default=False)
    last_tested            = Column(DateTime)
    test_status            = Column(String(20))
    created_at             = Column(DateTime, default=datetime.utcnow)
    updated_at             = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__         = (UniqueConstraint("broker", "mode"),)

class Strategy(Base):
    __tablename__ = "strategies"
    id                  = Column(Integer, primary_key=True)
    name                = Column(String(50), unique=True, nullable=False)
    display_name        = Column(String(100))
    description         = Column(Text)
    paper_enabled       = Column(Boolean, default=False)
    live_enabled        = Column(Boolean, default=False)
    params              = Column(JSON, default=dict)
    total_trades_paper  = Column(Integer, default=0)
    wins_paper          = Column(Integer, default=0)
    total_trades_live   = Column(Integer, default=0)
    wins_live           = Column(Integer, default=0)
    created_at          = Column(DateTime, default=datetime.utcnow)
    updated_at          = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Trade(Base):
    __tablename__ = "trades"
    id                 = Column(Integer, primary_key=True)
    trade_id           = Column(String(50), unique=True, nullable=False)
    mode               = Column(String(10), nullable=False)
    symbol             = Column(String(20), nullable=False)
    strategy           = Column(String(50))
    side               = Column(String(5), nullable=False)
    quantity           = Column(Integer, nullable=False)
    entry_price        = Column(Float, nullable=False)
    exit_price         = Column(Float)
    stop_loss          = Column(Float)
    target             = Column(Float)
    entry_time         = Column(DateTime, nullable=False)
    exit_time          = Column(DateTime)
    status             = Column(String(20), default="OPEN")
    pnl                = Column(Float, default=0)
    pnl_pct            = Column(Float, default=0)
    brokerage          = Column(Float, default=0)
    net_pnl            = Column(Float, default=0)
    signal_confidence  = Column(Float)
    exit_reason        = Column(String(50))
    broker_order_id    = Column(String(100))
    llm_review         = Column(JSON)
    created_at         = Column(DateTime, default=datetime.utcnow)
    __table_args__     = (
        Index("idx_trades_mode", "mode"),
        Index("idx_trades_symbol", "symbol"),
        Index("idx_trades_entry_time", "entry_time"),
    )

class DailyPnL(Base):
    __tablename__ = "daily_pnl"
    id                  = Column(Integer, primary_key=True)
    date                = Column(Date, unique=True, nullable=False)
    paper_pnl           = Column(Float, default=0)
    paper_pnl_pct       = Column(Float, default=0)
    paper_trades        = Column(Integer, default=0)
    paper_wins          = Column(Integer, default=0)
    paper_capital_eod   = Column(Float, default=0)
    live_pnl            = Column(Float, default=0)
    live_pnl_pct        = Column(Float, default=0)
    live_trades         = Column(Integer, default=0)
    live_wins           = Column(Integer, default=0)
    live_capital_eod    = Column(Float, default=0)
    market_mood         = Column(String(20))
    llm_summary         = Column(Text)
    created_at          = Column(DateTime, default=datetime.utcnow)

class CapitalHistory(Base):
    __tablename__ = "capital_history"
    id              = Column(Integer, primary_key=True)
    date            = Column(Date, nullable=False)
    mode            = Column(String(10), nullable=False)
    capital         = Column(Float, nullable=False)
    daily_pnl       = Column(Float, default=0)
    cumulative_pnl  = Column(Float, default=0)
    peak_capital    = Column(Float, default=0)
    drawdown_pct    = Column(Float, default=0)
    created_at      = Column(DateTime, default=datetime.utcnow)
    __table_args__  = (UniqueConstraint("date", "mode"),)

class Goal(Base):
    __tablename__ = "goals"
    id                      = Column(Integer, primary_key=True)
    name                    = Column(String(100), default="10 Crore Goal")
    target_amount           = Column(Float, default=10_000_000)
    initial_capital         = Column(Float, nullable=False)
    start_date              = Column(Date, nullable=False)
    estimated_completion    = Column(Date)
    current_live_capital    = Column(Float, default=0)
    current_paper_capital   = Column(Float, default=0)
    progress_pct            = Column(Float, default=0)
    daily_growth_rate       = Column(Float, default=0)
    monthly_topup           = Column(Float, default=1000)
    updated_at              = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class GoalMilestone(Base):
    __tablename__ = "goal_milestones"
    id               = Column(Integer, primary_key=True)
    label            = Column(String(50), nullable=False)
    target_amount    = Column(Float, nullable=False)
    achieved         = Column(Boolean, default=False)
    achieved_date    = Column(Date)
    achieved_capital = Column(Float)
    mode             = Column(String(10), default="live")
    created_at       = Column(DateTime, default=datetime.utcnow)

class LLMProvider(Base):
    __tablename__ = "llm_providers"
    id                  = Column(Integer, primary_key=True)
    name                = Column(String(50), unique=True, nullable=False)
    display_name        = Column(String(100))
    default_model       = Column(String(100))
    api_key_encrypted   = Column(Text)
    base_url            = Column(Text)
    is_active           = Column(Boolean, default=False)
    fallback_order      = Column(Integer, default=99)
    total_calls         = Column(BigInteger, default=0)
    total_tokens        = Column(BigInteger, default=0)
    total_cost_usd      = Column(Float, default=0)
    last_used           = Column(DateTime)
    created_at          = Column(DateTime, default=datetime.utcnow)

class LLMLog(Base):
    __tablename__ = "llm_logs"
    id                  = Column(Integer, primary_key=True)
    provider            = Column(String(50))
    model               = Column(String(100))
    call_type           = Column(String(50))
    prompt_tokens       = Column(Integer, default=0)
    completion_tokens   = Column(Integer, default=0)
    total_tokens        = Column(Integer, default=0)
    cost_usd            = Column(Float, default=0)
    response_time_ms    = Column(Integer)
    success             = Column(Boolean, default=True)
    error_message       = Column(Text)
    created_at          = Column(DateTime, default=datetime.utcnow)
```

---

## DB Factory (Pluggable)

### backend/db/factory.py
```python
"""
Pluggable database factory.
Reads db_type from settings table (or env fallback).
Supports: postgresql, sqlite, mysql
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
import os

def get_database_url() -> str:
    db_type = os.getenv("DB_TYPE", "postgresql")

    if db_type == "postgresql":
        return (
            f"postgresql+asyncpg://"
            f"{os.getenv('DB_USER','postgres')}:"
            f"{os.getenv('DB_PASS','trading@123')}@"
            f"{os.getenv('DB_HOST','localhost')}:"
            f"{os.getenv('DB_PORT','5432')}/"
            f"{os.getenv('DB_NAME','algo_trading')}"
        )
    elif db_type == "sqlite":
        return "sqlite+aiosqlite:///./algo_trading.db"
    elif db_type == "mysql":
        return (
            f"mysql+aiomysql://"
            f"{os.getenv('DB_USER')}:{os.getenv('DB_PASS')}@"
            f"{os.getenv('DB_HOST')}:{os.getenv('DB_PORT','3306')}/"
            f"{os.getenv('DB_NAME')}"
        )
    raise ValueError(f"Unsupported DB type: {db_type}")

engine = create_async_engine(get_database_url(), echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
```

---

## Encryption (backend/security/encryption.py)

```python
"""
Fernet symmetric encryption for API keys and credentials.
Master key stored ONLY in environment variable, never in DB.
"""
from cryptography.fernet import Fernet
import os
import base64

class EncryptionService:
    def __init__(self):
        key = os.getenv("ENCRYPTION_KEY")
        if not key:
            raise ValueError("ENCRYPTION_KEY env var not set")
        self.fernet = Fernet(key.encode())

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self.fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        if not ciphertext:
            return ""
        return self.fernet.decrypt(ciphertext.encode()).decode()

    @staticmethod
    def generate_key() -> str:
        """Run once to generate master key, store in .env"""
        return Fernet.generate_key().decode()

_service = None
def get_encryption_service() -> EncryptionService:
    global _service
    if _service is None:
        _service = EncryptionService()
    return _service
```

---

## Docker Compose

### docker-compose.yml
```yaml
version: "3.9"

services:
  postgres:
    image: postgres:16-alpine
    container_name: algo_postgres
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: trading@123
      POSTGRES_DB: algo_trading
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./docker/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql
    restart: unless-stopped
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 10s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    container_name: algo_redis
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
    restart: unless-stopped
    command: redis-server --maxmemory 256mb --maxmemory-policy allkeys-lru

  backend:
    build:
      context: ./backend
      dockerfile: Dockerfile
    container_name: algo_backend
    ports:
      - "8000:8000"
    environment:
      - DB_TYPE=postgresql
      - DB_HOST=postgres
      - DB_PORT=5432
      - DB_USER=postgres
      - DB_PASS=trading@123
      - DB_NAME=algo_trading
      - REDIS_URL=redis://redis:6379/0
      - ENCRYPTION_KEY=${ENCRYPTION_KEY}
      - JWT_SECRET=${JWT_SECRET}
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_started
    restart: unless-stopped
    volumes:
      - ./backend:/app

volumes:
  postgres_data:
  redis_data:
```

---

## Environment Config (.env.example)
```env
# Database
DB_TYPE=postgresql
DB_HOST=localhost
DB_PORT=5432
DB_USER=postgres
DB_PASS=trading@123
DB_NAME=algo_trading

# Redis
REDIS_URL=redis://localhost:6379/0

# Security (generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
ENCRYPTION_KEY=your-fernet-key-here
JWT_SECRET=your-jwt-secret-here

# App
APP_ENV=development
LOG_LEVEL=INFO
```

---

## Alembic Setup

```bash
# Initial setup (run once)
pip install alembic
alembic init alembic

# Create first migration
alembic revision --autogenerate -m "initial_schema"

# Apply migration
alembic upgrade head

# Rollback
alembic downgrade -1
```

---

## DBeaver Connection Steps

1. Open DBeaver
2. File → New → Database Connection → PostgreSQL
3. Fill: Host=localhost, Port=5432, DB=algo_trading, User=postgres, Pass=trading@123
4. Test Connection → Finish
5. To run SQL: Right click DB → SQL Editor → Open SQL Script
6. Paste schema SQL → Execute All (Ctrl+Alt+X)

---

## Module Testing Checklist
- [ ] PostgreSQL container starts and is healthy
- [ ] Redis container starts
- [ ] All 10 tables created with correct schema
- [ ] Default settings seeded correctly
- [ ] SQLAlchemy connects to PostgreSQL
- [ ] SQLAlchemy connects to SQLite (for testing)
- [ ] Fernet encrypt → store → retrieve → decrypt works
- [ ] API keys never appear in logs
- [ ] Alembic migration runs without errors
- [ ] Docker compose up brings entire stack up
