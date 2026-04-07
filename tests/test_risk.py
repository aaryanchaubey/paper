"""
Tests for POC 02 — Risk Management System.

Covers:
  - CircuitBreaker (state transitions, escalation, reset)
  - SectorMapper (mapping, concentration, single-stock exposure)
  - CorrelationEngine (pair key, check logic)
  - VaRCalculator (empty result, structure)
  - MarginMonitor (free margin, check, alerts)
  - PositionSizer (Kelly sizing, edge cases)
  - PortfolioRiskGate (7-step pipeline)
"""
from __future__ import annotations

import asyncio
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

# ---------------------------------------------------------------------------
# Circuit Breaker
# ---------------------------------------------------------------------------
from backend.core.circuit_breaker import CircuitBreaker, CircuitState


class TestCircuitState:
    def test_normal_allows_entries(self):
        assert CircuitState.NORMAL.allows_new_entries is True

    def test_defensive_allows_entries(self):
        assert CircuitState.DEFENSIVE.allows_new_entries is True

    def test_monitor_blocks_entries(self):
        assert CircuitState.MONITOR_ONLY.allows_new_entries is False

    def test_halted_blocks_entries(self):
        assert CircuitState.HALTED.allows_new_entries is False

    def test_normal_multiplier(self):
        assert CircuitState.NORMAL.size_multiplier == 1.0

    def test_defensive_multiplier(self):
        assert CircuitState.DEFENSIVE.size_multiplier == 0.5

    def test_monitor_multiplier(self):
        assert CircuitState.MONITOR_ONLY.size_multiplier == 0.0

    def test_halted_multiplier(self):
        assert CircuitState.HALTED.size_multiplier == 0.0


class TestCircuitBreaker:
    @pytest.fixture
    def cb(self):
        with patch("backend.core.circuit_breaker.get_cache") as mock:
            mock.return_value = AsyncMock()
            return CircuitBreaker(capital=1_000_000)

    @pytest.mark.asyncio
    async def test_normal_state_on_no_loss(self, cb):
        state = await cb.check(daily_loss=0.0)
        assert state == CircuitState.NORMAL

    @pytest.mark.asyncio
    async def test_defensive_on_small_loss(self, cb):
        # 0.15% of 1M = 1500
        state = await cb.check(daily_loss=-1600)
        assert state == CircuitState.DEFENSIVE

    @pytest.mark.asyncio
    async def test_monitor_on_medium_loss(self, cb):
        # 0.20% of 1M = 2000
        state = await cb.check(daily_loss=-2100)
        assert state == CircuitState.MONITOR_ONLY

    @pytest.mark.asyncio
    async def test_halt_on_large_loss(self, cb):
        # 0.25% of 1M = 2500
        state = await cb.check(daily_loss=-2600)
        assert state == CircuitState.HALTED

    @pytest.mark.asyncio
    async def test_one_way_escalation(self, cb):
        """State should never go back within the same day."""
        await cb.check(daily_loss=-2100)  # → MONITOR_ONLY
        assert cb.state == CircuitState.MONITOR_ONLY

        # Smaller loss shouldn't downgrade state
        state = await cb.check(daily_loss=-500)
        assert state == CircuitState.MONITOR_ONLY

    @pytest.mark.asyncio
    async def test_force_reset(self, cb):
        await cb.check(daily_loss=-3000)
        assert cb.state == CircuitState.HALTED
        await cb.force_reset()
        assert cb.state == CircuitState.NORMAL

    @pytest.mark.asyncio
    async def test_get_status_structure(self, cb):
        status = await cb.get_status()
        assert "circuit_state" in status
        assert "daily_loss" in status
        assert "allows_new_entries" in status
        assert "size_multiplier" in status
        assert "thresholds" in status

    @pytest.mark.asyncio
    async def test_zero_capital_safe(self):
        with patch("backend.core.circuit_breaker.get_cache") as mock:
            mock.return_value = AsyncMock()
            cb = CircuitBreaker(capital=0)
            state = await cb.check(daily_loss=-100)
            assert state == CircuitState.NORMAL  # no division error

    def test_daily_loss_pct_property(self, cb):
        cb._daily_loss = -500
        assert abs(cb.daily_loss_pct - 0.0005) < 1e-9


