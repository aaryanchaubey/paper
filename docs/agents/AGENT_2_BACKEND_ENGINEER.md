# AGENT 2 — BACKEND ENGINEER (Core Engine)
## Implementation Guide

**Assigned To**: Claude Instance 2
**Stack**: Python 3.12, FastAPI, SQLAlchemy 2.0, APScheduler
**Owns**: backend/brokers/, backend/strategies/, backend/core/, backend/api/

---

## Mission
Build the trading engine core:
- All broker adapters (Paper, Dhan, Shoonya, Zerodha)
- Strategy engine (pluggable algos)
- Risk manager (circuit breakers, position sizing)
- Order lifecycle management
- REST API endpoints
- WebSocket server for real-time UI updates

---

## Broker Adapter Layer

### backend/brokers/base.py
```python
from abc import ABC, abstractmethod
from enum import Enum
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"

class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SLM = "SL-M"

class OrderStatus(str, Enum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    COMPLETE = "COMPLETE"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"

class Order(BaseModel):
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    order_type: OrderType
    status: OrderStatus
    timestamp: datetime
    mode: str  # "paper" or "live"

class Position(BaseModel):
    symbol: str
    quantity: int
    avg_price: float
    current_price: float
    pnl: float
    pnl_pct: float

class BrokerCapabilities(BaseModel):
    supports_paper: bool
    supports_live: bool
    supports_options: bool
    supports_futures: bool
    brokerage_per_trade: float
    api_cost_monthly: float

class BaseBroker(ABC):
    mode: str  # "paper" or "live"

    @abstractmethod
    async def place_order(self, symbol: str, side: OrderSide,
                         quantity: int, price: float,
                         order_type: OrderType) -> Order: pass

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool: pass

    @abstractmethod
    async def get_order_status(self, order_id: str) -> Order: pass

    @abstractmethod
    async def get_positions(self) -> list[Position]: pass

    @abstractmethod
    async def get_pnl(self) -> dict: pass

    @abstractmethod
    async def get_quote(self, symbol: str) -> dict: pass

    @abstractmethod
    async def get_capabilities(self) -> BrokerCapabilities: pass
```

### backend/brokers/paper.py
```python
"""
Full paper trading simulation. No external API needed.
Simulates order fills, slippage, brokerage.
"""
import uuid
from datetime import datetime
from backend.brokers.base import BaseBroker, Order, OrderSide, OrderType, OrderStatus, Position

class PaperBroker(BaseBroker):
    mode = "paper"

    def __init__(self, initial_capital: float):
        self.capital = initial_capital
        self.orders: dict[str, Order] = {}
        self.positions: dict[str, Position] = {}
        self.trade_log: list[dict] = []

    async def place_order(self, symbol, side, quantity, price, order_type) -> Order:
        # Simulate market fill with 0.02% slippage
        fill_price = price * (1.002 if side == OrderSide.BUY else 0.998)
        order_id = str(uuid.uuid4())[:8]

        # Deduct capital for buy
        cost = fill_price * quantity
        brokerage = 20.0  # flat ₹20 simulated

        if side == OrderSide.BUY:
            if cost + brokerage > self.capital:
                raise ValueError("Insufficient capital")
            self.capital -= (cost + brokerage)
            self.positions[symbol] = Position(
                symbol=symbol,
                quantity=quantity,
                avg_price=fill_price,
                current_price=fill_price,
                pnl=0.0,
                pnl_pct=0.0
            )
        else:
            if symbol not in self.positions:
                raise ValueError(f"No position in {symbol}")
            pos = self.positions[symbol]
            pnl = (fill_price - pos.avg_price) * quantity - brokerage
            self.capital += (fill_price * quantity) - brokerage
            del self.positions[symbol]

            self.trade_log.append({
                "symbol": symbol, "entry": pos.avg_price,
                "exit": fill_price, "pnl": pnl, "timestamp": datetime.now()
            })

        order = Order(
            order_id=order_id, symbol=symbol, side=side,
            quantity=quantity, price=fill_price,
            order_type=order_type, status=OrderStatus.COMPLETE,
            timestamp=datetime.now(), mode="paper"
        )
        self.orders[order_id] = order
        return order

    async def cancel_order(self, order_id: str) -> bool:
        if order_id in self.orders:
            self.orders[order_id].status = OrderStatus.CANCELLED
            return True
        return False

    async def get_positions(self) -> list[Position]:
        return list(self.positions.values())

    async def get_pnl(self) -> dict:
        daily_pnl = sum(t["pnl"] for t in self.trade_log)
        return {
            "daily_pnl": daily_pnl,
            "daily_pnl_pct": (daily_pnl / self.capital) * 100,
            "capital": self.capital,
            "trades_count": len(self.trade_log)
        }
```

