"""
Tests for POC 04 — Intraday Fully Automated Trading.

Covers:
  - TrailingManager (SL modes, target adaptation)
  - RegimeMonitor (regime detection, strategy selection)
  - 5 new strategies (scan logic with mocked data)
  - Registry completeness
"""
from __future__ import annotations

import pytest
from unittest.mock import patch, AsyncMock
from datetime import datetime, timezone, timedelta

import numpy as np
import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))


# ---------------------------------------------------------------------------
# Helper: generate synthetic OHLCV candles
# ---------------------------------------------------------------------------
def make_candles(
    n: int = 30,
    base_price: float = 100.0,
    trend: float = 0.0,
    volatility: float = 1.0,
) -> list[dict]:
    """Generate n synthetic candles for testing."""
    candles = []
    price = base_price
    for i in range(n):
        price += trend + np.random.uniform(-volatility, volatility)
        price = max(price, 1.0)
        o = price
        h = price + abs(np.random.uniform(0, volatility))
        l = price - abs(np.random.uniform(0, volatility))
        c = price + np.random.uniform(-volatility * 0.5, volatility * 0.5)
        v = int(np.random.uniform(100000, 500000))
        candles.append({
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(max(l, 0.01), 2),
            "close": round(c, 2),
            "volume": v,
        })
    return candles


def make_trending_up_candles(n: int = 30) -> list[dict]:
    return make_candles(n=n, base_price=100, trend=0.5, volatility=0.3)


def make_trending_down_candles(n: int = 30) -> list[dict]:
    return make_candles(n=n, base_price=200, trend=-0.5, volatility=0.3)


# ---------------------------------------------------------------------------
# Trailing Manager Tests
# ---------------------------------------------------------------------------
from backend.core.trailing_manager import (
    TrailingSLMode,
    compute_trailing_sl,
    compute_trailing_target,
    candles_to_df,
)


class TestTrailingSLMode:
    def test_enum_values(self):
        assert TrailingSLMode.ATR_BASED == "atr"
        assert TrailingSLMode.SUPERTREND == "supertrend"
        assert TrailingSLMode.SWING_LOW == "swing_low"


class TestCandlesToDf:
    def test_basic_conversion(self):
        candles = make_candles(5)
        df = candles_to_df(candles)
        assert isinstance(df, pd.DataFrame)
        assert "close" in df.columns
        assert len(df) == 5


class TestComputeTrailingSL:
    def test_atr_based_buy(self):
        candles = make_candles(20, base_price=100, volatility=1.0)
        sl = compute_trailing_sl("BUY", 0, candles, TrailingSLMode.ATR_BASED)
        ltp = candles[-1]["close"]
        assert sl < ltp  # SL should be below current price for longs

    def test_atr_based_sell(self):
        candles = make_candles(20, base_price=100, volatility=1.0)
        sl = compute_trailing_sl("SELL", 0, candles, TrailingSLMode.ATR_BASED)
        ltp = candles[-1]["close"]
        assert sl > ltp  # SL should be above current price for shorts

    def test_sl_only_moves_in_favour_buy(self):
        candles = make_candles(20, base_price=100)
        existing_sl = 95.0
        new_sl = compute_trailing_sl("BUY", existing_sl, candles, TrailingSLMode.ATR_BASED)
        assert new_sl >= existing_sl  # never widens for longs

    def test_sl_only_moves_in_favour_sell(self):
        candles = make_candles(20, base_price=100)
        existing_sl = 110.0
        new_sl = compute_trailing_sl("SELL", existing_sl, candles, TrailingSLMode.ATR_BASED)
        assert new_sl <= existing_sl  # never widens for shorts

    def test_supertrend_mode(self):
        candles = make_candles(20, base_price=100, volatility=1.0)
        sl = compute_trailing_sl("BUY", 0, candles, TrailingSLMode.SUPERTREND)
        assert sl > 0

    def test_swing_low_mode_buy(self):
        candles = make_candles(20, base_price=100)
        sl = compute_trailing_sl("BUY", 0, candles, TrailingSLMode.SWING_LOW)
        # Should be the min low of last 3 bars
        df = candles_to_df(candles)
        expected_min = float(df["low"].iloc[-3:].min())
        assert abs(sl - expected_min) < 0.01

    def test_swing_low_mode_sell(self):
        candles = make_candles(20, base_price=100)
        sl = compute_trailing_sl("SELL", 0, candles, TrailingSLMode.SWING_LOW)
        df = candles_to_df(candles)
        expected_max = float(df["high"].iloc[-3:].max())
        assert abs(sl - expected_max) < 0.01

    def test_empty_candles(self):
        sl = compute_trailing_sl("BUY", 95.0, [])
        assert sl == 95.0  # returns current SL unchanged

    def test_too_few_candles(self):
        sl = compute_trailing_sl("BUY", 95.0, make_candles(2))
        assert sl == 95.0


