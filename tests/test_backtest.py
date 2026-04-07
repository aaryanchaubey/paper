"""
Tests for POC 08 — Backtesting & Strategy Validation Framework.

Covers all modules:
  models, cost_model, metrics, walk_forward, monte_carlo,
  overfitting_detector, approval_gate, reporter
"""
from __future__ import annotations

import math
import pytest
from datetime import date, timedelta

# ── Models ──────────────────────────────────────────────────────────────────
from backend.backtest.models import (
    COST_MODEL, TradeResult, WalkForwardWindow,
    MonteCarloResult, BacktestReport,
)

# ── Cost Model ──────────────────────────────────────────────────────────────
from backend.backtest.cost_model import (
    compute_trade_costs, apply_slippage, estimate_round_trip_cost_pct,
)

# ── Metrics ─────────────────────────────────────────────────────────────────
from backend.backtest.metrics import compute_metrics

# ── Walk Forward ────────────────────────────────────────────────────────────
from backend.backtest.walk_forward import (
    generate_windows, compute_walk_forward_efficiency, classify_wfe, _add_months,
)

# ── Monte Carlo ─────────────────────────────────────────────────────────────
from backend.backtest.monte_carlo import (
    run_monte_carlo, compute_max_drawdown_distribution,
)

# ── Overfitting Detector ───────────────────────────────────────────────────
from backend.backtest.overfitting_detector import (
    detect_overfitting, compute_parameter_sensitivity,
    compute_degrees_of_freedom_ratio, combined_overfitting_score,
)

# ── Approval Gate ───────────────────────────────────────────────────────────
from backend.backtest.approval_gate import (
    check_approval, get_approval_summary, APPROVAL_THRESHOLDS,
)

# ── Reporter ────────────────────────────────────────────────────────────────
from backend.backtest.reporter import generate_report


# ===========================================================================
#  Helpers
# ===========================================================================
def _make_winning_trade(
    pnl: float = 500,
    entry: float = 1000,
    qty: int = 10,
    day_offset: int = 0,
) -> TradeResult:
    exit_p = entry + pnl / qty
    return TradeResult(
        symbol="RELIANCE",
        side="BUY",
        entry_price=entry,
        exit_price=exit_p,
        quantity=qty,
        entry_date=date(2024, 1, 1) + timedelta(days=day_offset),
        exit_date=date(2024, 1, 1) + timedelta(days=day_offset + 1),
        gross_pnl=pnl,
        total_cost=40,
        net_pnl=pnl - 40,
        return_pct=(pnl - 40) / (entry * qty),
        holding_days=1,
        exit_reason="target",
        strategy="test_strategy",
    )


def _make_losing_trade(
    pnl: float = -300,
    entry: float = 1000,
    qty: int = 10,
    day_offset: int = 0,
) -> TradeResult:
    exit_p = entry + pnl / qty
    return TradeResult(
        symbol="RELIANCE",
        side="BUY",
        entry_price=entry,
        exit_price=exit_p,
        quantity=qty,
        entry_date=date(2024, 1, 1) + timedelta(days=day_offset),
        exit_date=date(2024, 1, 1) + timedelta(days=day_offset + 1),
        gross_pnl=pnl,
        total_cost=40,
        net_pnl=pnl - 40,
        return_pct=(pnl - 40) / (entry * qty),
        holding_days=1,
        exit_reason="stop_loss",
        strategy="test_strategy",
    )


def _make_trade_list(win_count: int = 70, loss_count: int = 30) -> list[TradeResult]:
    """Create a mixed trade list with alternating wins and losses."""
    trades: list[TradeResult] = []
    day = 0
    wi = 0
    li = 0
    for i in range(win_count + loss_count):
        if wi < win_count and (li >= loss_count or i % 3 != 0):
            trades.append(_make_winning_trade(pnl=500, day_offset=day))
            wi += 1
        else:
            trades.append(_make_losing_trade(pnl=-300, day_offset=day))
            li += 1
        day += 1
    return trades


