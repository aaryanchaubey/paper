"""
Tests for Phase 1 — Broker Core Extensions.

Tests all 9 new BaseBroker methods using PaperBroker for deterministic behavior.
Also verifies new models (Trade, Holding, FundLimits, MarginResult, UserProfile)
and updated BrokerCapabilities fields.

Run with:
    pytest tests/test_broker_extended.py -v
"""
from __future__ import annotations

import pytest

from backend.brokers.base import (
    BrokerCapabilities,
    FundLimits,
    Holding,
    MarginResult,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    Trade,
    UserProfile,
)
from backend.brokers.paper import PaperBroker


# ===========================================================================
# Fixtures
# ===========================================================================
@pytest.fixture
def broker() -> PaperBroker:
    """Fresh PaperBroker with 100k capital and a seeded price."""
    b = PaperBroker(initial_capital=100_000.0)
    b.set_price("RELIANCE", 2500.0)
    b.set_price("TCS", 3800.0)
    b.set_price("INFY", 1600.0)
    return b


# ===========================================================================
# New Model Tests
# ===========================================================================
class TestNewModels:
    def test_trade_model_fields(self):
        t = Trade(
            trade_id="T1", order_id="O1", symbol="RELIANCE",
            side=OrderSide.BUY, quantity=10, price=2500.0,
        )
        assert t.trade_id == "T1"
        assert t.exchange == "NSE"

    def test_holding_model_fields(self):
        h = Holding(symbol="TCS", quantity=5, avg_price=3700.0, current_price=3800.0)
        assert h.isin == ""
        assert h.t1_quantity == 0
        assert h.collateral_quantity == 0

    def test_fund_limits_defaults(self):
        f = FundLimits()
        assert f.available_balance == 0.0
        assert f.span_margin == 0.0

    def test_margin_result_defaults(self):
        m = MarginResult()
        assert m.sufficient is True
        assert m.leverage is None

    def test_user_profile_defaults(self):
        p = UserProfile()
        assert p.user_id == ""
        assert p.exchanges == []


# ===========================================================================
# BrokerCapabilities New Fields
# ===========================================================================
class TestCapabilities:
    def test_paper_capabilities_new_fields(self, broker: PaperBroker):
        caps = broker.get_capabilities()
        assert caps.supports_gtt is True  # Phase 5: paper simulates GTT
        assert caps.supports_bracket_orders is True  # Phase 5: paper simulates bracket
        assert caps.supports_amo is True  # Phase 5: paper simulates AMO
        assert caps.supports_holdings is False
        assert caps.supports_edis is False

    def test_capabilities_backward_compat(self, broker: PaperBroker):
        caps = broker.get_capabilities()
        assert caps.name == "paper"
        assert caps.supports_paper is True
        assert caps.supports_live is False


# ===========================================================================
# modify_order
# ===========================================================================
class TestModifyOrder:
    @pytest.mark.asyncio
    async def test_modify_quantity_and_price(self, broker: PaperBroker):
        """Modify quantity and price on a pending LIMIT order."""
        # Place a LIMIT order — it gets filled immediately in PaperBroker,
        # so we create a pending order manually for testing
        order = Order(
            order_id="TEST-001", symbol="RELIANCE", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, quantity=10, price=2500.0,
            status=OrderStatus.PENDING,
        )
        broker.orders["TEST-001"] = order

        modified = await broker.modify_order("TEST-001", quantity=20, price=2550.0)
        assert modified.quantity == 20
        assert modified.price == 2550.0

    @pytest.mark.asyncio
    async def test_modify_filled_order_rejected(self, broker: PaperBroker):
        """Cannot modify a filled order."""
        order = await broker.place_order("RELIANCE", OrderSide.BUY, 5)
        assert order.status == OrderStatus.FILLED

        modified = await broker.modify_order(order.order_id, quantity=10)
        assert modified.message == "Cannot modify filled order"
        assert modified.quantity == 5  # unchanged

    @pytest.mark.asyncio
    async def test_modify_nonexistent_order(self, broker: PaperBroker):
        """Modifying non-existent order returns REJECTED."""
        result = await broker.modify_order("FAKE-ORDER")
        assert result.status == OrderStatus.REJECTED
        assert "not found" in result.message.lower()

    @pytest.mark.asyncio
    async def test_modify_order_type(self, broker: PaperBroker):
        order = Order(
            order_id="TEST-002", symbol="TCS", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, quantity=5, price=3800.0,
            status=OrderStatus.PENDING,
        )
        broker.orders["TEST-002"] = order

        modified = await broker.modify_order("TEST-002", order_type=OrderType.MARKET)
        assert modified.order_type == OrderType.MARKET