class TestComputeTrailingTarget:
    def test_momentum_expansion_buy(self):
        candles = make_trending_up_candles(20)
        entry = candles[0]["close"]  # early price, below current
        ltp = candles[-1]["close"]
        target = compute_trailing_target("BUY", entry, 0, candles)
        # With strong upward move > 0.5%, target should expand
        if (ltp - entry) / entry > 0.005:
            assert target > ltp  # expanded target above current

    def test_holds_target_when_no_momentum(self):
        candles = make_candles(20, base_price=100, volatility=0.01)  # flat
        entry = candles[-1]["close"]  # same as current
        current_target = 105.0
        target = compute_trailing_target("BUY", entry, current_target, candles)
        assert target == current_target  # no change

    def test_empty_candles_returns_current(self):
        target = compute_trailing_target("BUY", 100, 105, [])
        assert target == 105

    def test_zero_entry_returns_current(self):
        target = compute_trailing_target("BUY", 0, 105, make_candles(10))
        assert target == 105


# ---------------------------------------------------------------------------
# Regime Monitor Tests
# ---------------------------------------------------------------------------
from backend.core.regime_monitor import (
    detect_regime,
    get_active_strategies,
    get_strategy_for_time,
    STRATEGY_PRIORITY,
)


class TestDetectRegime:
    def _make_nifty_daily(self, n: int = 30, trend: float = 0.0) -> pd.DataFrame:
        candles = make_candles(n, base_price=22000, trend=trend, volatility=50)
        return pd.DataFrame(candles)

    def test_volatile_regime(self):
        df = self._make_nifty_daily()
        regime = detect_regime(df, vix=30.0)
        assert regime == "volatile"

    def test_ranging_regime(self):
        df = self._make_nifty_daily(trend=0.0)
        regime = detect_regime(df, vix=12.0)
        assert regime == "ranging"

    def test_none_dataframe(self):
        regime = detect_regime(None)
        assert regime == "ranging"

    def test_short_dataframe(self):
        df = pd.DataFrame(make_candles(3))
        regime = detect_regime(df)
        assert regime == "ranging"

    def test_all_regime_bias_pairs_have_strategies(self):
        """Every entry in STRATEGY_PRIORITY should have 3 strategies."""
        for key, strategies in STRATEGY_PRIORITY.items():
            assert len(strategies) == 3, f"{key} has {len(strategies)} strategies"


class TestGetActiveStrategies:
    def test_trending_up_bullish(self):
        strategies = get_active_strategies("trending_up", "bullish")
        assert len(strategies) == 3
        assert strategies[0] == "orb"

    def test_ranging_neutral(self):
        strategies = get_active_strategies("ranging", "neutral")
        assert strategies[0] == "vwap"

    def test_unknown_regime_returns_default(self):
        strategies = get_active_strategies("unknown", "unknown")
        assert len(strategies) == 3
        assert strategies[0] == "vwap"  # default fallback


class TestGetStrategyForTime:
    def test_morning_returns_primary(self):
        t = datetime(2025, 6, 2, 9, 30, tzinfo=IST)
        strategy = get_strategy_for_time("trending_up", "bullish", t)
        assert strategy == "orb"

    def test_midday_returns_fallback(self):
        t = datetime(2025, 6, 2, 11, 30, tzinfo=IST)
        strategy = get_strategy_for_time("trending_up", "bullish", t)
        assert strategy == "momentum"

    def test_afternoon_returns_second_fallback(self):
        t = datetime(2025, 6, 2, 14, 0, tzinfo=IST)
        strategy = get_strategy_for_time("trending_up", "bullish", t)
        assert strategy == "supertrend_flip"


# ---------------------------------------------------------------------------
# Strategy Tests — using mocked time windows
# ---------------------------------------------------------------------------
def _mock_now(hour: int, minute: int = 0):
    """Return a patch for datetime.now() that returns the given IST time."""
    fake_now = datetime(2025, 6, 2, hour, minute, 0, tzinfo=IST)

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fake_now

    return fake_now, FakeDatetime