# ===========================================================================
#  Tests — Models
# ===========================================================================
class TestTradeResult:
    def test_is_winner_positive(self):
        t = TradeResult(net_pnl=100)
        assert t.is_winner is True

    def test_is_winner_negative(self):
        t = TradeResult(net_pnl=-50)
        assert t.is_winner is False

    def test_is_winner_zero(self):
        t = TradeResult(net_pnl=0)
        assert t.is_winner is False

    def test_to_dict(self):
        t = _make_winning_trade()
        d = t.to_dict()
        assert d["symbol"] == "RELIANCE"
        assert "net_pnl" in d


class TestMonteCarloResult:
    def test_to_dict(self):
        mc = MonteCarloResult(median_return=11000, var_95=8500, probability_loss=0.15)
        d = mc.to_dict()
        assert d["median_return"] == 11000
        assert d["probability_loss"] == 0.15


class TestBacktestReport:
    def test_to_dict(self):
        r = BacktestReport(strategy_name="test", sharpe_ratio=1.5, approved_for_live=True)
        d = r.to_dict()
        assert d["strategy_name"] == "test"
        assert d["approved_for_live"] is True


class TestWalkForwardWindow:
    def test_creation(self):
        w = WalkForwardWindow(
            window_id=1,
            train_start=date(2020, 1, 1), train_end=date(2022, 12, 31),
            test_start=date(2023, 1, 1), test_end=date(2023, 3, 31),
            train_sharpe=1.5, test_sharpe=1.0,
        )
        assert w.window_id == 1
        assert w.train_sharpe == 1.5


class TestCostModelConstants:
    def test_brokerage_exists(self):
        assert COST_MODEL["brokerage_per_order"] == 20.0

    def test_slippage_exists(self):
        assert COST_MODEL["slippage_pct"] == 0.0005


# ===========================================================================
#  Tests — Cost Model
# ===========================================================================
class TestComputeTradeCosts:
    def test_intraday_costs_positive(self):
        costs = compute_trade_costs(100, 105, 100, "intraday")
        assert costs["total"] > 0
        assert costs["brokerage"] > 0
        assert costs["stt"] > 0

    def test_delivery_higher_stt(self):
        intra = compute_trade_costs(100, 105, 100, "intraday")
        deliv = compute_trade_costs(100, 105, 100, "delivery")
        assert deliv["stt"] > intra["stt"]

    def test_fo_costs(self):
        costs = compute_trade_costs(200, 210, 50, "fo")
        assert costs["total"] > 0

    def test_cost_pct_of_turnover(self):
        costs = compute_trade_costs(1000, 1000, 100, "intraday")
        assert 0 < costs["cost_pct_of_turnover"] < 1  # should be well under 1%

    def test_custom_params(self):
        custom = {"brokerage_per_order": 0, "slippage_pct": 0}
        costs = compute_trade_costs(100, 100, 10, "intraday", cost_params=custom)
        assert costs["brokerage"] == 0


class TestApplySlippage:
    def test_buy_slippage_increases_price(self):
        fill = apply_slippage(100, "BUY")
        assert fill > 100

    def test_sell_slippage_decreases_price(self):
        fill = apply_slippage(100, "SELL")
        assert fill < 100

    def test_clamped_to_bar_high(self):
        fill = apply_slippage(100, "BUY", slippage_pct=0.10, bar_high=102)
        assert fill <= 102

    def test_clamped_to_bar_low(self):
        fill = apply_slippage(100, "SELL", slippage_pct=0.10, bar_low=95)
        assert fill >= 95

    def test_custom_slippage(self):
        fill = apply_slippage(1000, "BUY", slippage_pct=0.01)
        assert fill == 1010.0


class TestEstimateRoundTripCost:
    def test_positive(self):
        cost = estimate_round_trip_cost_pct(1000, "intraday")
        assert cost > 0

    def test_delivery_vs_intraday(self):
        intra = estimate_round_trip_cost_pct(1000, "intraday")
        deliv = estimate_round_trip_cost_pct(1000, "delivery")
        assert deliv > intra  # delivery has higher STT