### backend/brokers/factory.py
```python
from backend.db.crud.settings import get_setting
from backend.brokers.paper import PaperBroker
from backend.brokers.dhan import DhanBroker
from backend.brokers.shoonya import ShoonyaBroker
from backend.brokers.zerodha import ZerodhaBroker

_brokers = {}

async def get_broker(mode: str = None) -> BaseBroker:
    """
    mode: 'paper' or 'live'
    Returns configured broker for that mode.
    Paper and live run simultaneously.
    """
    if mode is None:
        mode = await get_setting("default_mode")  # 'paper' or 'live'

    if mode not in _brokers:
        _brokers[mode] = await _create_broker(mode)
    return _brokers[mode]

async def _create_broker(mode: str):
    if mode == "paper":
        provider = await get_setting("paper_provider")  # 'internal', 'dhan_paper', 'kite_free'
        capital = float(await get_setting("paper_capital") or 10000)
        if provider == "internal":
            return PaperBroker(initial_capital=capital)
        elif provider == "dhan_paper":
            return DhanBroker(mode="paper")  # Dhan's built-in paper mode
        # kite_free: use Kite sandbox
    elif mode == "live":
        provider = await get_setting("live_provider")  # 'shoonya', 'dhan', 'zerodha'
        if provider == "shoonya":
            return ShoonyaBroker()
        elif provider == "dhan":
            return DhanBroker(mode="live")
        elif provider == "zerodha":
            return ZerodhaBroker()

def reset_broker(mode: str):
    """Call when broker settings change"""
    if mode in _brokers:
        del _brokers[mode]
```

---

## Strategy Engine

### backend/strategies/base.py
```python
from abc import ABC, abstractmethod
from pydantic import BaseModel
from datetime import datetime

class Signal(BaseModel):
    symbol: str
    action: str          # "BUY" or "SELL"
    price: float
    stop_loss: float
    target: float
    quantity: int
    confidence: float    # 0.0 - 1.0
    strategy: str
    reason: str
    timestamp: datetime

class BaseStrategy(ABC):
    name: str
    description: str
    enabled: bool = True

    @abstractmethod
    async def scan(self, symbols: list[str]) -> list[Signal]:
        """Scan market and generate signals"""
        pass

    @abstractmethod
    async def should_exit(self, position: dict, current_price: float) -> bool:
        """Check if existing position should be exited"""
        pass
```

