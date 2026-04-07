# Low-Level Design (LLD)

> **Project:** Paper Trading Platform
> **Version:** 1.0
> **Date:** 2026-02-24
> **Status:** Active

---

## Table of Contents

1. [SQLAlchemy Models](#1-sqlalchemy-models)
2. [Pydantic Schemas](#2-pydantic-schemas)
3. [Broker Class Hierarchy](#3-broker-class-hierarchy)
4. [Strategy Class Hierarchy](#4-strategy-class-hierarchy)
5. [LLM Class Hierarchy](#5-llm-class-hierarchy)
6. [Error Handling Patterns](#6-error-handling-patterns)
7. [Retry Logic](#7-retry-logic)
8. [Circuit Breaker Pattern](#8-circuit-breaker-pattern)
9. [Encryption/Decryption Flow](#9-encryptiondecryption-flow)

---

## 1. SQLAlchemy Models

All models use SQLAlchemy 2.x declarative base with typed columns.

### 1.1 Base Model

```python
from sqlalchemy import Column, DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase
import uuid

class Base(DeclarativeBase):
    pass

class TimestampMixin:
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
```

### 1.2 User Model

```python
class User(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(117)+chr(115)+chr(101)+chr(114)+chr(115)+chr(39)

    username     = Column(String(50), unique=True, nullable=False)
    email        = Column(String(255), unique=True, nullable=False)
    password_hash= Column(String(255), nullable=False)
    is_active    = Column(Boolean, default=True)
    is_admin     = Column(Boolean, default=False)

    # Relationships
    trades     = relationship(Trade,     back_populates=user)
    goals      = relationship(Goal,      back_populates=user)
    settings   = relationship(Setting,   back_populates=user)
    strategies = relationship(Strategy,  back_populates=user)
```

### 1.3 Trade Model

```python
class Trade(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(116)+chr(114)+chr(97)+chr(100)+chr(101)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id), nullable=False)
    strategy_id  = Column(UUID, ForeignKey(strategies.id))
    symbol       = Column(String(50), nullable=False)
    side         = Column(Enum(BUY, SELL), nullable=False)
    qty          = Column(Integer, nullable=False)
    entry_price  = Column(Numeric(12,4), nullable=False)
    exit_price   = Column(Numeric(12,4))
    pnl          = Column(Numeric(12,4))
    status       = Column(Enum(OPEN, CLOSED, CANCELLED), default=OPEN)
    mode         = Column(Enum(paper, live), nullable=False)
    broker       = Column(String(20), nullable=False)
    order_id     = Column(String(100))
    llm_rationale= Column(Text)

    user         = relationship(User, back_populates=trades)
    strategy     = relationship(Strategy, back_populates=trades)
```

### 1.4 Position Model

```python
class Position(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(112)+chr(111)+chr(115)+chr(105)+chr(116)+chr(105)+chr(111)+chr(110)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id), nullable=False)
    strategy_id  = Column(UUID, ForeignKey(strategies.id))
    symbol       = Column(String(50), nullable=False)
    qty          = Column(Integer, nullable=False)
    avg_price    = Column(Numeric(12,4), nullable=False)
    ltp          = Column(Numeric(12,4))
    unrealized_pnl = Column(Numeric(12,4))
    status       = Column(Enum(open, closed), default=open)
    mode         = Column(Enum(paper, live), nullable=False)
    opened_at    = Column(DateTime(timezone=True))
    closed_at    = Column(DateTime(timezone=True))
```

### 1.5 Strategy Model

```python
class Strategy(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(115)+chr(116)+chr(114)+chr(97)+chr(116)+chr(101)+chr(103)+chr(105)+chr(101)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id), nullable=False)
    name         = Column(String(50), nullable=False)
    type         = Column(Enum(ORB, VWAP, MOMENTUM), nullable=False)
    enabled      = Column(Boolean, default=False)
    config       = Column(JSONB, nullable=False, default=dict)
    description  = Column(Text)

    user         = relationship(User, back_populates=strategies)
    trades       = relationship(Trade, back_populates=strategy)
```

### 1.6 Goal Model

```python
class Goal(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(103)+chr(111)+chr(97)+chr(108)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id), nullable=False)
    name         = Column(String(100), nullable=False)
    goal_type    = Column(Enum(DAILY_PNL,WEEKLY_PNL,TRADE_COUNT,WIN_RATE), nullable=False)
    target_value = Column(Numeric(12,4), nullable=False)
    current_value= Column(Numeric(12,4), default=0)
    status       = Column(Enum(active, completed, paused), default=active)
    period_start = Column(Date, nullable=False)
    period_end   = Column(Date, nullable=False)
    completed_at = Column(DateTime(timezone=True))

    user         = relationship(User, back_populates=goals)
```

### 1.7 Setting Model

```python
class Setting(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(115)+chr(101)+chr(116)+chr(116)+chr(105)+chr(110)+chr(103)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id), nullable=False)
    key          = Column(String(100), nullable=False)
    value        = Column(Text, nullable=False)
    value_type   = Column(Enum(str,int,float,bool,json), nullable=False)
    encrypted    = Column(Boolean, default=False)
    requires_restart = Column(Boolean, default=False)

    __table_args__ = (UniqueConstraint(user_id, key),)
```

### 1.8 LLM Log Model

```python
class LLMLog(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(108)+chr(108)+chr(109)+chr(95)+chr(108)+chr(111)+chr(103)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id))
    prompt_hash  = Column(String(64), index=True)
    prompt       = Column(Text, nullable=False)
    response     = Column(Text)
    model        = Column(String(100))
    provider     = Column(String(50))
    latency_ms   = Column(Integer)
    tokens_in    = Column(Integer)
    tokens_out   = Column(Integer)
    is_cached    = Column(Boolean, default=False)
    error        = Column(Text)
```

### 1.9 Backtest Run Model

```python
class BacktestRun(TimestampMixin, Base):
    __tablename__ = chr(39)+chr(98)+chr(97)+chr(99)+chr(107)+chr(116)+chr(101)+chr(115)+chr(116)+chr(95)+chr(114)+chr(117)+chr(110)+chr(115)+chr(39)

    user_id      = Column(UUID, ForeignKey(users.id))
    strategy_id  = Column(UUID, ForeignKey(strategies.id))
    start_date   = Column(Date, nullable=False)
    end_date     = Column(Date, nullable=False)
    initial_capital = Column(Numeric(12,2), nullable=False)
    status       = Column(Enum(pending,running,completed,failed), default=pending)
    result       = Column(JSONB)
    error        = Column(Text)
    progress_pct = Column(Integer, default=0)
```

---
## 2. Pydantic Schemas

### 2.1 Auth Schemas

```python
class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8)

class LoginResponse(BaseModel):
    access_token:  str
    refresh_token: str
    token_type:    str = bearer
    expires_in:    int
```

### 2.2 Trade Schemas

```python
class TradeSide(str, Enum): BUY = BUY; SELL = SELL
class TradeMode(str, Enum): PAPER = paper; LIVE = live

class TradeResponse(BaseModel):
    id:            str
    symbol:        str
    side:          TradeSide
    qty:           int
    entry_price:   Decimal
    exit_price:    Optional[Decimal]
    pnl:           Optional[Decimal]
    status:        str
    mode:          TradeMode
    broker:        str
    strategy_name: Optional[str]
    llm_rationale: Optional[str]
    created_at:    datetime
```

### 2.3 Strategy Config Schemas

```python
class ORBConfig(BaseModel):
    orb_period_minutes: int   = Field(15, ge=1, le=60)
    stop_loss_pct:      float = Field(0.5, gt=0, le=5.0)
    target_pct:         float = Field(1.0, gt=0, le=10.0)
    lot_size:           int   = Field(50, ge=1)
    max_trades_per_day: int   = Field(2, ge=1, le=10)

class VWAPConfig(BaseModel):
    deviation_threshold: float = Field(0.5, gt=0)
    min_volume_ratio:    float = Field(1.5, gt=1.0)
    lot_size:            int   = Field(50, ge=1)
    stop_loss_pct:       float = Field(0.3, gt=0)

class MomentumConfig(BaseModel):
    lookback_period:    int   = Field(20, ge=5, le=200)
    momentum_threshold: float = Field(2.0, gt=0)
    rsi_oversold:       int   = Field(30, ge=10, le=40)
    rsi_overbought:     int   = Field(70, ge=60, le=90)
    lot_size:           int   = Field(50, ge=1)
```

### 2.4 Goal Schemas

```python
class GoalType(str, Enum):
    DAILY_PNL   = DAILY_PNL
    WEEKLY_PNL  = WEEKLY_PNL
    TRADE_COUNT = TRADE_COUNT
    WIN_RATE    = WIN_RATE

class GoalCreate(BaseModel):
    name:         str   = Field(min_length=1, max_length=100)
    goal_type:    GoalType
    target_value: float = Field(gt=0)
    period_start: date
    period_end:   date

class GoalResponse(GoalCreate):
    id:            str
    current_value: float
    pct_complete:  float
    status:        str
    completed_at:  Optional[datetime]
```

---
## 3. Broker Class Hierarchy

### 3.1 Class Hierarchy Overview

```text
BaseBroker (ABC)
    +-- PaperBroker       (simulated trading)
    +-- DhanBroker        (Dhan API integration)
    +-- ShoonyaBroker     (Shoonya API integration)
    +-- ZerodhaBroker     (Zerodha Kite API integration)
```

### 3.2 BaseBroker Abstract Class

```python
from abc import ABC, abstractmethod
from typing import Optional
from dataclasses import dataclass

@dataclass
class Quote:
    symbol: str
    ltp:    float
    open:   float
    high:   float
    low:    float
    volume: int
    ts:     datetime

@dataclass
class OrderResult:
    order_id:    str
    status:      str
    fill_price:  Optional[float]
    filled_qty:  int
    message:     str

class BaseBroker(ABC):
    def __init__(self, config: dict):
        self.config = config
        self.is_connected: bool = False

    @abstractmethod
    async def connect(self) -> bool: ...

    @abstractmethod
    async def get_quote(self, symbol: str) -> Quote: ...

    @abstractmethod
    async def place_order(
        self, symbol: str, side: str, qty: int,
        order_type: str = MARKET
    ) -> OrderResult: ...

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool: ...

    @abstractmethod
    async def get_positions(self) -> list[dict]: ...

    async def validate_credentials(self) -> bool:
        try:
            await self.connect()
            return self.is_connected
        except Exception:
            return False
```

### 3.3 PaperBroker Implementation

```python
class PaperBroker(BaseBroker):
    Simulates order execution. Never calls external APIs.

    def __init__(self, config: dict):
        super().__init__(config)
        self.slippage_bps = config.get(slippage_bps, 2)
        self._positions:  dict = {}
        self._order_seq:  int  = 0

    async def connect(self) -> bool:
        self.is_connected = True
        return True

    async def get_quote(self, symbol: str) -> Quote:
        # Returns last known price from Redis or generates synthetic
        cached = await redis.hgetall(f market_data:{symbol})
        return Quote(symbol=symbol, ltp=float(cached[ltp]), ...)

    async def place_order(self, symbol, side, qty, order_type=MARKET):
        self._order_seq += 1
        order_id = f PAPER_{self._order_seq:08d}
        # Apply slippage simulation
        quote = await self.get_quote(symbol)
        slip  = quote.ltp * self.slippage_bps / 10000
        fill_price = quote.ltp + slip if side == BUY else quote.ltp - slip
        return OrderResult(order_id=order_id, fill_price=fill_price, ...)
```

### 3.4 DhanBroker Implementation

```python
class DhanBroker(BaseBroker):
    Integrates with Dhan REST API. Handles auth and retries.

    BASE_URL = https://api.dhan.co/v2

    async def connect(self) -> bool:
        headers = {access-token: self.config[api_key]}
        resp = await self._http.get(f {self.BASE_URL}/profile, headers=headers)
        self.is_connected = resp.status_code == 200
        return self.is_connected

    async def get_quote(self, symbol: str) -> Quote:
        resp = await self._http.get(f {self.BASE_URL}/quotes/{symbol})
        data = resp.json()
        return Quote(symbol=symbol, ltp=data[lastPrice], ...)

    async def place_order(self, symbol, side, qty, order_type=MARKET):
        payload = {symbol, transactionType: side, quantity: qty, orderType: order_type}
        resp = await self._http.post(f {self.BASE_URL}/orders, json=payload)
        return OrderResult(order_id=resp.json()[orderId], ...)
```

### 3.5 ShoonyaBroker and ZerodhaBroker

Both follow the same BaseBroker interface.
- ShoonyaBroker: Uses Finvasia Shoonya websocket API for live quotes
- ZerodhaBroker: Uses Zerodha Kite Connect REST + WebSocket for streaming

---
## 4. Strategy Class Hierarchy

### 4.1 Class Hierarchy

```text
BaseStrategy (ABC)
    +-- ORBStrategy    (Opening Range Breakout)
    +-- VWAPStrategy   (Volume Weighted Average Price)
    +-- MomentumStrategy (RSI + Momentum)
```

### 4.2 BaseStrategy Abstract Class

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

@dataclass
class Signal:
    action:   str  # BUY, SELL, HOLD
    symbol:   str
    qty:      int
    reason:   str
    confidence: float = 0.0  # 0.0-1.0

class BaseStrategy(ABC):
    def __init__(self, strategy_id: str, config: dict):
        self.strategy_id = strategy_id
        self.config      = config
        self.name:  str  = self.__class__.__name__
        self._data: dict = {}  # rolling market data buffer

    @abstractmethod
    async def evaluate(self, quote: Quote) -> Signal: ...

    @abstractmethod
    def get_symbols(self) -> list[str]: ...

    def update_config(self, new_config: dict) -> None:
        self.config.update(new_config)

    def should_skip_today(self) -> bool:
        Returns True if max_trades_per_day already reached.
        today_count = get_trade_count_today(self.strategy_id)
        return today_count >= self.config.get(max_trades_per_day, 999)
```

### 4.3 ORBStrategy Implementation

```python
class ORBStrategy(BaseStrategy):
    Opening Range Breakout: enters trade when price
    breaks above/below the first N-minute candle range.

    def __init__(self, strategy_id, config):
        super().__init__(strategy_id, config)
        self.orb_period = config.get(orb_period_minutes, 15)
        self.orb_high:  Optional[float] = None
        self.orb_low:   Optional[float] = None
        self.orb_set:   bool = False

    async def evaluate(self, quote: Quote) -> Signal:
        now = datetime.now(tz=IST)
        market_open = now.replace(hour=9, minute=15, second=0)
        orb_end = market_open + timedelta(minutes=self.orb_period)

        if now < orb_end:
            # Still in ORB window - track high/low
            self.orb_high = max(self.orb_high or 0, quote.high)
            self.orb_low  = min(self.orb_low or 999999, quote.low)
            return Signal(action=HOLD, symbol=quote.symbol, qty=0, reason=ORB forming)

        # ORB window closed - check for breakout
        if not self.orb_set:
            self.orb_set = True

        lot_size = self.config.get(lot_size, 50)
        if quote.ltp > self.orb_high:
            return Signal(BUY, quote.symbol, lot_size, Breakout above ORB high)
        elif quote.ltp < self.orb_low:
            return Signal(SELL, quote.symbol, lot_size, Breakdown below ORB low)
        return Signal(HOLD, quote.symbol, 0, Within ORB range)
```

### 4.4 VWAPStrategy and MomentumStrategy

VWAPStrategy: Computes running VWAP from tick data.
  Enter BUY when LTP deviates below VWAP by deviation_threshold.
  Enter SELL when LTP exceeds VWAP by deviation_threshold.
  Volume confirmation: volume_ratio > min_volume_ratio required.

MomentumStrategy: Uses RSI and price momentum.
  BUY when RSI < rsi_oversold AND momentum > momentum_threshold.
  SELL when RSI > rsi_overbought AND momentum < -momentum_threshold.
  lookback_period controls RSI calculation window.

---
## 5. LLM Class Hierarchy

### 5.1 Class Hierarchy

```text
BaseLLMClient (ABC)
    +-- LiteLLMClient   (routes to openai/anthropic/google/local)
```

### 5.2 BaseLLMClient

```python
class BaseLLMClient(ABC):
    @abstractmethod
    async def analyze(self, context: dict) -> str: ...

    @abstractmethod
    async def test_connection(self) -> bool: ...
```

### 5.3 LiteLLMClient Implementation

```python
import litellm
import hashlib

PROVIDER_MODELS = {
    openai:    gpt-4o,
    anthropic: claude-opus-4-6,
    google:    gemini/gemini-2.0-flash,
    local:     ollama/llama3.2,
}

class LiteLLMClient(BaseLLMClient):
    def __init__(self, provider: str, api_key: str, redis_client):
        self.provider   = provider
        self.model      = PROVIDER_MODELS[provider]
        self.api_key    = api_key
        self.redis      = redis_client
        self.fallback   = LLM analysis unavailable. Trade on technical signal.

    def _build_prompt(self, context: dict) -> str:
        return (
            Analyze trade: symbol signal price strategy indicators.,
            Signal: ...
            Current price: ...
            Strategy: ...
            Indicators: ...
            Provide a 1-sentence rationale for this trade.
        )

    async def analyze(self, context: dict) -> str:
        prompt = self._build_prompt(context)
        h = hashlib.sha256(prompt.encode()).hexdigest()
        cache_key = f llm_cache:{h}

        cached = await self.redis.get(cache_key)
        if cached:
            return cached.decode()

        try:
            resp = await litellm.acompletion(
                model=self.model,
                messages=[{role: user, content: prompt}],
                temperature=0.3,
                max_tokens=200,
                timeout=5.0,
                api_key=self.api_key,
            )
            content = resp.choices[0].message.content.strip()
            await self.redis.setex(cache_key, 300, content)
            return content
        except Exception as e:
            logger.warning(f LLM analysis failed: {e})
            return self.fallback
```

---
## 6. Error Handling Patterns

### 6.1 Custom Exception Hierarchy

```python
class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 500):
        self.code        = code
        self.message     = message
        self.status_code = status_code

class BrokerError(AppError): pass
class BrokerConnectionError(BrokerError): pass
class BrokerOrderError(BrokerError): pass
class BrokerRateLimitError(BrokerError): pass

class RiskViolationError(AppError): pass
class DailyLossLimitError(RiskViolationError): pass
class MaxPositionsError(RiskViolationError): pass

class LLMError(AppError): pass
class LLMTimeoutError(LLMError): pass
class LLMProviderError(LLMError): pass

class AuthError(AppError): pass
class TokenExpiredError(AuthError): pass
class InvalidTokenError(AuthError): pass
```

### 6.2 Global Exception Handler (FastAPI)

```python
@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            error: {
                code:       exc.code,
                message:    exc.message,
                request_id: request.state.request_id,
                timestamp:  datetime.utcnow().isoformat() + Z,
            }
        },
    )
```

### 6.3 Error Severity Levels

| Error Type | Severity | Action |
|------------|----------|--------|
| BrokerConnectionError | CRITICAL | Stop trading; alert via WebSocket |
| BrokerRateLimitError | WARNING | Retry with backoff; skip current tick |
| BrokerOrderError | ERROR | Log; skip this signal; continue |
| DailyLossLimitError | CRITICAL | Trip circuit breaker; halt all trading |
| MaxPositionsError | WARNING | Reject new order; log |
| LLMTimeoutError | WARNING | Use static fallback; continue |
| ValidationError | ERROR | Return 422 to client |
| AuthError | ERROR | Return 401/403 to client |

---
## 7. Retry Logic

### 7.1 Exponential Backoff Decorator

```python
import asyncio
from functools import wraps

def retry_with_backoff(
    max_retries: int = 3,
    base_delay:  float = 1.0,
    max_delay:   float = 30.0,
    exceptions:  tuple = (BrokerError,),
):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exc = None
            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    if attempt == max_retries:
                        raise
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    logger.warning(f Retry {attempt+1}/{max_retries} in {delay}s)
                    await asyncio.sleep(delay)
            raise last_exc
        return wrapper
    return decorator

# Usage on broker methods:
@retry_with_backoff(max_retries=3, exceptions=(BrokerRateLimitError,))
async def place_order(self, ...): ...
```

### 7.2 Retry Configuration per Operation

| Operation | Max Retries | Base Delay | Retry On |
|-----------|-------------|------------|----------|
| Broker.place_order | 3 | 1s | RateLimitError, ConnectionError |
| Broker.get_quote | 2 | 0.5s | ConnectionError, Timeout |
| Broker.cancel_order | 5 | 2s | All BrokerErrors |
| LLMService.analyze | 2 | 1s | LLMTimeoutError |
| DB write operations | 3 | 0.5s | OperationalError |
| Redis operations | 2 | 0.1s | ConnectionError |

---

## 8. Circuit Breaker Pattern

### 8.1 Daily Loss Limit Circuit Breaker

```python
class CircuitBreaker:
    Trips when daily PnL loss exceeds max_daily_loss config.
    Prevents ALL new orders until manually reset or next market day.

    def __init__(self, redis, mode: str):
        self.redis    = redis
        self.mode     = mode  # paper or live
        self.cb_key   = f circuit_breaker:{mode}

    async def is_tripped(self) -> bool:
        return await self.redis.exists(self.cb_key) > 0

    async def trip(self, reason: str) -> None:
        await self.redis.set(self.cb_key, reason)
        logger.critical(f Circuit breaker tripped [{self.mode}]: {reason})
        await ws_manager.broadcast({
            type: RISK_ALERT,
            payload: {alert_type: DAILY_LOSS_LIMIT, action: TRADING_HALTED},
        })

    async def reset(self) -> None:
        await self.redis.delete(self.cb_key)
        logger.info(f Circuit breaker reset [{self.mode}])
```

### 8.2 RiskManager Integration

```python
class RiskManager:
    async def check(self, signal: Signal, mode: str) -> None:
        Raises RiskViolationError if any check fails.

        # 1. Circuit breaker check
        cb = CircuitBreaker(self.redis, mode)
        if await cb.is_tripped():
            raise DailyLossLimitError(CIRCUIT_BREAKER_OPEN, Trading halted: daily loss limit exceeded, 403)

        # 2. Daily loss check
        date_key = datetime.now().strftime(%Y-%m-%d)
        pnl_val  = await self.redis.get(f daily_pnl:{mode}:{date_key})
        daily_pnl = float(pnl_val or 0)
        max_loss  = float(await self._get_setting(max_daily_loss))

        if daily_pnl <= -abs(max_loss):
            await cb.trip(f Daily loss {daily_pnl} exceeds limit {max_loss})
            raise DailyLossLimitError(DAILY_LOSS_EXCEEDED, Daily loss limit reached, 403)

        # 3. Max positions check
        pos_count  = int(await self.redis.get(f open_positions_count:{mode}) or 0)
        max_pos    = int(await self._get_setting(max_open_positions))
        if pos_count >= max_pos:
            raise MaxPositionsError(MAX_POSITIONS, Max open positions reached, 403)
```

---
## 9. Encryption/Decryption Flow

### 9.1 Encryption Strategy

All sensitive values (broker API keys, LLM API keys) are encrypted
at rest using AES-256-GCM via the cryptography library.
The encryption key is loaded from ENCRYPTION_KEY environment variable.

### 9.2 EncryptionService Implementation

```python
from cryptography.fernet import Fernet
import os, base64

class EncryptionService:
    def __init__(self):
        key = os.environ[ENCRYPTION_KEY]
        # Ensure 32-byte Fernet-compatible key
        padded = key.ljust(32, 0)[:32].encode()
        self._fernet = Fernet(base64.urlsafe_b64encode(padded))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        return self._fernet.decrypt(ciphertext.encode()).decode()

    def is_encrypted(self, value: str) -> bool:
        # Fernet tokens start with gAAAAA
        return value.startswith(gAAAAA)
```

### 9.3 Encryption Flow

```text
User submits API key via PUT /api/v1/settings
  body: {value: sk-abc123}
        +
        v
SettingsRouter.update()
  + If setting.encrypted=True:
      value = EncryptionService.encrypt(value)
  + PostgreSQL INSERT/UPDATE settings SET value=encrypted_value
  + Return: {value: [ENCRYPTED]} to client (never raw key)
```

### 9.4 Decryption Flow (Broker Init)

```text
BrokerFactory.reload(broker_name)
  + SELECT value FROM settings WHERE key=broker_api_key
  + If setting.encrypted=True:
      plaintext = EncryptionService.decrypt(encrypted_value)
  + Instantiate broker with plaintext credential
  + plaintext only lives in memory, never written to disk
```

---

*End of Low-Level Design Document*