# ===========================================================================
# get_order_book
# ===========================================================================
class TestGetOrderBook:
    @pytest.mark.asyncio
    async def test_order_book_empty(self, broker: PaperBroker):
        orders = await broker.get_order_book()
        assert orders == []

    @pytest.mark.asyncio
    async def test_order_book_after_trades(self, broker: PaperBroker):
        await broker.place_order("RELIANCE", OrderSide.BUY, 5)
        await broker.place_order("TCS", OrderSide.BUY, 3)
        orders = await broker.get_order_book()
        assert len(orders) == 2
        symbols = {o.symbol for o in orders}
        assert "RELIANCE" in symbols
        assert "TCS" in symbols


# ===========================================================================
# get_trade_book
# ===========================================================================
class TestGetTradeBook:
    @pytest.mark.asyncio
    async def test_trade_book_empty(self, broker: PaperBroker):
        trades = await broker.get_trade_book()
        assert trades == []

    @pytest.mark.asyncio
    async def test_trade_book_after_fill(self, broker: PaperBroker):
        order = await broker.place_order("RELIANCE", OrderSide.BUY, 10)
        trades = await broker.get_trade_book()
        assert len(trades) == 1
        t = trades[0]
        assert isinstance(t, Trade)
        assert t.symbol == "RELIANCE"
        assert t.side == OrderSide.BUY
        assert t.quantity == 10
        assert t.price > 0


# ===========================================================================
# get_holdings
# ===========================================================================
class TestGetHoldings:
    @pytest.mark.asyncio
    async def test_paper_holdings_empty(self, broker: PaperBroker):
        """Paper broker always returns empty holdings (no demat)."""
        holdings = await broker.get_holdings()
        assert holdings == []


# ===========================================================================
# convert_position
# ===========================================================================
class TestConvertPosition:
    @pytest.mark.asyncio
    async def test_convert_position_simulated(self, broker: PaperBroker):
        result = await broker.convert_position(
            symbol="RELIANCE", side=OrderSide.BUY, quantity=10,
            from_product="MIS", to_product="CNC",
        )
        assert result["status"] == "ok"


# ===========================================================================
# exit_all_positions
# ===========================================================================
class TestExitAllPositions:
    @pytest.mark.asyncio
    async def test_exit_all_no_positions(self, broker: PaperBroker):
        result = await broker.exit_all_positions()
        assert result["status"] == "ok"
        assert result["positions_closed"] == 0

    @pytest.mark.asyncio
    async def test_exit_all_closes_positions(self, broker: PaperBroker):
        await broker.place_order("RELIANCE", OrderSide.BUY, 5)
        await broker.place_order("TCS", OrderSide.BUY, 3)
        positions = await broker.get_positions()
        assert len(positions) == 2

        result = await broker.exit_all_positions()
        assert result["positions_closed"] == 2

        positions_after = await broker.get_positions()
        assert len(positions_after) == 0


# ===========================================================================
# get_fund_limits
# ===========================================================================
class TestGetFundLimits:
    @pytest.mark.asyncio
    async def test_fund_limits_initial(self, broker: PaperBroker):
        funds = await broker.get_fund_limits()
        assert isinstance(funds, FundLimits)
        assert funds.available_balance == 100_000.0
        assert funds.opening_balance == 100_000.0

    @pytest.mark.asyncio
    async def test_fund_limits_after_buy(self, broker: PaperBroker):
        await broker.place_order("RELIANCE", OrderSide.BUY, 10)
        funds = await broker.get_fund_limits()
        assert funds.available_balance < 100_000.0
        assert funds.total_balance > 0


# ===========================================================================
# calculate_margin
# ===========================================================================
class TestCalculateMargin:
    @pytest.mark.asyncio
    async def test_margin_sufficient(self, broker: PaperBroker):
        result = await broker.calculate_margin([
            {"symbol": "RELIANCE", "price": 2500, "quantity": 5, "side": "BUY"},
        ])
        assert isinstance(result, MarginResult)
        assert result.sufficient is True
        assert result.total_margin == 12_500.0

    @pytest.mark.asyncio
    async def test_margin_insufficient(self, broker: PaperBroker):
        result = await broker.calculate_margin([
            {"symbol": "RELIANCE", "price": 2500, "quantity": 100, "side": "BUY"},
        ])
        assert result.sufficient is False
        assert result.total_margin == 250_000.0

    @pytest.mark.asyncio
    async def test_margin_multi_order(self, broker: PaperBroker):
        result = await broker.calculate_margin([
            {"symbol": "RELIANCE", "price": 2500, "quantity": 5},
            {"symbol": "TCS", "price": 3800, "quantity": 3},
        ])
        expected = 2500 * 5 + 3800 * 3
        assert result.total_margin == expected


# ===========================================================================
# get_profile
# ===========================================================================
class TestGetProfile:
    @pytest.mark.asyncio
    async def test_paper_profile(self, broker: PaperBroker):
        profile = await broker.get_profile()
        assert isinstance(profile, UserProfile)
        assert profile.user_id == "PAPER"
        assert profile.broker == "paper"
        assert "NSE" in profile.exchanges