### backend/strategies/orb.py — Opening Range Breakout
```python
"""
Opening Range Breakout (ORB) Strategy
Logic:
- First 15 minutes form the "range" (High and Low of 9:15-9:30 candle)
- Buy when price breaks above range High with volume confirmation
- Sell when price breaks below range Low
- Stop Loss: opposite end of range
- Target: 1.5x to 2x the range size
"""
from backend.strategies.base import BaseStrategy, Signal
from backend.data.fetcher import get_ohlcv
from datetime import datetime, time

class ORBStrategy(BaseStrategy):
    name = "orb"
    description = "Opening Range Breakout - First 15 min candle breakout"
    timeframe = "15m"
    target_multiplier = 2.0      # target = range_size * 2
    min_range_pct = 0.3          # minimum range size (%)
    max_range_pct = 2.0          # maximum range size (%)
    volume_multiplier = 1.5      # breakout volume must be 1.5x avg

    async def scan(self, symbols: list[str]) -> list[Signal]:
        signals = []
        now = datetime.now().time()

        # ORB only valid after 9:30 AM
        if now < time(9, 30):
            return signals

        for symbol in symbols:
            try:
                signal = await self._check_orb(symbol)
                if signal:
                    signals.append(signal)
            except Exception:
                continue
        return signals

    async def _check_orb(self, symbol: str) -> Signal | None:
        candles = await get_ohlcv(symbol, interval="15m", count=3)
        if len(candles) < 2:
            return None

        opening_candle = candles[0]   # 9:15 - 9:30 candle
        current_candle = candles[-1]  # latest candle

        range_high = opening_candle["high"]
        range_low  = opening_candle["low"]
        range_size = range_high - range_low
        range_pct  = (range_size / range_low) * 100

        # Validate range size
        if not (self.min_range_pct <= range_pct <= self.max_range_pct):
            return None

        current_price = current_candle["close"]
        current_vol   = current_candle["volume"]
        avg_vol       = sum(c["volume"] for c in candles) / len(candles)

        # BUY signal: break above range high with volume
        if current_price > range_high and current_vol > avg_vol * self.volume_multiplier:
            return Signal(
                symbol=symbol,
                action="BUY",
                price=current_price,
                stop_loss=range_low,
                target=range_high + (range_size * self.target_multiplier),
                quantity=0,  # set by risk manager
                confidence=0.75,
                strategy=self.name,
                reason=f"ORB breakout above {range_high:.2f}, range={range_pct:.1f}%",
                timestamp=datetime.now()
            )

        # SELL signal: break below range low
        if current_price < range_low and current_vol > avg_vol * self.volume_multiplier:
            return Signal(
                symbol=symbol,
                action="SELL",
                price=current_price,
                stop_loss=range_high,
                target=range_low - (range_size * self.target_multiplier),
                quantity=0,
                confidence=0.70,
                strategy=self.name,
                reason=f"ORB breakdown below {range_low:.2f}",
                timestamp=datetime.now()
            )
        return None

    async def should_exit(self, position: dict, current_price: float) -> bool:
        return (current_price <= position["stop_loss"] or
                current_price >= position["target"])
```

---

## Risk Manager

### backend/core/risk_manager.py
```python
"""
Risk Manager — Guardian of capital.
Every trade must pass through here before execution.
"""
from backend.db.crud.settings import get_setting

class RiskManager:

    async def validate_signal(self, signal, portfolio) -> tuple[bool, str, int]:
        """
        Returns: (approved, reason, quantity)
        quantity=0 means rejected
        """
        capital = portfolio["capital"]
        daily_pnl_pct = portfolio["daily_pnl_pct"]
        open_positions = portfolio["open_positions"]

        # Rule 1: Daily loss circuit breaker
        max_daily_loss = float(await get_setting("max_daily_loss_pct") or 0.5)
        if daily_pnl_pct <= -max_daily_loss:
            return False, f"Daily loss limit {max_daily_loss}% hit. Trading stopped.", 0

        # Rule 2: Max concurrent positions
        max_positions = int(await get_setting("max_positions") or 3)
        if len(open_positions) >= max_positions:
            return False, f"Max positions {max_positions} reached.", 0

        # Rule 3: Max capital per trade
        max_trade_pct = float(await get_setting("max_trade_capital_pct") or 20)
        max_trade_capital = capital * (max_trade_pct / 100)

        # Rule 4: Position sizing (risk-based)
        risk_per_trade_pct = float(await get_setting("risk_per_trade_pct") or 1.0)
        risk_amount = capital * (risk_per_trade_pct / 100)
        risk_per_share = abs(signal.price - signal.stop_loss)
        if risk_per_share <= 0:
            return False, "Invalid stop loss", 0

        quantity = int(risk_amount / risk_per_share)
        cost = quantity * signal.price

        if cost > max_trade_capital:
            quantity = int(max_trade_capital / signal.price)

        if quantity <= 0:
            return False, "Quantity too small after risk sizing", 0

        # Rule 5: Minimum confidence
        min_confidence = float(await get_setting("min_signal_confidence") or 0.60)
        if signal.confidence < min_confidence:
            return False, f"Signal confidence {signal.confidence} below minimum {min_confidence}", 0

        return True, "Approved", quantity
```