# ===========================================================================
#  Tests — Metrics
# ===========================================================================
class TestComputeMetrics:
    def test_empty_trades(self):
        m = compute_metrics([])
        assert m["total_trades"] == 0
        assert m["sharpe_ratio"] == 0.0

    def test_all_winners(self):
        trades = [_make_winning_trade(day_offset=i) for i in range(20)]
        m = compute_metrics(trades)
        assert m["win_rate"] == 100.0
        assert m["profit_factor"] == float("inf")
        assert m["max_consecutive_wins"] == 20

    def test_all_losers(self):
        trades = [_make_losing_trade(day_offset=i) for i in range(20)]
        m = compute_metrics(trades)
        assert m["win_rate"] == 0.0
        assert m["max_consecutive_losses"] == 20

    def test_mixed_trades(self):
        trades = _make_trade_list(70, 30)
        m = compute_metrics(trades)
        assert m["total_trades"] == 100
        assert m["win_count"] == 70
        assert m["loss_count"] == 30
        assert m["win_rate"] == 70.0
        assert m["total_net_pnl"] > 0  # 70 winners - 30 losers

    def test_equity_curve_length(self):
        trades = _make_trade_list(10, 5)
        m = compute_metrics(trades)
        assert len(m["equity_curve"]) == 16  # initial + 15 trades

    def test_drawdown_computed(self):
        trades = _make_trade_list(5, 15)  # more losers
        m = compute_metrics(trades)
        assert m["max_drawdown_pct"] > 0

    def test_sharpe_positive_for_winners(self):
        # Use varying PnL to avoid zero std deviation
        trades = [_make_winning_trade(pnl=500 + i * 10, day_offset=i) for i in range(50)]
        m = compute_metrics(trades)
        assert m["sharpe_ratio"] > 0

    def test_expectancy(self):
        trades = _make_trade_list(60, 40)
        m = compute_metrics(trades)
        assert m["expectancy"] == pytest.approx(m["total_net_pnl"] / 100, abs=0.01)

    def test_costs_summed(self):
        trades = _make_trade_list(10, 5)
        m = compute_metrics(trades)
        assert m["total_costs"] == 40 * 15  # 15 trades × ₹40 cost each

    def test_cagr_positive_for_profits(self):
        trades = [_make_winning_trade(pnl=1000, day_offset=i * 5) for i in range(50)]
        m = compute_metrics(trades)
        assert m["cagr_pct"] > 0


# ===========================================================================
#  Tests — Walk Forward
# ===========================================================================
class TestAddMonths:
    def test_basic(self):
        assert _add_months(date(2020, 1, 1), 3) == date(2020, 4, 1)

    def test_year_rollover(self):
        assert _add_months(date(2020, 11, 1), 3) == date(2021, 2, 1)

    def test_day_clamping(self):
        # Jan 31 + 1 month → Feb 28/29
        result = _add_months(date(2024, 1, 31), 1)
        assert result.month == 2
        assert result.day == 29  # 2024 is leap year


class TestGenerateWindows:
    def test_basic_windows(self):
        windows = generate_windows(
            date(2019, 1, 1), date(2024, 12, 31),
            train_months=36, test_months=3, step_months=3,
        )
        assert len(windows) >= 1
        assert windows[0].window_id == 1
        assert windows[0].train_start == date(2019, 1, 1)

    def test_window_ordering(self):
        windows = generate_windows(
            date(2019, 1, 1), date(2024, 12, 31),
            train_months=36, test_months=3, step_months=3,
        )
        for i in range(1, len(windows)):
            assert windows[i].train_start > windows[i - 1].train_start

    def test_test_follows_train(self):
        windows = generate_windows(
            date(2019, 1, 1), date(2024, 12, 31),
            train_months=12, test_months=3, step_months=3,
        )
        for w in windows:
            assert w.test_start > w.train_end

    def test_short_data_range(self):
        # Only 18 months — can't form 36+3 window
        windows = generate_windows(
            date(2023, 1, 1), date(2024, 6, 30),
            train_months=36, test_months=3, step_months=3,
        )
        assert len(windows) == 0


