"""
Abstract broker interface for the algo trading platform.

Every broker adapter (paper, dhan, shoonya, zerodha) must implement BaseBroker.
Models here are plain Pydantic objects so they serialize cleanly to JSON for the
REST API and WebSocket layer.
"""
from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class Exchange(str, enum.Enum):
    """Supported exchange segments."""
    NSE = "NSE"      # NSE Equity
    BSE = "BSE"      # BSE Equity
    NFO = "NFO"      # NSE F&O
    BFO = "BFO"      # BSE F&O
    MCX = "MCX"      # MCX Commodity
    CDS = "CDS"      # Currency Derivatives
    INDEX = "INDEX"  # Index (quotes only)


class ProductType(str, enum.Enum):
    """Order product types."""
    MIS = "MIS"      # Intraday (Margin Intraday Square-off)
    CNC = "CNC"      # Cash and Carry (Delivery)
    NRML = "NRML"    # Normal (F&O overnight)
    BO = "BO"        # Bracket Order
    CO = "CO"        # Cover Order


class OrderSide(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, enum.Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SL_M = "SL-M"


class OrderStatus(str, enum.Enum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class Order(BaseModel):
    order_id: str
    broker_order_id: Optional[str] = None
    symbol: str
    exchange: Exchange = Exchange.NSE  # Phase 10: multi-exchange
    product: ProductType = ProductType.MIS  # Phase 10: product type
    side: OrderSide
    order_type: OrderType
    quantity: int
    price: Optional[float] = None
    trigger_price: Optional[float] = None
    filled_quantity: int = 0
    filled_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message: Optional[str] = None


class Position(BaseModel):
    symbol: str
    exchange: Exchange = Exchange.NSE  # Phase 10
    product: ProductType = ProductType.MIS  # Phase 10
    side: OrderSide
    quantity: int
    entry_price: float
    current_price: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    order_id: str = ""


class BrokerCapabilities(BaseModel):
    name: str
    supports_live: bool = False
    supports_paper: bool = True
    supports_market_orders: bool = True
    supports_limit_orders: bool = True
    supports_sl_orders: bool = True
    supports_streaming: bool = False
    supports_gtt: bool = False
    supports_bracket_orders: bool = False
    supports_amo: bool = False
    supports_holdings: bool = False
    supports_edis: bool = False
    max_orders_per_second: int = 10


class Trade(BaseModel):
    """A single executed trade (fill)."""
    trade_id: str
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    exchange: str = "NSE"


class Holding(BaseModel):
    """A delivery/CNC holding in demat."""
    symbol: str
    isin: str = ""
    quantity: int
    avg_price: float
    current_price: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    t1_quantity: int = 0
    collateral_quantity: int = 0


class FundLimits(BaseModel):
    """Trading account fund details."""
    available_balance: float = 0.0
    used_margin: float = 0.0
    total_balance: float = 0.0
    collateral: float = 0.0
    opening_balance: float = 0.0
    payin: float = 0.0
    span_margin: float = 0.0
    exposure_margin: float = 0.0


class MarginResult(BaseModel):
    """Margin requirement for an order or basket."""
    total_margin: float = 0.0
    span_margin: float = 0.0
    exposure_margin: float = 0.0
    var_margin: float = 0.0
    available_balance: float = 0.0
    sufficient: bool = True
    leverage: Optional[float] = None


class UserProfile(BaseModel):
    """Broker account profile."""
    user_id: str = ""
    user_name: str = ""
    email: str = ""
    broker: str = ""
    exchanges: list[str] = []
    products: list[str] = []


class BracketOrderParams(BaseModel):
    """Parameters for a bracket/super order."""
    symbol: str
    side: OrderSide
    quantity: int
    entry_price: float
    target_price: float
    stop_loss_price: float
    trailing_stop: Optional[float] = None
    order_type: OrderType = OrderType.LIMIT
    product: str = "INTRADAY"


class GTTOrder(BaseModel):
    """Good-Till-Triggered order."""
    gtt_id: str = ""
    symbol: str
    trigger_type: str = "single"  # "single" or "two-leg" (OCO)
    trigger_values: list[float] = []
    orders: list[dict] = []
    status: str = "active"  # active, triggered, cancelled, expired
    created_at: Optional[datetime] = None


class TraderControlStatus(BaseModel):
    """Kill switch and P&L exit status."""
    kill_switch_active: bool = False
    pnl_exit_configured: bool = False
    profit_target: Optional[float] = None
    loss_limit: Optional[float] = None


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------
class BaseBroker(ABC):
    """Every broker adapter must implement these methods."""

    @abstractmethod
    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType = OrderType.MARKET,
        price: float | None = None,
        trigger_price: float | None = None,
    ) -> Order:
        ...

    @abstractmethod
    async def cancel_order(self, order_id: str) -> Order:
        ...

    @abstractmethod
    async def get_order_status(self, order_id: str) -> Order:
        ...

    @abstractmethod
    async def get_positions(self) -> list[Position]:
        ...

    @abstractmethod
    async def get_pnl(self) -> dict:
        """Return {'total_pnl': float, 'realized_pnl': float, 'unrealized_pnl': float}."""
        ...

    @abstractmethod
    async def get_quote(self, symbol: str) -> dict:
        """Return {'symbol': str, 'ltp': float, 'open': float, 'high': float, 'low': float, 'close': float, 'volume': int}."""
        ...

    @abstractmethod
    def get_capabilities(self) -> BrokerCapabilities:
        ...

    # ------------------------------------------------------------------
    # Phase 1 extensions
    # ------------------------------------------------------------------
    @abstractmethod
    async def modify_order(
        self,
        order_id: str,
        quantity: int | None = None,
        price: float | None = None,
        trigger_price: float | None = None,
        order_type: OrderType | None = None,
    ) -> Order:
        """Modify a pending/open order. Only non-None fields are updated."""
        ...

    @abstractmethod
    async def get_order_book(self) -> list[Order]:
        """Return all orders for the current trading day."""
        ...

    @abstractmethod
    async def get_trade_book(self) -> list[Trade]:
        """Return all executed trades for the current trading day."""
        ...

    @abstractmethod
    async def get_holdings(self) -> list[Holding]:
        """Return delivery/CNC holdings from demat."""
        ...

    @abstractmethod
    async def convert_position(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        from_product: str,
        to_product: str,
    ) -> dict:
        """Convert position between product types (e.g. INTRADAY <-> CNC)."""
        ...

    @abstractmethod
    async def exit_all_positions(self) -> dict:
        """Close all open positions and cancel pending orders."""
        ...

    @abstractmethod
    async def get_fund_limits(self) -> FundLimits:
        """Return trading account balance and margin details."""
        ...

    @abstractmethod
    async def calculate_margin(self, orders: list[dict]) -> MarginResult:
        """Calculate margin requirement for one or more orders before placing."""
        ...

    @abstractmethod
    async def get_profile(self) -> UserProfile:
        """Return broker account profile information."""
        ...

    # ------------------------------------------------------------------
    # Phase 5 — Advanced orders (non-abstract, default NotImplementedError)
    # ------------------------------------------------------------------
    async def place_bracket_order(self, params: BracketOrderParams) -> Order:
        """Place a bracket/super order with entry + target + stop-loss."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support bracket orders"
        )

    async def modify_bracket_order(
        self,
        order_id: str,
        target_price: float | None = None,
        stop_loss_price: float | None = None,
        trailing_stop: float | None = None,
    ) -> Order:
        """Modify target/SL legs of a bracket order."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support bracket orders"
        )

    async def place_gtt(
        self,
        symbol: str,
        trigger_type: str,
        trigger_values: list[float],
        orders: list[dict],
    ) -> GTTOrder:
        """Place a GTT/conditional trigger order."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support GTT"
        )

    async def get_gtt_list(self) -> list[GTTOrder]:
        """List all GTT orders."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support GTT"
        )

    async def cancel_gtt(self, gtt_id: str) -> dict:
        """Cancel a GTT order."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support GTT"
        )

    async def place_amo(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderType,
        price: float | None = None,
    ) -> Order:
        """Place an after-market order."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support AMO"
        )

    async def get_kill_switch_status(self) -> TraderControlStatus:
        """Get kill switch and P&L exit status."""
        return TraderControlStatus()

    async def activate_kill_switch(self) -> dict:
        """Activate kill switch — cancel all orders and block new ones."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support kill switch"
        )

    async def set_pnl_exit(self, profit_target: float, loss_limit: float) -> dict:
        """Set automatic P&L-based exit thresholds."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support P&L exit"
        )

    async def clear_pnl_exit(self) -> dict:
        """Clear P&L exit configuration."""
        raise NotImplementedError(
            f"{self.get_capabilities().name} does not support P&L exit"
        )
