"""
Tests for Phase 5 — Advanced Orders (bracket, GTT, AMO, kill switch, P&L exit).

Uses PaperBroker simulation. Run with:
    pytest tests/test_advanced_orders.py -v
"""
from __future__ import annotations

import pytest

from backend.brokers.paper import PaperBroker
from backend.brokers.base import (
    BracketOrderParams,
    OrderSide,
    OrderStatus,
    OrderType,
)


@pytest.fixture
def broker():
    b = PaperBroker(initial_capital=100_000)
    b.set_price("RELIANCE", 2500.0)
    b.set_price("TCS", 3400.0)
    b.set_price("INFY", 1500.0)
    return b


# ===========================================================================
# Bracket Orders
# ===========================================================================
class TestBracketOrders:
    @pytest.mark.asyncio
    async def test_place_bracket_order(self, broker):
        params = BracketOrderParams(
            symbol="RELIANCE", side=OrderSide.BUY, quantity=10,
            entry_price=2500.0, target_price=2550.0,
            stop_loss_price=2450.0,
        )
        order = await broker.place_bracket_order(params)
        assert order.status == OrderStatus.FILLED
        assert order.order_id in broker._bracket_orders
        bo = broker._bracket_orders[order.order_id]
        assert bo["target_price"] == 2550.0
        assert bo["stop_loss_price"] == 2450.0

    @pytest.mark.asyncio
    async def test_modify_bracket_order(self, broker):
        params = BracketOrderParams(
            symbol="RELIANCE", side=OrderSide.BUY, quantity=5,
            entry_price=2500.0, target_price=2550.0,
            stop_loss_price=2450.0,
        )
        order = await broker.place_bracket_order(params)
        modified = await broker.modify_bracket_order(
            order_id=order.order_id,
            target_price=2600.0,
            stop_loss_price=2400.0,
        )
        assert modified.status == OrderStatus.FILLED
        bo = broker._bracket_orders[order.order_id]
        assert bo["target_price"] == 2600.0
        assert bo["stop_loss_price"] == 2400.0

    @pytest.mark.asyncio
    async def test_modify_nonexistent_bracket(self, broker):
        result = await broker.modify_bracket_order(order_id="FAKE-123")
        assert result.status == OrderStatus.REJECTED

    @pytest.mark.asyncio
    async def test_bracket_rejected_with_kill_switch(self, broker):
        await broker.activate_kill_switch()
        params = BracketOrderParams(
            symbol="TCS", side=OrderSide.BUY, quantity=5,
            entry_price=3400.0, target_price=3500.0,
            stop_loss_price=3300.0,
        )
        order = await broker.place_bracket_order(params)
        assert order.status == OrderStatus.REJECTED
        assert "kill switch" in order.message.lower()


# ===========================================================================
# GTT Orders
# ===========================================================================
class TestGTTOrders:
    @pytest.mark.asyncio
    async def test_place_gtt(self, broker):
        gtt = await broker.place_gtt(
            symbol="RELIANCE", trigger_type="single",
            trigger_values=[2600.0],
            orders=[{"side": "BUY", "quantity": 10, "price": 2600.0}],
        )
        assert gtt.gtt_id.startswith("PAPER-GTT-")
        assert gtt.status == "active"
        assert gtt.symbol == "RELIANCE"
        assert gtt.trigger_values == [2600.0]

    @pytest.mark.asyncio
    async def test_get_gtt_list(self, broker):
        await broker.place_gtt("RELIANCE", "single", [2600.0], [{"qty": 10}])
        await broker.place_gtt("TCS", "two-leg", [3500.0, 3300.0], [{"qty": 5}])
        gtts = await broker.get_gtt_list()
        assert len(gtts) == 2
        symbols = {g.symbol for g in gtts}
        assert "RELIANCE" in symbols
        assert "TCS" in symbols

    @pytest.mark.asyncio
    async def test_cancel_gtt(self, broker):
        gtt = await broker.place_gtt("INFY", "single", [1550.0], [{"qty": 20}])
        result = await broker.cancel_gtt(gtt.gtt_id)
        assert result["status"] == "ok"
        # Verify status changed
        gtts = await broker.get_gtt_list()
        cancelled = [g for g in gtts if g.gtt_id == gtt.gtt_id]
        assert cancelled[0].status == "cancelled"

    @pytest.mark.asyncio
    async def test_cancel_nonexistent_gtt(self, broker):
        result = await broker.cancel_gtt("FAKE-GTT-123")
        assert result["status"] == "error"