class TestComputeWFE:
    def test_perfect_wfe(self):
        windows = [
            WalkForwardWindow(1, date(2020, 1, 1), date(2022, 12, 31),
                              date(2023, 1, 1), date(2023, 3, 31),
                              train_sharpe=2.0, test_sharpe=2.0),
        ]
        assert compute_walk_forward_efficiency(windows) == 1.0

    def test_degraded_oos(self):
        windows = [
            WalkForwardWindow(1, date(2020, 1, 1), date(2022, 12, 31),
                              date(2023, 1, 1), date(2023, 3, 31),
                              train_sharpe=2.0, test_sharpe=1.0),
        ]
        assert compute_walk_forward_efficiency(windows) == 0.5

    def test_no_valid_windows(self):
        windows = [
            WalkForwardWindow(1, date(2020, 1, 1), date(2022, 12, 31),
                              date(2023, 1, 1), date(2023, 3, 31),
                              train_sharpe=0, test_sharpe=0),
        ]
        assert compute_walk_forward_efficiency(windows) == 0.0

    def test_empty_windows(self):
        assert compute_walk_forward_efficiency([]) == 0.0


class TestClassifyWFE:
    def test_robust(self):
        assert classify_wfe(0.6) == "robust"

    def test_acceptable(self):
        assert classify_wfe(0.4) == "acceptable"

    def test_overfitted(self):
        assert classify_wfe(0.2) == "overfitted"


# ===========================================================================
#  Tests — Monte Carlo
# ===========================================================================
class TestRunMonteCarlo:
    def test_empty_returns(self):
        result = run_monte_carlo([])
        assert result.probability_loss == 0.0

    def test_positive_returns(self):
        returns = [0.01] * 50  # always +1%
        result = run_monte_carlo(returns, num_simulations=100, num_trades=50, seed=42)
        assert result.median_return > result.starting_capital
        assert result.probability_loss == 0.0

    def test_negative_returns(self):
        returns = [-0.01] * 50  # always -1%
        result = run_monte_carlo(returns, num_simulations=100, num_trades=50, seed=42)
        assert result.median_return < result.starting_capital
        assert result.probability_loss == 1.0

    def test_mixed_returns(self):
        returns = [0.02, -0.01, 0.015, -0.005, 0.01]
        result = run_monte_carlo(returns, num_simulations=1000, num_trades=100, seed=42)
        assert result.var_95 <= result.median_return
        assert result.best_case >= result.median_return

    def test_reproducible_with_seed(self):
        returns = [0.02, -0.01, 0.015, -0.005]
        r1 = run_monte_carlo(returns, num_simulations=100, seed=123)
        r2 = run_monte_carlo(returns, num_simulations=100, seed=123)
        assert r1.median_return == r2.median_return


class TestMaxDrawdownDistribution:
    def test_empty(self):
        result = compute_max_drawdown_distribution([])
        assert result["median_dd"] == 0.0

    def test_positive_only(self):
        returns = [0.01] * 20
        result = compute_max_drawdown_distribution(returns, num_simulations=100, seed=42)
        assert result["median_dd"] == 0.0  # no drawdowns if always winning

    def test_mixed(self):
        returns = [0.02, -0.03, 0.01, -0.02, 0.015]
        result = compute_max_drawdown_distribution(returns, num_simulations=500, seed=42)
        assert result["median_dd"] > 0
        assert result["dd_95"] >= result["median_dd"]


# ===========================================================================
#  Tests — Overfitting Detector
# ===========================================================================
class TestDetectOverfitting:
    def test_low_risk(self):
        assert detect_overfitting(is_sharpe=2.0, oos_sharpe=1.5, num_params=3, num_trades=200) == "low"

    def test_medium_risk(self):
        assert detect_overfitting(is_sharpe=2.0, oos_sharpe=0.8, num_params=3, num_trades=200) == "medium"

    def test_high_risk_wfe(self):
        assert detect_overfitting(is_sharpe=2.0, oos_sharpe=0.4, num_params=3, num_trades=200) == "high"

    def test_high_risk_params(self):
        assert detect_overfitting(is_sharpe=2.0, oos_sharpe=1.5, num_params=10, num_trades=100) == "high"

    def test_zero_is_sharpe(self):
        assert detect_overfitting(is_sharpe=0, oos_sharpe=1.0, num_params=3, num_trades=100) == "high"