---

## WebSocket Server (Real-time push to UI)

### backend/api/websocket.py
```python
from fastapi import WebSocket, WebSocketDisconnect
from typing import set
import json

class ConnectionManager:
    def __init__(self):
        self.active_connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active_connections.add(ws)

    def disconnect(self, ws: WebSocket):
        self.active_connections.discard(ws)

    async def broadcast(self, event: str, data: dict):
        message = json.dumps({"event": event, "data": data})
        dead = set()
        for ws in self.active_connections:
            try:
                await ws.send_text(message)
            except:
                dead.add(ws)
        self.active_connections -= dead

manager = ConnectionManager()

# Events broadcast to UI:
# "pnl_update"      - real-time P&L for both paper and live
# "trade_executed"  - new trade placed
# "position_update" - position price change
# "signal_generated"- new strategy signal
# "risk_alert"      - risk limit approaching
# "market_status"   - open/close events
```

---

## REST API Routes

```
Dashboard:
GET  /api/dashboard/summary          - P&L, positions, daily stats
GET  /api/dashboard/paper            - Paper mode dashboard data
GET  /api/dashboard/live             - Live mode dashboard data

Trades:
GET  /api/trades                     - trade history (filterable)
GET  /api/trades/{id}                - single trade detail
GET  /api/trades/paper               - paper trades only
GET  /api/trades/live                - live trades only

Strategies:
GET  /api/strategies                 - all strategies + status
PUT  /api/strategies/{name}/toggle   - enable/disable strategy
PUT  /api/strategies/{name}/config   - update strategy params
GET  /api/strategies/{name}/signals  - recent signals

Settings:
GET  /api/settings                   - all settings
PUT  /api/settings/{key}             - update single setting
PUT  /api/settings/broker/paper      - update paper broker config
PUT  /api/settings/broker/live       - update live broker config
PUT  /api/settings/llm               - update LLM config
POST /api/settings/broker/test       - test broker connection

Goals:
GET  /api/goals                      - goal + milestones
GET  /api/goals/projection           - projection to goal date
GET  /api/goals/milestones           - milestone history
```

---

## Module LLD

### Strategy Execution Flow
```
1. Scheduler triggers scan() every 5 minutes (9:30 - 15:15)
2. Each enabled strategy scans watchlist symbols
3. Signal generated → RiskManager.validate_signal()
4. If approved → OrderManager.execute()
5. Broker.place_order() called (paper or live based on mode)
6. Position stored in DB
7. WebSocket broadcasts "trade_executed" to UI
8. Monitor loop checks stop/target every 1 min
9. Exit triggered → Broker.place_order(SELL)
10. P&L calculated → DB updated → UI updated
```

## Testing Checklist
- [ ] Paper broker fills orders correctly with slippage
- [ ] Paper broker capital deduction is accurate
- [ ] ORB strategy generates correct signals on historical data
- [ ] Risk manager rejects trades exceeding daily loss limit
- [ ] Risk manager sizes positions correctly
- [ ] WebSocket broadcasts to all connected clients
- [ ] Broker factory returns correct broker by mode
- [ ] Paper and live run completely independently
