"""
Tests for Phase 7 — LLM Decision Engine.

Tests non-LLM components directly (DataSummarizer, TradeReviewer formatting,
SignalResolver single-signal passthrough). LLM-dependent tests mock the analyst.

Run with:
    pytest tests/test_intelligence_engine.py -v
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest


# ===========================================================================
# DataSummarizer Tests
# ===========================================================================
class TestDataSummarizer:
    def test_summarize_symbol_no_data(self):
        from backend.intelligence.data_summarizer import DataSummarizer

        s = DataSummarizer()
        result = s.summarize_symbol("RELIANCE", None, {"price": 2500, "change_pct": 1.2})
        assert "RELIANCE" in result
        assert "No data" in result

    def test_summarize_symbol_with_quote(self):
        from backend.intelligence.data_summarizer import DataSummarizer

        s = DataSummarizer()
        result = s.summarize_symbol("TCS", None, {"price": 3400, "change_pct": -0.5})
        assert "TCS" in result

    def test_summarize_symbol_with_dataframe(self):
        from backend.intelligence.data_summarizer import DataSummarizer

        try:
            import pandas as pd
        except ImportError:
            pytest.skip("pandas not available")

        df = pd.DataFrame({
            "Close": [2500],
            "RSI_14": [65.0],
            "SMA_200": [2400.0],
            "ATR_14": [45.0],
            "Volume_Ratio": [1.5],
        })
        s = DataSummarizer()
        result = s.summarize_symbol(
            "RELIANCE", df, {"price": 2500, "change_pct": 1.2}
        )
        assert "RELIANCE" in result
        assert "RSI 65" in result
        assert "above SMA200" in result
        assert "vol 1.5x" in result
        assert "ATR" in result

    def test_summarize_symbol_oversold(self):
        try:
            import pandas as pd
        except ImportError:
            pytest.skip("pandas not available")

        from backend.intelligence.data_summarizer import DataSummarizer

        df = pd.DataFrame({"Close": [100], "RSI_14": [25.0]})
        s = DataSummarizer()
        result = s.summarize_symbol("TEST", df, {"price": 100, "change_pct": 0})
        assert "oversold" in result

    def test_summarize_portfolio_empty(self):
        from backend.intelligence.data_summarizer import DataSummarizer

        s = DataSummarizer()
        assert s.summarize_portfolio([]) == "No open positions"

    def test_summarize_portfolio_with_positions(self):
        from backend.intelligence.data_summarizer import DataSummarizer

        s = DataSummarizer()
        positions = [
            {"pnl": 500},
            {"pnl": -200},
            {"pnl": 300},
        ]
        result = s.summarize_portfolio(positions)
        assert "3 positions" in result
        assert "2 winning" in result
        assert "+600" in result


# ===========================================================================
# TradeReviewer Tests
# ===========================================================================
class TestTradeReviewer:
    def test_format_trades(self):
        from backend.intelligence.trade_reviewer import TradeReviewer

        trades = [
            {
                "symbol": "RELIANCE",
                "side": "BUY",
                "quantity": 10,
                "entry_price": 2500,
                "exit_price": 2550,
                "pnl": 500,
                "strategy": "ORB",
            },
            {
                "symbol": "TCS",
                "side": "SELL",
                "quantity": 5,
                "entry_price": 3400,
                "exit_price": 3350,
                "pnl": 250,
                "strategy": "Momentum",
            },
        ]
        result = TradeReviewer._format_trades(trades)
        assert "RELIANCE BUY 10@2500" in result
        assert "TCS SELL 5@3400" in result
        assert "PnL:500" in result

    @pytest.mark.asyncio
    async def test_review_empty_trades(self):
        from backend.intelligence.trade_reviewer import TradeReviewer

        reviewer = TradeReviewer()
        result = await reviewer.review_recent_trades([])
        assert result is None


# ===========================================================================
# SignalResolver Tests
# ===========================================================================
class TestSignalResolver:
    @pytest.mark.asyncio
    async def test_resolve_single_signal_no_llm(self):
        from backend.intelligence.signal_resolver import SignalResolver

        resolver = SignalResolver()
        signals = [{"name": "RSI_Oversold", "direction": "buy", "strength": 0.8}]
        result = await resolver.resolve("RELIANCE", 2500.0, signals)
        assert result is not None
        assert result["primary_signal"] == "RSI_Oversold"
        assert result["direction"] == "buy"
        assert result["confidence"] == 0.8
        assert "no conflict" in result["rationale"].lower()

    @pytest.mark.asyncio
    async def test_resolve_empty_signals(self):
        from backend.intelligence.signal_resolver import SignalResolver

        resolver = SignalResolver()
        result = await resolver.resolve("TEST", 100.0, [])
        assert result is None


# ===========================================================================
# StrategyAdvisor Tests (mocked LLM)
# ===========================================================================
class TestStrategyAdvisor:
    @pytest.mark.asyncio
    async def test_recommend_with_mock_llm(self):
        from backend.intelligence.strategy_advisor import StrategyAdvisor

        mock_response = '{"strategy": "ORB", "confidence": 0.8, "rationale": "Test", "entry_criteria": "Open range breakout", "position_size_pct": 5, "risk_level": "medium"}'

        advisor = StrategyAdvisor()
        with patch.object(advisor._analyst, "can_call", new_callable=AsyncMock, return_value=True), \
             patch.object(advisor._analyst, "_call_llm", new_callable=AsyncMock, return_value=mock_response):
            result = await advisor.recommend(
                regime="bullish", vix=15.0, trend="uptrend",
                portfolio_summary="100% cash",
            )
            assert result is not None
            assert result["strategy"] == "ORB"
            assert result["confidence"] == 0.8

    @pytest.mark.asyncio
    async def test_recommend_budget_exhausted(self):
        from backend.intelligence.strategy_advisor import StrategyAdvisor

        advisor = StrategyAdvisor()
        with patch.object(advisor._analyst, "can_call", new_callable=AsyncMock, return_value=False):
            result = await advisor.recommend(
                regime="bearish", vix=25.0, trend="downtrend",
                portfolio_summary="80% equity",
            )
            assert result is None


# ===========================================================================
# RiskNarrator Tests (mocked LLM)
# ===========================================================================
class TestRiskNarrator:
    @pytest.mark.asyncio
    async def test_generate_report_with_mock(self):
        from backend.intelligence.risk_narrator import RiskNarrator

        mock_response = '{"summary": "Portfolio is stable.", "risk_level": "low", "action_needed": false, "action": ""}'

        narrator = RiskNarrator()
        with patch.object(narrator._analyst, "can_call", new_callable=AsyncMock, return_value=True), \
             patch.object(narrator._analyst, "_call_llm", new_callable=AsyncMock, return_value=mock_response):
            result = await narrator.generate_daily_report({
                "capital": 100000, "positions_count": 3,
                "day_pnl": 500, "max_dd": 2.5,
            })
            assert result is not None
            assert result["risk_level"] == "low"


# ===========================================================================
# API Router Tests
# ===========================================================================
class TestIntelligenceAPI:
    @pytest.fixture
    def client(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("DB_TYPE", "sqlite")
        monkeypatch.setenv("ENABLE_SCHEDULER", "false")
        from fastapi.testclient import TestClient
        from backend.main import app
        return TestClient(app)

    def test_summarize_data(self, client):
        resp = client.post("/api/intelligence/summarize-data", json={
            "symbol": "RELIANCE",
            "price": 2500.0,
            "change_pct": 1.5,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["symbol"] == "RELIANCE"
        assert "summary" in data

    def test_get_budget(self, client):
        resp = client.get("/api/intelligence/budget")
        assert resp.status_code == 200
        data = resp.json()
        assert "calls_used" in data
        assert "calls_remaining" in data

    def test_resolve_single_signal(self, client):
        resp = client.post("/api/intelligence/resolve-signals", json={
            "symbol": "RELIANCE",
            "price": 2500.0,
            "signals": [
                {"name": "RSI_Oversold", "direction": "buy", "strength": 0.7},
            ],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["symbol"] == "RELIANCE"
        assert data["primary_signal"] == "RSI_Oversold"