class TestParameterSensitivity:
    def test_stable(self):
        sharpes = [1.5, 1.4, 1.6, 1.5, 1.45]
        label, cv = compute_parameter_sensitivity(sharpes)
        assert label == "low"
        assert cv < 0.15

    def test_volatile(self):
        sharpes = [2.0, 0.5, 1.8, 0.3, 2.5]
        label, cv = compute_parameter_sensitivity(sharpes)
        assert label == "high"

    def test_empty(self):
        label, cv = compute_parameter_sensitivity([])
        assert label == "unknown"

    def test_single_value(self):
        label, cv = compute_parameter_sensitivity([1.5])
        assert label == "unknown"


class TestDegreesOfFreedom:
    def test_low_ratio(self):
        label, ratio = compute_degrees_of_freedom_ratio(3, 500)
        assert label == "low"

    def test_high_ratio(self):
        label, ratio = compute_degrees_of_freedom_ratio(10, 100)
        assert label == "high"

    def test_zero_trades(self):
        label, ratio = compute_degrees_of_freedom_ratio(3, 0)
        assert label == "high"


class TestCombinedOverfitting:
    def test_all_low(self):
        assert combined_overfitting_score(0.6, "low", "low") == "low"

    def test_all_high(self):
        assert combined_overfitting_score(0.1, "high", "high") == "high"

    def test_mixed(self):
        result = combined_overfitting_score(0.5, "medium", "low")
        assert result in ("low", "medium")


# ===========================================================================
#  Tests — Approval Gate
# ===========================================================================
def _excellent_metrics() -> dict:
    """Metrics that pass all thresholds."""
    return {
        "total_trades": 200,
        "sharpe_ratio": 1.5,
        "sortino_ratio": 2.0,
        "max_drawdown_pct": 0.10,
        "profit_factor": 2.0,
        "calmar_ratio": 1.0,
        "walk_forward_efficiency": 0.6,
        "max_consecutive_losses": 5,
        "alpha": 0.05,
        "parameter_sensitivity": "low",
    }


class TestCheckApproval:
    def test_approved(self):
        approved, reasons = check_approval(_excellent_metrics())
        assert approved is True
        assert reasons == []

    def test_auto_fail_low_sharpe(self):
        m = _excellent_metrics()
        m["sharpe_ratio"] = 0.3
        approved, reasons = check_approval(m)
        assert approved is False
        assert any("AUTO-FAIL" in r for r in reasons)

    def test_auto_fail_high_drawdown(self):
        m = _excellent_metrics()
        m["max_drawdown_pct"] = 0.40
        approved, reasons = check_approval(m)
        assert approved is False

    def test_auto_fail_few_trades(self):
        m = _excellent_metrics()
        m["total_trades"] = 30
        approved, reasons = check_approval(m)
        assert approved is False

    def test_auto_fail_profit_factor_below_1(self):
        m = _excellent_metrics()
        m["profit_factor"] = 0.8
        approved, reasons = check_approval(m)
        assert approved is False

    def test_reject_low_sortino(self):
        m = _excellent_metrics()
        m["sortino_ratio"] = 1.0
        approved, reasons = check_approval(m)
        assert approved is False
        assert any("sortino" in r for r in reasons)

    def test_reject_high_consec_losses(self):
        m = _excellent_metrics()
        m["max_consecutive_losses"] = 12
        approved, reasons = check_approval(m)
        assert approved is False

    def test_reject_high_sensitivity(self):
        m = _excellent_metrics()
        m["parameter_sensitivity"] = "high"
        approved, reasons = check_approval(m)
        assert approved is False

    def test_reject_low_wfe(self):
        m = _excellent_metrics()
        m["walk_forward_efficiency"] = 0.35  # above auto-fail but below threshold
        approved, reasons = check_approval(m)
        assert approved is False