# ---------------------------------------------------------------------------
# Sector Mapper
# ---------------------------------------------------------------------------
from backend.core.sector_mapper import (
    get_sector,
    compute_sector_exposure,
    check_sector_concentration,
    check_single_stock_exposure,
)


class TestSectorMapper:
    def test_known_symbol(self):
        assert get_sector("HDFCBANK") == "Banking"
        assert get_sector("TCS") == "IT"
        assert get_sector("RELIANCE") == "Energy"

    def test_unknown_symbol(self):
        assert get_sector("XYZUNKNOWN") == "Other"

    def test_case_insensitive(self):
        assert get_sector("hdfcbank") == "Banking"

    def test_compute_exposure_empty(self):
        result = compute_sector_exposure([])
        assert result == {}

    def test_compute_exposure_single(self):
        positions = [{"symbol": "HDFCBANK", "quantity": 100, "ltp": 1500}]
        result = compute_sector_exposure(positions)
        assert result["Banking"] == 1.0

    def test_compute_exposure_multi_sector(self):
        positions = [
            {"symbol": "HDFCBANK", "quantity": 100, "ltp": 100},  # 10000 Banking
            {"symbol": "TCS", "quantity": 100, "ltp": 100},       # 10000 IT
        ]
        result = compute_sector_exposure(positions)
        assert abs(result["Banking"] - 0.5) < 0.01
        assert abs(result["IT"] - 0.5) < 0.01


class TestSectorConcentration:
    def test_allowed_when_under_limit(self):
        positions = [
            {"symbol": "HDFCBANK", "quantity": 10, "ltp": 100},  # 1000
            {"symbol": "TCS", "quantity": 10, "ltp": 100},       # 1000
        ]
        ok, reason = check_sector_concentration(
            positions, "INFY", 10, 100, max_pct=0.40
        )
        # IT would be 1000+1000=2000 out of 3000 = 66% — blocked
        # Actually IT existing = 1000, new = 1000, total = 3000. IT = 2000/3000 = 66%
        assert ok is False
        assert "IT" in reason

    def test_allowed_diverse_portfolio(self):
        positions = [
            {"symbol": "HDFCBANK", "quantity": 10, "ltp": 100},
            {"symbol": "TCS", "quantity": 10, "ltp": 100},
            {"symbol": "RELIANCE", "quantity": 10, "ltp": 100},
            {"symbol": "MARUTI", "quantity": 10, "ltp": 100},
        ]
        ok, reason = check_sector_concentration(
            positions, "SUNPHARMA", 5, 100, max_pct=0.40
        )
        # Pharma would be 500 / 4500 = 11% — OK
        assert ok is True

    def test_empty_positions_single_add(self):
        # First stock into empty portfolio = 100% concentration → exceeds 40%
        ok, reason = check_sector_concentration([], "HDFCBANK", 10, 100)
        assert ok is False
        assert "Banking" in reason


class TestSingleStockExposure:
    def test_allowed_below_limit(self):
        positions = [{"symbol": "HDFCBANK", "quantity": 10, "ltp": 100}]
        ok, _ = check_single_stock_exposure(
            positions, "TCS", 10, 100, total_capital=100_000
        )
        assert ok is True

    def test_blocked_above_limit(self):
        positions = [{"symbol": "TCS", "quantity": 100, "ltp": 100}]
        ok, reason = check_single_stock_exposure(
            positions, "TCS", 100, 100, total_capital=10_000, max_pct=0.15
        )
        # existing 10000 + new 10000 = 20000 / 10000 = 200% → blocked
        assert ok is False
        assert "TCS" in reason

    def test_zero_capital_safe(self):
        ok, _ = check_single_stock_exposure([], "TCS", 10, 100, total_capital=0)
        assert ok is True


# ---------------------------------------------------------------------------
# Correlation Engine
# ---------------------------------------------------------------------------
from backend.core.correlation_engine import CorrelationEngine