class TestSupertrendFlipStrategy:
    @pytest.mark.asyncio
    async def test_no_signal_before_market(self):
        from backend.strategies.supertrend_flip import SupertrendFlipStrategy
        s = SupertrendFlipStrategy()
        with patch("backend.strategies.supertrend_flip.datetime") as mock_dt:
            _, FakeDt = _mock_now(9, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            signals = await s.scan(["TCS"], {})
            assert signals == []

    @pytest.mark.asyncio
    async def test_no_signal_without_candles(self):
        from backend.strategies.supertrend_flip import SupertrendFlipStrategy
        s = SupertrendFlipStrategy()
        with patch("backend.strategies.supertrend_flip.datetime") as mock_dt:
            _, FakeDt = _mock_now(10, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            signals = await s.scan(["TCS"], {"TCS": {"ltp": 100, "candles_15m": []}})
            assert signals == []

    def test_instance_attributes(self):
        from backend.strategies.supertrend_flip import SupertrendFlipStrategy
        s = SupertrendFlipStrategy({"supertrend_period": 10})
        assert s.st_period == 10
        assert s.name == "supertrend_flip"


class TestMACDPullbackStrategy:
    @pytest.mark.asyncio
    async def test_no_signal_outside_window(self):
        from backend.strategies.macd_pullback import MACDPullbackStrategy
        s = MACDPullbackStrategy()
        with patch("backend.strategies.macd_pullback.datetime") as mock_dt:
            _, FakeDt = _mock_now(9, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            signals = await s.scan(["TCS"], {})
            assert signals == []

    def test_instance_attributes(self):
        from backend.strategies.macd_pullback import MACDPullbackStrategy
        s = MACDPullbackStrategy({"macd_fast": 8})
        assert s.macd_fast == 8
        assert s.name == "macd_pullback"


class TestBollingerSqueezeStrategy:
    @pytest.mark.asyncio
    async def test_no_signal_outside_window(self):
        from backend.strategies.bollinger_squeeze import BollingerSqueezeStrategy
        s = BollingerSqueezeStrategy()
        with patch("backend.strategies.bollinger_squeeze.datetime") as mock_dt:
            _, FakeDt = _mock_now(8, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            signals = await s.scan(["TCS"], {})
            assert signals == []

    def test_instance_attributes(self):
        from backend.strategies.bollinger_squeeze import BollingerSqueezeStrategy
        s = BollingerSqueezeStrategy({"bb_period": 15})
        assert s.bb_period == 15
        assert s.name == "bollinger_squeeze"


class TestHeikinAshiReversalStrategy:
    @pytest.mark.asyncio
    async def test_no_signal_outside_window(self):
        from backend.strategies.ha_reversal import HeikinAshiReversalStrategy
        s = HeikinAshiReversalStrategy()
        with patch("backend.strategies.ha_reversal.datetime") as mock_dt:
            _, FakeDt = _mock_now(14, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            signals = await s.scan(["TCS"], {})
            assert signals == []

    def test_instance_attributes(self):
        from backend.strategies.ha_reversal import HeikinAshiReversalStrategy
        s = HeikinAshiReversalStrategy({"min_consecutive_bars": 5})
        assert s.min_consecutive == 5
        assert s.name == "ha_reversal"


class TestLevelBreakStrategy:
    @pytest.mark.asyncio
    async def test_no_signal_outside_window(self):
        from backend.strategies.level_break import LevelBreakStrategy
        s = LevelBreakStrategy()
        with patch("backend.strategies.level_break.datetime") as mock_dt:
            _, FakeDt = _mock_now(9, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            signals = await s.scan(["TCS"], {})
            assert signals == []

    @pytest.mark.asyncio
    async def test_pdh_breakout_signal(self):
        from backend.strategies.level_break import LevelBreakStrategy
        s = LevelBreakStrategy()
        with patch("backend.strategies.level_break.datetime") as mock_dt:
            _, FakeDt = _mock_now(11, 0)
            mock_dt.now = FakeDt.now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)

            # Previous day: high=105, low=95, close=100
            # Today: ltp=107 (above PDH+buffer)
            candles_1d = [
                {"open": 98, "high": 102, "low": 96, "close": 99, "volume": 300000},
                {"open": 99, "high": 105, "low": 95, "close": 100, "volume": 300000},
                {"open": 100, "high": 107, "low": 100, "close": 107, "volume": 500000},
            ]

            market_data = {
                "TCS": {
                    "ltp": 107.0,
                    "volume": 800000,
                    "avg_volume": 300000,
                    "candles_1d": candles_1d,
                }
            }
            signals = await s.scan(["TCS"], market_data)
            assert len(signals) == 1
            assert signals[0].action == "BUY"
            assert signals[0].strategy == "level_break"

    def test_instance_attributes(self):
        from backend.strategies.level_break import LevelBreakStrategy
        s = LevelBreakStrategy({"volume_surge_multiplier": 3.0})
        assert s.volume_surge_mult == 3.0
        assert s.name == "level_break"


# ---------------------------------------------------------------------------
# Registry Tests
# ---------------------------------------------------------------------------
from backend.strategies.registry import STRATEGY_CLASSES, get_strategy_class


class TestRegistry:
    def test_all_intraday_strategies_registered(self):
        expected = [
            "orb", "vwap", "momentum",
            "supertrend_flip", "macd_pullback", "bollinger_squeeze",
            "ha_reversal", "level_break",
        ]
        for name in expected:
            assert name in STRATEGY_CLASSES, f"{name} not in registry"

    def test_get_strategy_class_case_insensitive(self):
        cls = get_strategy_class("SUPERTREND_FLIP")
        from backend.strategies.supertrend_flip import SupertrendFlipStrategy
        assert cls is SupertrendFlipStrategy

    def test_unknown_strategy_raises(self):
        with pytest.raises(ValueError):
            get_strategy_class("nonexistent_strategy")

    def test_total_strategy_count(self):
        # 8 intraday + 3 swing = 11 total
        assert len(STRATEGY_CLASSES) >= 8