class TestGetApprovalSummary:
    def test_summary_structure(self):
        summary = get_approval_summary(_excellent_metrics())
        assert "approved" in summary
        assert "checks" in summary
        assert len(summary["checks"]) >= 5

    def test_per_metric_status(self):
        summary = get_approval_summary(_excellent_metrics())
        for check in summary["checks"]:
            assert "metric" in check
            assert "passed" in check
            assert check["passed"] is True  # all should pass for excellent metrics


# ===========================================================================
#  Tests — Reporter
# ===========================================================================
class TestGenerateReport:
    def test_basic_report(self):
        trades = _make_trade_list(70, 30)
        report = generate_report(
            strategy_name="test_strategy",
            trades=trades,
            initial_capital=1_000_000,
            mc_simulations=100,
            mc_seed=42,
        )
        assert report.strategy_name == "test_strategy"
        assert report.total_trades == 100
        assert report.win_count == 70
        assert report.monte_carlo is not None
        assert report.monte_carlo.num_simulations == 100

    def test_report_with_walk_forward(self):
        trades = _make_trade_list(70, 30)
        windows = [
            WalkForwardWindow(1, date(2020, 1, 1), date(2022, 12, 31),
                              date(2023, 1, 1), date(2023, 3, 31),
                              train_sharpe=2.0, test_sharpe=1.5),
            WalkForwardWindow(2, date(2020, 4, 1), date(2023, 3, 31),
                              date(2023, 4, 1), date(2023, 6, 30),
                              train_sharpe=1.8, test_sharpe=1.2),
        ]
        report = generate_report(
            strategy_name="test_wf",
            trades=trades,
            walk_forward_windows=windows,
            mc_simulations=100,
            mc_seed=42,
        )
        assert report.walk_forward_efficiency > 0
        assert len(report.walk_forward_windows) == 2

    def test_report_with_sharpe_grid(self):
        trades = _make_trade_list(80, 20)
        report = generate_report(
            strategy_name="test_grid",
            trades=trades,
            sharpe_grid=[1.5, 1.4, 1.6, 1.5, 1.45],
            mc_simulations=100,
            mc_seed=42,
        )
        assert report.parameter_sensitivity in ("low", "medium", "high")

    def test_report_to_dict(self):
        trades = _make_trade_list(60, 40)
        report = generate_report(
            strategy_name="dict_test",
            trades=trades,
            mc_simulations=100,
            mc_seed=42,
        )
        d = report.to_dict()
        assert d["strategy_name"] == "dict_test"
        assert "sharpe_ratio" in d
        assert "monte_carlo" in d

    def test_report_dates(self):
        trades = _make_trade_list(10, 5)
        report = generate_report(
            strategy_name="dates_test",
            trades=trades,
            mc_simulations=50,
            mc_seed=42,
        )
        assert report.period_start is not None
        assert report.period_end is not None
        assert report.period_start <= report.period_end

    def test_report_empty_trades(self):
        report = generate_report(
            strategy_name="empty",
            trades=[],
            mc_simulations=50,
            mc_seed=42,
        )
        assert report.total_trades == 0
        assert report.approved_for_live is False


# ===========================================================================
#  Tests — Package __init__ exports
# ===========================================================================
class TestBacktestPackageExports:
    def test_generate_report_importable(self):
        from backend.backtest import generate_report as gr
        assert callable(gr)

    def test_compute_metrics_importable(self):
        from backend.backtest import compute_metrics as cm
        assert callable(cm)

    def test_check_approval_importable(self):
        from backend.backtest import check_approval as ca
        assert callable(ca)

    def test_run_monte_carlo_importable(self):
        from backend.backtest import run_monte_carlo as rmc
        assert callable(rmc)

    def test_backtest_report_importable(self):
        from backend.backtest import BacktestReport as BR
        assert BR is not None