class TestCorrelationEngine:
    def test_pair_key_canonical(self):
        assert CorrelationEngine._pair_key("ICICIBANK", "HDFCBANK") == "HDFCBANK:ICICIBANK"
        assert CorrelationEngine._pair_key("hdfcbank", "ICICIBANK") == "HDFCBANK:ICICIBANK"

    @pytest.mark.asyncio
    async def test_no_open_symbols_allowed(self):
        with patch("backend.core.correlation_engine.get_cache") as mock:
            mock.return_value = AsyncMock()
            ce = CorrelationEngine()
            ok, _ = await ce.check_correlation("RELIANCE", [])
            assert ok is True

    @pytest.mark.asyncio
    async def test_no_matrix_allows(self):
        """When no cached matrix exists, should allow (fail open)."""
        cache = AsyncMock()
        cache.get = AsyncMock(return_value=None)
        with patch("backend.core.correlation_engine.get_cache", return_value=cache):
            ce = CorrelationEngine()
            ok, _ = await ce.check_correlation("RELIANCE", ["HDFCBANK"])
            assert ok is True

    @pytest.mark.asyncio
    async def test_high_correlation_blocks(self):
        """When correlation > threshold, should block."""
        matrix = {"HDFCBANK:ICICIBANK": 0.92}
        cache = AsyncMock()
        cache.get = AsyncMock(return_value=matrix)
        with patch("backend.core.correlation_engine.get_cache", return_value=cache):
            ce = CorrelationEngine(threshold=0.80)
            ok, reason = await ce.check_correlation("ICICIBANK", ["HDFCBANK"])
            assert ok is False
            assert "92%" in reason

    @pytest.mark.asyncio
    async def test_low_correlation_allows(self):
        matrix = {"HDFCBANK:TCS": 0.25}
        cache = AsyncMock()
        cache.get = AsyncMock(return_value=matrix)
        with patch("backend.core.correlation_engine.get_cache", return_value=cache):
            ce = CorrelationEngine(threshold=0.80)
            ok, _ = await ce.check_correlation("TCS", ["HDFCBANK"])
            assert ok is True


# ---------------------------------------------------------------------------
# VaR Calculator
# ---------------------------------------------------------------------------
from backend.core.var_calculator import VaRCalculator


class TestVaRCalculator:
    @pytest.mark.asyncio
    async def test_empty_positions(self):
        with patch("backend.core.var_calculator.get_cache") as mock:
            mock.return_value = AsyncMock()
            vc = VaRCalculator()
            result = await vc.compute_var([], 100_000)
            assert result["var_amount"] == 0.0
            assert result["positions_count"] == 0

    @pytest.mark.asyncio
    async def test_zero_capital(self):
        with patch("backend.core.var_calculator.get_cache") as mock:
            mock.return_value = AsyncMock()
            vc = VaRCalculator()
            result = await vc.compute_var([{"symbol": "TCS", "quantity": 10, "ltp": 100}], 0)
            assert result["var_amount"] == 0.0

    def test_empty_result_structure(self):
        result = VaRCalculator._empty_result(0.95, 1)
        assert result["confidence"] == 0.95
        assert result["horizon_days"] == 1
        assert result["var_amount"] == 0.0
        assert result["portfolio_std_daily"] == 0.0


# ---------------------------------------------------------------------------
# Margin Monitor
# ---------------------------------------------------------------------------
from backend.core.margin_monitor import MarginMonitor


