"""
Tests for Phase 9 — Event Bus + Dhan Postback + Event Types.

Run with:
    pytest tests/test_event_bus.py -v
"""
from __future__ import annotations

import pytest

from backend.core.events import EventBus
from backend.events import event_types


# ===========================================================================
# EventBus Tests
# ===========================================================================
class TestEventBus:
    @pytest.mark.asyncio
    async def test_subscribe_and_publish(self):
        bus = EventBus()
        received = []

        async def handler(data):
            received.append(data)

        bus.subscribe("test.event", handler)
        await bus.publish("test.event", {"key": "value"})
        assert len(received) == 1
        assert received[0]["key"] == "value"

    @pytest.mark.asyncio
    async def test_publish_no_subscribers_silent(self):
        bus = EventBus()
        # Should not raise
        await bus.publish("nonexistent.event", {"data": 1})

    @pytest.mark.asyncio
    async def test_subscriber_error_doesnt_crash_publisher(self):
        bus = EventBus()
        results = []

        async def bad_handler(data):
            raise ValueError("Intentional error")

        async def good_handler(data):
            results.append(data)

        bus.subscribe("test", bad_handler)
        bus.subscribe("test", good_handler)

        # bad_handler raises but good_handler should still run
        await bus.publish("test", {"value": 42})
        assert len(results) == 1
        assert results[0]["value"] == 42

    @pytest.mark.asyncio
    async def test_unsubscribe_removes_handler(self):
        bus = EventBus()
        received = []

        async def handler(data):
            received.append(data)

        bus.subscribe("test", handler)
        await bus.publish("test", {"x": 1})
        assert len(received) == 1

        bus.unsubscribe("test", handler)
        await bus.publish("test", {"x": 2})
        assert len(received) == 1  # no new messages

    @pytest.mark.asyncio
    async def test_multiple_subscribers_all_called(self):
        bus = EventBus()
        a_results = []
        b_results = []

        async def handler_a(data):
            a_results.append(data)

        async def handler_b(data):
            b_results.append(data)

        bus.subscribe("multi", handler_a)
        bus.subscribe("multi", handler_b)
        await bus.publish("multi", {"value": 99})

        assert len(a_results) == 1
        assert len(b_results) == 1

    @pytest.mark.asyncio
    async def test_subscriber_count(self):
        bus = EventBus()

        async def h1(d): pass
        async def h2(d): pass

        bus.subscribe("order.filled", h1)
        bus.subscribe("order.filled", h2)
        bus.subscribe("risk.alert", h1)

        counts = bus.subscriber_count
        assert counts["order.filled"] == 2
        assert counts["risk.alert"] == 1


# ===========================================================================
# Event Types Tests
# ===========================================================================
class TestEventTypes:
    def test_order_event_constants(self):
        assert event_types.ORDER_FILLED == "order.filled"
        assert event_types.ORDER_REJECTED == "order.rejected"
        assert event_types.ORDER_CANCELLED == "order.cancelled"
        assert event_types.ORDER_PLACED == "order.placed"

    def test_risk_event_constants(self):
        assert event_types.RISK_ALERT == "risk.alert"
        assert event_types.RISK_CIRCUIT_BREAKER == "risk.circuit_breaker"

    def test_market_event_constants(self):
        assert event_types.MARKET_OPEN == "market.open"
        assert event_types.MARKET_CLOSE == "market.close"

    def test_system_event_constants(self):
        assert event_types.BROKER_DISCONNECTED == "broker.disconnected"
        assert event_types.SYSTEM_ERROR == "system.error"


# ===========================================================================
# Dhan Postback Webhook Tests
# ===========================================================================
class TestDhanPostback:
    @pytest.fixture
    def client(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("DB_TYPE", "sqlite")
        monkeypatch.setenv("ENABLE_SCHEDULER", "false")
        from fastapi.testclient import TestClient
        from backend.main import app
        return TestClient(app)

    def test_valid_postback_returns_ok(self, client):
        resp = client.post("/api/webhooks/dhan/order-update", json={
            "dhanClientId": "123",
            "orderId": "ORD-456",
            "orderStatus": "TRADED",
            "transactionType": "BUY",
            "tradedQuantity": 10,
            "tradedPrice": 2500.50,
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_traded_status_accepted(self, client):
        resp = client.post("/api/webhooks/dhan/order-update", json={
            "orderId": "ORD-789",
            "orderStatus": "TRADED",
        })
        assert resp.status_code == 200

    def test_rejected_status_accepted(self, client):
        resp = client.post("/api/webhooks/dhan/order-update", json={
            "orderId": "ORD-ABC",
            "orderStatus": "REJECTED",
        })
        assert resp.status_code == 200

    def test_unknown_status_still_ok(self, client):
        resp = client.post("/api/webhooks/dhan/order-update", json={
            "orderId": "ORD-DEF",
            "orderStatus": "UNKNOWN_STATUS",
        })
        assert resp.status_code == 200

    def test_invalid_json_returns_400(self, client):
        resp = client.post(
            "/api/webhooks/dhan/order-update",
            content="not valid json",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 400


# ===========================================================================
# Event Bus Singleton
# ===========================================================================
class TestEventBusSingleton:
    def test_core_event_bus_is_singleton(self):
        from backend.core.events import event_bus as bus1
        from backend.core.events import event_bus as bus2
        assert bus1 is bus2