# ===========================================================================
# AMO
# ===========================================================================
class TestAMO:
    @pytest.mark.asyncio
    async def test_place_amo(self, broker):
        order = await broker.place_amo(
            symbol="RELIANCE", side=OrderSide.BUY,
            quantity=10, order_type=OrderType.LIMIT, price=2500.0,
        )
        assert order.status == OrderStatus.FILLED
        assert "AMO" in order.message

    @pytest.mark.asyncio
    async def test_place_amo_market(self, broker):
        order = await broker.place_amo(
            symbol="TCS", side=OrderSide.BUY,
            quantity=5, order_type=OrderType.MARKET,
        )
        assert order.status == OrderStatus.FILLED


# ===========================================================================
# Kill Switch
# ===========================================================================
class TestKillSwitch:
    @pytest.mark.asyncio
    async def test_initial_status(self, broker):
        status = await broker.get_kill_switch_status()
        assert status.kill_switch_active is False
        assert status.pnl_exit_configured is False

    @pytest.mark.asyncio
    async def test_activate_kill_switch(self, broker):
        # Open a position first
        await broker.place_order("RELIANCE", OrderSide.BUY, 10)
        assert len(broker.positions) == 1

        result = await broker.activate_kill_switch()
        assert result["status"] == "ok"
        assert result["positions_closed"] >= 1

        status = await broker.get_kill_switch_status()
        assert status.kill_switch_active is True

    @pytest.mark.asyncio
    async def test_kill_switch_cancels_pending_orders(self, broker):
        # Create a pending order (by setting status manually since paper auto-fills)
        order = await broker.place_order("RELIANCE", OrderSide.BUY, 5)
        order.status = OrderStatus.PENDING

        await broker.activate_kill_switch()
        assert order.status == OrderStatus.CANCELLED
        assert "kill switch" in order.message.lower()


# ===========================================================================
# P&L Exit
# ===========================================================================
class TestPnlExit:
    @pytest.mark.asyncio
    async def test_set_pnl_exit(self, broker):
        result = await broker.set_pnl_exit(profit_target=5000.0, loss_limit=2000.0)
        assert result["status"] == "ok"
        assert result["profit_target"] == 5000.0
        assert result["loss_limit"] == 2000.0

        status = await broker.get_kill_switch_status()
        assert status.pnl_exit_configured is True
        assert status.profit_target == 5000.0
        assert status.loss_limit == 2000.0

    @pytest.mark.asyncio
    async def test_clear_pnl_exit(self, broker):
        await broker.set_pnl_exit(profit_target=5000.0, loss_limit=2000.0)
        result = await broker.clear_pnl_exit()
        assert result["status"] == "ok"

        status = await broker.get_kill_switch_status()
        assert status.pnl_exit_configured is False
        assert status.profit_target is None


# ===========================================================================
# Capabilities
# ===========================================================================
class TestCapabilities:
    def test_paper_supports_advanced(self, broker):
        caps = broker.get_capabilities()
        assert caps.supports_bracket_orders is True
        assert caps.supports_gtt is True
        assert caps.supports_amo is True

    def test_bracket_params_model(self):
        params = BracketOrderParams(
            symbol="TEST", side=OrderSide.BUY, quantity=10,
            entry_price=100.0, target_price=110.0,
            stop_loss_price=90.0, trailing_stop=5.0,
        )
        assert params.trailing_stop == 5.0
        assert params.product == "INTRADAY"


# ===========================================================================
# API Router Tests
# ===========================================================================
class TestAdvancedOrdersAPI:
    @pytest.fixture
    def client(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("DB_TYPE", "sqlite")
        monkeypatch.setenv("ENABLE_SCHEDULER", "false")
        from fastapi.testclient import TestClient
        from backend.main import app
        return TestClient(app)

    def test_get_kill_switch_status(self, client):
        resp = client.get("/api/advanced-orders/kill-switch")
        assert resp.status_code == 200
        data = resp.json()
        assert "kill_switch_active" in data

    def test_get_gtt_list(self, client):
        resp = client.get("/api/advanced-orders/gtt")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_place_gtt(self, client):
        resp = client.post("/api/advanced-orders/gtt", json={
            "symbol": "RELIANCE",
            "trigger_type": "single",
            "trigger_values": [2600.0],
            "orders": [{"side": "BUY", "quantity": 10, "price": 2600.0}],
        })
        assert resp.status_code == 200
        assert resp.json()["symbol"] == "RELIANCE"

    def test_set_and_clear_pnl_exit(self, client):
        resp = client.post("/api/advanced-orders/pnl-exit", json={
            "profit_target": 5000.0,
            "loss_limit": 2000.0,
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

        resp = client.delete("/api/advanced-orders/pnl-exit")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