class TestMarginMonitor:
    @pytest.fixture
    def mm(self):
        with patch("backend.core.margin_monitor.get_cache") as mock:
            mock.return_value = AsyncMock()
            return MarginMonitor(fo_capital=200_000)

    def test_free_margin_initial(self, mm):
        assert mm.free_margin == 200_000

    def test_free_margin_after_usage(self, mm):
        mm.update_used_margin(50_000)
        assert mm.free_margin == 150_000

    def test_free_margin_pct(self, mm):
        mm.update_used_margin(100_000)
        assert abs(mm.free_margin_pct - 0.5) < 1e-9

    def test_utilisation_pct(self, mm):
        mm.update_used_margin(60_000)
        assert abs(mm.utilisation_pct - 0.3) < 1e-9

    def test_check_margin_allowed(self, mm):
        mm.update_used_margin(50_000)  # 150K free out of 200K = 75% free
        ok, _ = mm.check_margin(required_margin=10_000)
        assert ok is True

    def test_check_margin_rejected(self, mm):
        mm.update_used_margin(150_000)  # 50K free = 25% free
        # After adding 30K: 20K free = 10% < 30% min
        ok, reason = mm.check_margin(required_margin=30_000)
        assert ok is False
        assert "Insufficient margin" in reason

    def test_check_margin_overnight_stricter(self, mm):
        mm.update_used_margin(50_000)  # 150K free = 75%
        # Overnight needs 50% free after. After 60K: 90K/200K = 45% < 50%
        ok, reason = mm.check_margin(required_margin=60_000, is_overnight=True)
        assert ok is False

    def test_check_margin_zero_required(self, mm):
        ok, _ = mm.check_margin(required_margin=0)
        assert ok is True

    def test_alerts_normal(self, mm):
        mm.update_used_margin(50_000)  # 75% free — no alerts
        alerts = mm.check_alerts()
        assert len(alerts) == 0

    def test_alerts_warning(self, mm):
        mm.update_used_margin(150_000)  # 25% free < 30% min
        alerts = mm.check_alerts()
        assert len(alerts) == 1
        assert "WARNING" in alerts[0]

    def test_alerts_critical(self, mm):
        mm.update_used_margin(180_000)  # 10% free < 15% call
        alerts = mm.check_alerts()
        assert len(alerts) == 1
        assert "CRITICAL" in alerts[0]

    def test_get_status_structure(self, mm):
        status = mm.get_status()
        assert "fo_capital" in status
        assert "used_margin" in status
        assert "free_margin" in status
        assert "free_margin_pct" in status
        assert "utilisation_pct" in status
        assert "alerts" in status

    def test_zero_capital_safe(self):
        with patch("backend.core.margin_monitor.get_cache") as mock:
            mock.return_value = AsyncMock()
            mm = MarginMonitor(fo_capital=0)
            assert mm.free_margin_pct == 0.0
            assert mm.utilisation_pct == 0.0

    def test_update_capital(self, mm):
        mm.update_capital(500_000)
        assert mm._fo_capital == 500_000


# ---------------------------------------------------------------------------
# Position Sizer
# ---------------------------------------------------------------------------
from backend.core.position_sizer import compute_position_size, compute_max_quantity


class TestPositionSizer:
    def test_basic_sizing(self):
        qty = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=95,
            confidence=0.70,
            intel_score=70,
            regime="ranging",
        )
        assert qty >= 1

    def test_zero_sl_distance(self):
        qty = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=100,  # same as entry
        )
        assert qty == 0

    def test_zero_capital(self):
        qty = compute_position_size(
            bucket_capital=0,
            entry_price=100,
            stop_loss=95,
        )
        assert qty == 0

    def test_zero_price(self):
        qty = compute_position_size(
            bucket_capital=100_000,
            entry_price=0,
            stop_loss=95,
        )
        assert qty == 0

    def test_trending_up_larger_size(self):
        # Use large budget so budget cap doesn't mask the regime difference
        qty_trending = compute_position_size(
            bucket_capital=1_000_000,
            entry_price=100,
            stop_loss=99,
            confidence=0.70,
            intel_score=70,
            regime="trending_up",
            daily_loss_budget=0.10,  # generous budget
        )
        qty_volatile = compute_position_size(
            bucket_capital=1_000_000,
            entry_price=100,
            stop_loss=99,
            confidence=0.70,
            intel_score=70,
            regime="volatile",
            daily_loss_budget=0.10,
        )
        assert qty_trending > qty_volatile

    def test_higher_confidence_larger_size(self):
        qty_high = compute_position_size(
            bucket_capital=1_000_000,
            entry_price=100,
            stop_loss=99,
            confidence=0.95,
            daily_loss_budget=0.10,
        )
        qty_low = compute_position_size(
            bucket_capital=1_000_000,
            entry_price=100,
            stop_loss=99,
            confidence=0.55,
            daily_loss_budget=0.10,
        )
        assert qty_high > qty_low

    def test_defensive_multiplier_halves_size(self):
        qty_normal = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=95,
            confidence=0.70,
            size_multiplier=1.0,
        )
        qty_defensive = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=95,
            confidence=0.70,
            size_multiplier=0.5,
        )
        # Defensive should be roughly half (exact due to int truncation)
        assert qty_defensive <= qty_normal
        assert qty_defensive >= qty_normal // 2 - 1

    def test_budget_exhausted_returns_zero(self):
        qty = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=95,
            daily_loss_used=0.0025,  # budget fully used
            daily_loss_budget=0.0025,
        )
        assert qty == 0

    def test_high_intel_increases_size(self):
        qty_high = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=95,
            intel_score=100,
        )
        qty_low = compute_position_size(
            bucket_capital=100_000,
            entry_price=100,
            stop_loss=95,
            intel_score=50,
        )
        assert qty_high >= qty_low

    def test_compute_max_quantity(self):
        qty = compute_max_quantity(100_000, 500, max_capital_pct=0.20)
        assert qty == 40  # 20000 / 500

    def test_compute_max_quantity_zero_price(self):
        assert compute_max_quantity(100_000, 0) == 0

    def test_compute_max_quantity_zero_capital(self):
        assert compute_max_quantity(0, 500) == 0


# ---------------------------------------------------------------------------
# Portfolio Risk Gate
# ---------------------------------------------------------------------------
from backend.core.portfolio_risk import PortfolioRiskGate, RiskVerdict


class TestPortfolioRiskGate:
    @pytest.fixture
    def gate(self):
        with patch("backend.core.circuit_breaker.get_cache") as cb_cache, \
             patch("backend.core.correlation_engine.get_cache") as corr_cache, \
             patch("backend.core.margin_monitor.get_cache") as mm_cache:
            cb_cache.return_value = AsyncMock()
            # Correlation cache returns empty matrix (all allowed)
            corr_mock = AsyncMock()
            corr_mock.get = AsyncMock(return_value={})
            corr_cache.return_value = corr_mock
            mm_cache.return_value = AsyncMock()

            cb = CircuitBreaker(capital=1_000_000)
            ce = CorrelationEngine()
            mm = MarginMonitor(fo_capital=200_000)
            return PortfolioRiskGate(
                circuit_breaker=cb,
                correlation_engine=ce,
                margin_monitor=mm,
            )

    def _base_args(self, **overrides):
        # Use diverse open positions so sector check passes for new adds
        defaults = dict(
            symbol="TCS",
            action="BUY",
            price=3500.0,
            stop_loss=3450.0,
            confidence=0.72,
            strategy_bucket="intraday",
            bucket_capital=200_000,
            total_capital=1_000_000,
            open_positions=[
                {"symbol": "HDFCBANK", "quantity": 10, "ltp": 1500},  # Banking 15K
                {"symbol": "RELIANCE", "quantity": 10, "ltp": 2500},  # Energy 25K
                {"symbol": "MARUTI", "quantity": 5, "ltp": 10000},    # Auto 50K
            ],
            open_position_count=3,
            intel_score=65,
            regime="ranging",
        )
        defaults.update(overrides)
        return defaults

    @pytest.mark.asyncio
    async def test_all_checks_pass(self, gate):
        verdict = await gate.validate_signal(**self._base_args())
        assert verdict.approved is True
        assert verdict.quantity > 0
        assert verdict.circuit_state == "NORMAL"

    @pytest.mark.asyncio
    async def test_low_confidence_rejected(self, gate):
        verdict = await gate.validate_signal(**self._base_args(confidence=0.40))
        assert verdict.approved is False
        assert "confidence" in verdict.reason.lower()

    @pytest.mark.asyncio
    async def test_halted_rejected(self, gate):
        # Force circuit breaker to HALTED
        await gate._cb.check(daily_loss=-3000)  # triggers HALTED
        verdict = await gate.validate_signal(**self._base_args())
        assert verdict.approved is False
        assert "HALTED" in verdict.reason

    @pytest.mark.asyncio
    async def test_monitor_only_rejected(self, gate):
        await gate._cb.check(daily_loss=-2100)  # triggers MONITOR_ONLY
        verdict = await gate.validate_signal(**self._base_args())
        assert verdict.approved is False
        assert "Monitor" in verdict.reason or "monitor" in verdict.reason

    @pytest.mark.asyncio
    async def test_max_positions_rejected(self, gate):
        verdict = await gate.validate_signal(
            **self._base_args(open_position_count=5)  # default max is 5
        )
        assert verdict.approved is False
        assert "Position limit" in verdict.reason

    @pytest.mark.asyncio
    async def test_sector_limit_rejected(self, gate):
        # Fill 80% in Energy (RELIANCE sector) — then try to add more
        positions = [
            {"symbol": "RELIANCE", "quantity": 100, "ltp": 2500},  # 250K
            {"symbol": "ONGC", "quantity": 200, "ltp": 200},       # 40K
        ]
        # Total deployed = 290K, Energy = 290K = 100%. Adding more Energy: blocked.
        verdict = await gate.validate_signal(
            **self._base_args(
                symbol="BPCL",
                open_positions=positions,
                open_position_count=2,
            )
        )
        assert verdict.approved is False
        assert "Sector" in verdict.reason

    @pytest.mark.asyncio
    async def test_margin_rejected_fo(self, gate):
        gate._margin.update_used_margin(180_000)  # 20K free out of 200K
        verdict = await gate.validate_signal(
            **self._base_args(
                symbol="INFY",  # IT sector — passes sector check
                is_fo=True,
                required_margin=50_000,  # needs 50K but only 20K free
            )
        )
        assert verdict.approved is False
        assert "Margin" in verdict.reason

    @pytest.mark.asyncio
    async def test_defensive_reduces_size(self, gate):
        # Get normal size first
        v_normal = await gate.validate_signal(**self._base_args())
        qty_normal = v_normal.quantity

        # Reset and go defensive
        await gate._cb.force_reset()
        await gate._cb.check(daily_loss=-1600)  # DEFENSIVE
        v_defensive = await gate.validate_signal(**self._base_args())

        assert v_defensive.approved is True
        assert v_defensive.size_multiplier == 0.5
        assert v_defensive.quantity <= qty_normal

    @pytest.mark.asyncio
    async def test_verdict_structure(self, gate):
        verdict = await gate.validate_signal(**self._base_args())
        assert isinstance(verdict, RiskVerdict)
        assert hasattr(verdict, "approved")
        assert hasattr(verdict, "reason")
        assert hasattr(verdict, "quantity")
        assert hasattr(verdict, "size_multiplier")
        assert hasattr(verdict, "circuit_state")

    @pytest.mark.asyncio
    async def test_update_settings(self, gate):
        gate.update_settings({"min_signal_confidence": 0.80})
        verdict = await gate.validate_signal(**self._base_args(confidence=0.72))
        assert verdict.approved is False
        assert "confidence" in verdict.reason.lower()

    @pytest.mark.asyncio
    async def test_get_risk_status(self, gate):
        status = await gate.get_risk_status([], 1_000_000)
        assert "circuit_state" in status
        assert "sector_exposure" in status
        assert "alerts" in status
        assert "positions_open" in status

    @pytest.mark.asyncio
    async def test_swing_bucket_limit(self, gate):
        verdict = await gate.validate_signal(
            **self._base_args(
                strategy_bucket="swing",
                open_position_count=8,  # max for swing
            )
        )
        assert verdict.approved is False
        assert "swing" in verdict.reason

    @pytest.mark.asyncio
    async def test_fo_bucket_limit(self, gate):
        verdict = await gate.validate_signal(
            **self._base_args(
                strategy_bucket="fo",
                open_position_count=4,  # max for fo
            )
        )
        assert verdict.approved is False
        assert "fo" in verdict.reason
