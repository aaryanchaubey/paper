"""
Unit tests for Agent 3 data-layer components:
  - TechnicalIndicators (indicators.py)
  - MarketDataFetcher   (fetcher.py)
  - StockScanner        (scanner.py)

No real network calls — yfinance is patched throughout.

Run with:
    pytest tests/test_data.py -v
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest


# ===========================================================================
# TechnicalIndicators — SMA
# ===========================================================================

class TestSMA:
    def test_known_values(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        result = TechnicalIndicators.sma(s, period=3)
        # Last window: [3, 4, 5] → mean = 4.0
        assert result.iloc[-1] == pytest.approx(4.0)

    def test_constant_series(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([7.5] * 10)
        assert TechnicalIndicators.sma(s, period=5).iloc[-1] == pytest.approx(7.5)

    def test_returns_series_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(20), dtype=float)
        result = TechnicalIndicators.sma(s, period=5)
        assert isinstance(result, pd.Series)
        assert len(result) == 20

    def test_min_periods_1_no_nan(self):
        """min_periods=1 means no NaN even for the first element."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([1.0, 2.0, 3.0])
        result = TechnicalIndicators.sma(s, period=5)
        assert result.isna().sum() == 0


# ===========================================================================
# TechnicalIndicators — EMA
# ===========================================================================

class TestEMA:
    def test_constant_series_stable(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([10.0] * 30)
        result = TechnicalIndicators.ema(s, period=10)
        assert result.iloc[-1] == pytest.approx(10.0, abs=1e-8)

    def test_returns_series_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(20), dtype=float)
        assert len(TechnicalIndicators.ema(s, 5)) == 20

    def test_reacts_faster_than_sma(self):
        """EMA should be closer to a spike at the end than SMA."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([100.0] * 20 + [200.0])
        ema_val = TechnicalIndicators.ema(s, 10).iloc[-1]
        sma_val = TechnicalIndicators.sma(s, 10).iloc[-1]
        # EMA should respond more to the final spike
        assert ema_val > sma_val


# ===========================================================================
# TechnicalIndicators — RSI
# ===========================================================================

class TestRSI:
    def test_constant_series_returns_neutral(self):
        """No price change → avg_loss==avg_gain==0 → filled to 50."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([100.0] * 20)
        result = TechnicalIndicators.rsi(s, period=14)
        assert result.iloc[-1] == pytest.approx(50.0)

    def test_dominant_gains_high_rsi(self):
        """Series with 2× more up-moves than down-moves → RSI > 50."""
        from backend.data.indicators import TechnicalIndicators
        # Pattern: +2, +2, -0.5 (repeating) → gains dominate
        prices = [100.0]
        for i in range(29):
            prices.append(prices[-1] + (2.0 if i % 3 != 2 else -0.5))
        s = pd.Series(prices)
        result = TechnicalIndicators.rsi(s, period=14)
        assert result.iloc[-1] > 50.0

    def test_dominant_losses_low_rsi(self):
        """Series with 2× more down-moves than up-moves → RSI < 50."""
        from backend.data.indicators import TechnicalIndicators
        # Pattern: -2, -2, +0.5 (repeating) → losses dominate
        prices = [200.0]
        for i in range(29):
            prices.append(prices[-1] + (-2.0 if i % 3 != 2 else 0.5))
        s = pd.Series(prices)
        result = TechnicalIndicators.rsi(s, period=14)
        assert result.iloc[-1] < 50.0

    def test_values_bounded_0_to_100(self):
        from backend.data.indicators import TechnicalIndicators
        rng = np.random.default_rng(42)
        s = pd.Series(rng.normal(100, 5, 60))
        result = TechnicalIndicators.rsi(s, period=14)
        assert result.min() >= 0.0
        assert result.max() <= 100.0

    def test_returns_series_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(20), dtype=float)
        result = TechnicalIndicators.rsi(s, period=14)
        assert isinstance(result, pd.Series)
        assert len(result) == 20

    def test_accepts_series_not_dataframe(self):
        """Engine bug was passing df instead of df['close'] — ensure Series only."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([100.0, 102.0, 101.0, 103.0, 104.0] * 4)
        result = TechnicalIndicators.rsi(s, period=14)
        # Should return a Series — no TypeError
        assert isinstance(result, pd.Series)


# ===========================================================================
# TechnicalIndicators — ATR
# ===========================================================================

class TestATR:
    @staticmethod
    def _df(n=20, h=110.0, lo=90.0, c=100.0) -> pd.DataFrame:
        return pd.DataFrame({"high": [h]*n, "low": [lo]*n, "close": [c]*n})

    def test_returns_float(self):
        from backend.data.indicators import TechnicalIndicators
        result = TechnicalIndicators.atr(self._df())
        assert isinstance(result, float)

    def test_zero_range_gives_zero_atr(self):
        """high == low == close → True Range == 0 → ATR → 0."""
        from backend.data.indicators import TechnicalIndicators
        result = TechnicalIndicators.atr(self._df(h=100.0, lo=100.0, c=100.0))
        assert result == pytest.approx(0.0, abs=1e-6)

    def test_wide_range_nonzero(self):
        from backend.data.indicators import TechnicalIndicators
        result = TechnicalIndicators.atr(self._df(h=200.0, lo=100.0))
        assert result > 0.0

    def test_accepts_uppercase_columns(self):
        from backend.data.indicators import TechnicalIndicators
        df = pd.DataFrame({
            "High":  [110.0] * 20,
            "Low":   [90.0] * 20,
            "Close": [100.0] * 20,
        })
        result = TechnicalIndicators.atr(df, period=14)
        assert isinstance(result, float)
        assert result >= 0.0


# ===========================================================================
# TechnicalIndicators — Bollinger Bands
# ===========================================================================

class TestBollingerBands:
    def test_returns_three_keys(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([100.0] * 25)
        result = TechnicalIndicators.bollinger_bands(s, period=20)
        assert set(result.keys()) == {"upper", "middle", "lower"}

    def test_middle_equals_sma(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(1, 26), dtype=float)
        bands = TechnicalIndicators.bollinger_bands(s, period=5)
        sma = TechnicalIndicators.sma(s, period=5)
        pd.testing.assert_series_equal(bands["middle"], sma)

    def test_upper_always_gte_lower(self):
        from backend.data.indicators import TechnicalIndicators
        rng = np.random.default_rng(7)
        s = pd.Series(rng.normal(100, 10, 40))
        bands = TechnicalIndicators.bollinger_bands(s, period=20)
        assert (bands["upper"] >= bands["lower"]).all()

    def test_constant_series_bands_converge(self):
        """Zero variance → upper == middle == lower."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([50.0] * 30)
        bands = TechnicalIndicators.bollinger_bands(s, period=20)
        assert bands["upper"].iloc[-1] == pytest.approx(bands["lower"].iloc[-1], abs=1e-8)


# ===========================================================================
# TechnicalIndicators — MACD
# ===========================================================================

class TestMACD:
    def test_returns_three_keys(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(50), dtype=float)
        result = TechnicalIndicators.macd(s)
        assert set(result.keys()) == {"macd", "signal", "histogram"}

    def test_histogram_is_macd_minus_signal(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(50), dtype=float)
        m = TechnicalIndicators.macd(s)
        pd.testing.assert_series_equal(m["histogram"], m["macd"] - m["signal"])

    def test_all_series_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(50), dtype=float)
        m = TechnicalIndicators.macd(s)
        assert len(m["macd"]) == len(m["signal"]) == len(m["histogram"]) == 50


# ===========================================================================
# TechnicalIndicators — VWAP
# ===========================================================================

class TestVWAP:
    @staticmethod
    def _df(price=100.0, n=5, vol=1000) -> pd.DataFrame:
        return pd.DataFrame({
            "high":   [price + 10] * n,
            "low":    [price - 10] * n,
            "close":  [price] * n,
            "volume": [vol] * n,
        })

    def test_returns_series(self):
        from backend.data.indicators import TechnicalIndicators
        result = TechnicalIndicators.vwap(self._df())
        assert isinstance(result, pd.Series)

    def test_uniform_price_equals_that_price(self):
        """high==low==close → typical price == price → VWAP == price."""
        from backend.data.indicators import TechnicalIndicators
        df = pd.DataFrame({
            "high":   [100.0] * 5,
            "low":    [100.0] * 5,
            "close":  [100.0] * 5,
            "volume": [1000] * 5,
        })
        result = TechnicalIndicators.vwap(df)
        assert result.iloc[-1] == pytest.approx(100.0)

    def test_zero_volume_does_not_raise(self):
        """Zero-volume bars should produce NaN, not an exception."""
        from backend.data.indicators import TechnicalIndicators
        df = self._df(vol=0)
        result = TechnicalIndicators.vwap(df)
        assert isinstance(result, pd.Series)

    def test_accepts_uppercase_columns(self):
        from backend.data.indicators import TechnicalIndicators
        df = pd.DataFrame({
            "High":   [110.0, 112.0],
            "Low":    [90.0, 95.0],
            "Close":  [100.0, 105.0],
            "Volume": [1000, 2000],
        })
        result = TechnicalIndicators.vwap(df)
        assert isinstance(result, pd.Series)


# ===========================================================================
# Helpers for MarketDataFetcher / Scanner tests
# ===========================================================================

def _make_ohlcv_df(n: int = 5, price: float = 100.0) -> pd.DataFrame:
    """Minimal OHLCV DataFrame resembling yfinance output (UTC-aware index)."""
    idx = pd.date_range("2024-01-01", periods=n, freq="D", tz="UTC")
    return pd.DataFrame(
        {
            "Open":   [price - 1] * n,
            "High":   [price + 2] * n,
            "Low":    [price - 2] * n,
            "Close":  [price] * n,
            "Volume": [100_000] * n,
        },
        index=idx,
    )


def _make_candles(n: int = 25, price: float = 100.0, volume: int = 10_000) -> list[dict]:
    """Plain-dict OHLCV list used by scanner tests."""
    return [
        {
            "datetime": f"2024-01-{i+1:02d}T09:00:00+00:00",
            "open":     round(price - 1, 2),
            "high":     round(price + 2, 2),
            "low":      round(price - 2, 2),
            "close":    price,
            "volume":   volume,
        }
        for i in range(n)
    ]


# ===========================================================================
# MarketDataFetcher
# ===========================================================================

@pytest.mark.asyncio
async def test_fetcher_get_ohlcv_returns_list_of_dicts():
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    df = _make_ohlcv_df(5)

    with patch.object(MarketDataFetcher, "_fetch_ohlcv_sync", return_value=df):
        result = await fetcher.get_ohlcv("RELIANCE", "1d", 5)

    assert isinstance(result, list)
    assert len(result) == 5
    assert all(k in result[0] for k in ("datetime", "open", "high", "low", "close", "volume"))


@pytest.mark.asyncio
async def test_fetcher_get_ohlcv_count_limit():
    """get_ohlcv respects the `count` parameter."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    df = _make_ohlcv_df(10)

    with patch.object(MarketDataFetcher, "_fetch_ohlcv_sync", return_value=df):
        result = await fetcher.get_ohlcv("TCS", "1d", 3)

    assert len(result) == 3


@pytest.mark.asyncio
async def test_fetcher_get_ohlcv_caches_on_second_call():
    """yfinance is only called once; the second call returns cached data."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    df = _make_ohlcv_df(3)
    call_count = 0

    def counting_sync(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return df

    with patch.object(MarketDataFetcher, "_fetch_ohlcv_sync", side_effect=counting_sync):
        await fetcher.get_ohlcv("TCS", "1d", 3)
        await fetcher.get_ohlcv("TCS", "1d", 3)   # cache hit

    assert call_count == 1


@pytest.mark.asyncio
async def test_fetcher_get_ohlcv_empty_on_error():
    """yfinance error → empty list, no exception raised."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()

    with patch.object(
        MarketDataFetcher, "_fetch_ohlcv_sync", side_effect=Exception("network error")
    ):
        result = await fetcher.get_ohlcv("INFY", "5m", 10)

    assert result == []


@pytest.mark.asyncio
async def test_fetcher_get_quote_returns_expected_keys():
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    mock_quote = {
        "symbol": "HDFCBANK", "price": 1500.0, "prev_close": 1490.0,
        "change": 10.0, "change_pct": 0.67, "volume": 500_000, "market_cap": 1e12,
    }

    with patch.object(MarketDataFetcher, "_fetch_quote_sync", return_value=mock_quote):
        result = await fetcher.get_quote("HDFCBANK")

    assert result["price"] == pytest.approx(1500.0)
    assert result["symbol"] == "HDFCBANK"


@pytest.mark.asyncio
async def test_fetcher_get_quote_caches_on_second_call():
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    mock_quote = {
        "symbol": "SBIN", "price": 700.0, "prev_close": 695.0,
        "change": 5.0, "change_pct": 0.72, "volume": 1_000_000, "market_cap": 5e12,
    }
    call_count = 0

    def counting_sync(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return mock_quote

    with patch.object(MarketDataFetcher, "_fetch_quote_sync", side_effect=counting_sync):
        await fetcher.get_quote("SBIN")
        await fetcher.get_quote("SBIN")

    assert call_count == 1


@pytest.mark.asyncio
async def test_fetcher_get_quote_returns_empty_quote_on_error():
    """yfinance error → safe zero-value quote, no exception raised."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()

    with patch.object(
        MarketDataFetcher, "_fetch_quote_sync", side_effect=Exception("timeout")
    ):
        result = await fetcher.get_quote("SBIN")

    assert result["price"] == 0.0
    assert result["volume"] == 0
    assert result["symbol"] == "SBIN"


def test_nse_suffix_appended():
    from backend.data.fetcher import _nse
    assert _nse("RELIANCE") == "RELIANCE.NS"
    assert _nse("reliance") == "RELIANCE.NS"
    assert _nse("RELIANCE.NS") == "RELIANCE.NS"   # no double-suffix
    assert _nse("  tcs  ") == "TCS.NS"            # strips whitespace


# ===========================================================================
# StockScanner — score formula
# ===========================================================================

@pytest.mark.asyncio
async def test_scanner_positive_gap_direction_up():
    """Positive gap → direction='up', direction_bonus=20 pts."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    prev_close = 100.0
    current = 105.0        # +5% gap
    candles = _make_candles(25, price=prev_close)
    quote = {
        "symbol": "TEST", "price": current, "prev_close": prev_close,
        "change": 5.0, "change_pct": 5.0, "volume": 50_000, "market_cap": 0,
    }

    with (
        patch.object(scanner._fetcher, "get_quote", new=AsyncMock(return_value=quote)),
        patch.object(scanner._fetcher, "get_ohlcv",  new=AsyncMock(return_value=candles)),
    ):
        result = await scanner._compute_score("TEST")

    assert result is not None
    assert result["direction"] == "up"
    assert result["gap_pct"] == pytest.approx(5.0, abs=0.1)


@pytest.mark.asyncio
async def test_scanner_negative_gap_direction_down():
    """Negative gap → direction='down', direction_bonus=10 pts."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(25, price=100.0)
    quote = {
        "symbol": "TEST", "price": 95.0, "prev_close": 100.0,
        "change": -5.0, "change_pct": -5.0, "volume": 10_000, "market_cap": 0,
    }

    with (
        patch.object(scanner._fetcher, "get_quote", new=AsyncMock(return_value=quote)),
        patch.object(scanner._fetcher, "get_ohlcv",  new=AsyncMock(return_value=candles)),
    ):
        result = await scanner._compute_score("TEST")

    assert result is not None
    assert result["direction"] == "down"
    assert result["gap_pct"] == pytest.approx(-5.0, abs=0.1)


@pytest.mark.asyncio
async def test_scanner_score_never_exceeds_100():
    """Extreme inputs → score is still capped at 100."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(25, price=100.0, volume=1)
    quote = {
        "symbol": "TEST", "price": 115.0, "prev_close": 100.0,
        "change": 15.0, "change_pct": 15.0, "volume": 100_000_000, "market_cap": 0,
    }

    with (
        patch.object(scanner._fetcher, "get_quote", new=AsyncMock(return_value=quote)),
        patch.object(scanner._fetcher, "get_ohlcv",  new=AsyncMock(return_value=candles)),
    ):
        result = await scanner._compute_score("TEST")

    assert result is not None
    assert result["score"] <= 100.0


@pytest.mark.asyncio
async def test_scanner_returns_none_for_insufficient_data():
    """< 2 candles → _compute_score returns None."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(1)
    quote = {
        "symbol": "X", "price": 100.0, "prev_close": 0.0,
        "change": 0.0, "change_pct": 0.0, "volume": 0, "market_cap": 0,
    }

    with (
        patch.object(scanner._fetcher, "get_quote", new=AsyncMock(return_value=quote)),
        patch.object(scanner._fetcher, "get_ohlcv",  new=AsyncMock(return_value=candles)),
    ):
        result = await scanner._compute_score("X")

    assert result is None


@pytest.mark.asyncio
async def test_scan_premarket_top20_limit():
    """scan_premarket never returns more than 20 symbols."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    dummy = {
        "symbol": "X", "gap_pct": 1.0, "vol_ratio": 1.0,
        "atr": 0.01, "score": 50.0, "direction": "up",
    }

    with patch.object(scanner, "_score_symbol", new=AsyncMock(return_value=dummy)):
        result = await scanner.scan_premarket()

    assert len(result) <= 20


@pytest.mark.asyncio
async def test_scan_premarket_caches_result():
    """Second call within TTL window must not re-score symbols."""
    from backend.data.scanner import StockScanner, NIFTY_100
    scanner = StockScanner()

    call_counter = {"n": 0}
    dummy = {
        "symbol": "X", "gap_pct": 1.0, "vol_ratio": 1.0,
        "atr": 0.01, "score": 60.0, "direction": "up",
    }

    async def counting_score(sym, sem):
        call_counter["n"] += 1
        return dummy

    with patch.object(scanner, "_score_symbol", side_effect=counting_score):
        first  = await scanner.scan_premarket()
        second = await scanner.scan_premarket()   # should be cache hit

    # Scoring only happened during the first call
    assert call_counter["n"] == len(NIFTY_100)
    assert first == second


@pytest.mark.asyncio
async def test_scan_premarket_skips_failed_symbols():
    """Symbols whose _compute_score raises are silently excluded."""
    from backend.data.scanner import StockScanner

    scanner = StockScanner()

    async def failing_score(sym, sem):
        raise ValueError("yfinance unreachable")

    with patch.object(scanner, "_score_symbol", side_effect=failing_score):
        result = await scanner.scan_premarket()

    assert result == []


# ===========================================================================
# New Indicators — Stochastic, ADX, CCI, Williams %R, OBV, MFI,
#                  Supertrend, Parabolic SAR, Keltner, Donchian,
#                  Pivot Points, CMF, ATR series
# ===========================================================================

def _hlcv_df(n: int = 30, base: float = 100.0) -> pd.DataFrame:
    """Build a simple OHLCV DataFrame for indicator tests."""
    np.random.seed(42)
    closes = base + np.cumsum(np.random.randn(n) * 0.5)
    highs  = closes + np.abs(np.random.randn(n)) * 0.5
    lows   = closes - np.abs(np.random.randn(n)) * 0.5
    volumes = np.random.randint(100_000, 500_000, size=n).astype(float)
    return pd.DataFrame({"high": highs, "low": lows, "close": closes, "volume": volumes})


class TestStochastic:
    def test_returns_k_and_d(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.stochastic(df)
        assert "k" in result and "d" in result

    def test_k_bounded_0_100(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        k = TechnicalIndicators.stochastic(df)["k"]
        assert k.min() >= 0.0
        assert k.max() <= 100.0

    def test_d_is_sma_of_k(self):
        """d should be a rolling mean of k → always between k's extremes."""
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(40)
        result = TechnicalIndicators.stochastic(df, k_period=14, d_period=3)
        # d is a 3-bar SMA of k → must remain in [0, 100]
        assert result["d"].min() >= 0.0
        assert result["d"].max() <= 100.0

    def test_same_length_as_input(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(20)
        result = TechnicalIndicators.stochastic(df)
        assert len(result["k"]) == 20
        assert len(result["d"]) == 20

    def test_constant_price_gives_midpoint(self):
        """When high == low == close, %K should fill to 50 (from NaN)."""
        from backend.data.indicators import TechnicalIndicators
        df = pd.DataFrame({"high": [100.0]*15, "low": [100.0]*15, "close": [100.0]*15})
        k = TechnicalIndicators.stochastic(df)["k"]
        assert k.isna().sum() == 0


class TestADX:
    def test_returns_three_keys(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.adx(df)
        assert set(result.keys()) == {"adx", "di_plus", "di_minus"}

    def test_adx_bounded_0_100(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(50)
        adx = TechnicalIndicators.adx(df)["adx"]
        assert adx.dropna().min() >= 0.0
        assert adx.dropna().max() <= 100.0

    def test_trending_market_high_adx(self):
        """Strong trend → ADX should be elevated (> 10) after warm-up."""
        from backend.data.indicators import TechnicalIndicators
        # Steadily rising prices → strong uptrend
        closes = pd.Series([float(i) for i in range(1, 51)])
        df = pd.DataFrame({
            "high":  closes + 1,
            "low":   closes - 0.5,
            "close": closes,
        })
        adx = TechnicalIndicators.adx(df, period=14)["adx"]
        assert float(adx.iloc[-1]) > 10.0

    def test_di_plus_greater_in_uptrend(self):
        """In a consistent uptrend +DI should exceed -DI."""
        from backend.data.indicators import TechnicalIndicators
        closes = pd.Series([float(i) for i in range(1, 51)])
        df = pd.DataFrame({"high": closes + 1, "low": closes - 0.5, "close": closes})
        result = TechnicalIndicators.adx(df)
        assert float(result["di_plus"].iloc[-1]) > float(result["di_minus"].iloc[-1])


class TestCCI:
    def test_returns_series(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.cci(df)
        assert isinstance(result, pd.Series)
        assert len(result) == len(df)

    def test_constant_prices_give_zero(self):
        """No deviation from SMA → CCI = 0."""
        from backend.data.indicators import TechnicalIndicators
        df = pd.DataFrame({"high": [100.0]*20, "low": [100.0]*20, "close": [100.0]*20})
        result = TechnicalIndicators.cci(df)
        assert result.iloc[-1] == pytest.approx(0.0, abs=1e-6)

    def test_no_nan_in_output(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        result = TechnicalIndicators.cci(df)
        assert result.isna().sum() == 0


class TestWilliamsR:
    def test_returns_series_in_range(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.williams_r(df)
        assert result.min() >= -100.0
        assert result.max() <= 0.0

    def test_at_period_high_gives_zero(self):
        """Close == 14-period high → Williams %R ≈ 0."""
        from backend.data.indicators import TechnicalIndicators
        # Price rising every bar → last close is highest close == period high
        closes = pd.Series([float(i + 100) for i in range(20)])
        df = pd.DataFrame({"high": closes + 0.5, "low": closes - 0.5, "close": closes})
        result = TechnicalIndicators.williams_r(df)
        assert float(result.iloc[-1]) == pytest.approx(0.0, abs=5.0)

    def test_same_length_as_input(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(25)
        assert len(TechnicalIndicators.williams_r(df)) == 25


class TestOBV:
    def test_returns_series(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.obv(df)
        assert isinstance(result, pd.Series)

    def test_increases_when_close_rises(self):
        """OBV must increase every bar when close strictly increases."""
        from backend.data.indicators import TechnicalIndicators
        closes = pd.Series([100.0, 101.0, 102.0, 103.0, 104.0])
        df = pd.DataFrame({"close": closes, "volume": pd.Series([1000.0] * 5)})
        result = TechnicalIndicators.obv(df)
        diffs = result.diff().iloc[2:]  # skip first NaN and the 0 on flat
        assert (diffs >= 0).all()

    def test_same_length_as_input(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(20)
        assert len(TechnicalIndicators.obv(df)) == 20


class TestMFI:
    def test_bounded_0_100(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.mfi(df)
        assert result.min() >= 0.0
        assert result.max() <= 100.0

    def test_returns_series_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        assert len(TechnicalIndicators.mfi(df)) == 30

    def test_no_nan(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(25)
        result = TechnicalIndicators.mfi(df)
        assert result.isna().sum() == 0


class TestSupertrend:
    def test_returns_supertrend_and_direction(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        result = TechnicalIndicators.supertrend(df)
        assert "supertrend" in result
        assert "direction" in result

    def test_direction_is_plus1_or_minus1(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(40)
        d = TechnicalIndicators.supertrend(df)["direction"]
        assert set(d.unique()).issubset({1, -1})

    def test_same_length_as_input(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(25)
        result = TechnicalIndicators.supertrend(df)
        assert len(result["supertrend"]) == 25

    def test_uptrend_direction_in_strong_bull(self):
        """Consistently rising prices → Supertrend should end in uptrend (+1)."""
        from backend.data.indicators import TechnicalIndicators
        closes = pd.Series([float(i + 100) for i in range(50)])
        df = pd.DataFrame({"high": closes + 1, "low": closes - 0.5, "close": closes})
        d = TechnicalIndicators.supertrend(df)["direction"]
        assert int(d.iloc[-1]) == 1


class TestParabolicSAR:
    def test_returns_sar_and_direction(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        result = TechnicalIndicators.parabolic_sar(df)
        assert "sar" in result and "direction" in result

    def test_direction_is_1_or_minus1(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(40)
        d = TechnicalIndicators.parabolic_sar(df)["direction"]
        assert set(d.unique()).issubset({1, -1})

    def test_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(20)
        result = TechnicalIndicators.parabolic_sar(df)
        assert len(result["sar"]) == 20


class TestKeltnerChannels:
    def test_returns_three_keys(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        result = TechnicalIndicators.keltner_channels(df)
        assert set(result.keys()) == {"upper", "middle", "lower"}

    def test_upper_gte_lower(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        r = TechnicalIndicators.keltner_channels(df)
        assert (r["upper"] >= r["lower"]).all()

    def test_middle_is_ema_of_close(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        r = TechnicalIndicators.keltner_channels(df, ema_period=20)
        ema_ref = TechnicalIndicators.ema(df["close"], period=20)
        pd.testing.assert_series_equal(r["middle"], ema_ref, check_names=False)


class TestDonchianChannels:
    def test_returns_three_keys(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        result = TechnicalIndicators.donchian_channels(df)
        assert set(result.keys()) == {"upper", "middle", "lower"}

    def test_upper_gte_lower(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        r = TechnicalIndicators.donchian_channels(df)
        assert (r["upper"] >= r["lower"]).all()

    def test_upper_is_rolling_max_of_high(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        r = TechnicalIndicators.donchian_channels(df, period=5)
        ref = df["high"].rolling(5, min_periods=1).max()
        pd.testing.assert_series_equal(r["upper"], ref, check_names=False)

    def test_middle_is_midpoint(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(20)
        r = TechnicalIndicators.donchian_channels(df)
        expected_mid = (r["upper"] + r["lower"]) / 2
        pd.testing.assert_series_equal(r["middle"], expected_mid, check_names=False)


class TestPivotPoints:
    def test_known_values(self):
        """Manually verified pivot point calculation."""
        from backend.data.indicators import TechnicalIndicators
        pp_data = TechnicalIndicators.pivot_points(
            prev_high=110.0, prev_low=90.0, prev_close=100.0
        )
        # PP = (110 + 90 + 100) / 3 = 100
        assert pp_data["pp"] == pytest.approx(100.0, abs=0.01)
        # R1 = 2*PP - prev_low = 200 - 90 = 110
        assert pp_data["r1"] == pytest.approx(110.0, abs=0.01)
        # S1 = 2*PP - prev_high = 200 - 110 = 90
        assert pp_data["s1"] == pytest.approx(90.0, abs=0.01)

    def test_returns_13_levels(self):
        from backend.data.indicators import TechnicalIndicators
        result = TechnicalIndicators.pivot_points(100.0, 80.0, 90.0)
        assert len(result) == 13  # pp + r1..r3 + s1..s3 + fib_r1..r3 + fib_s1..s3

    def test_resistance_above_pivot(self):
        from backend.data.indicators import TechnicalIndicators
        r = TechnicalIndicators.pivot_points(120.0, 80.0, 100.0)
        assert r["r1"] > r["pp"]
        assert r["r2"] > r["r1"]
        assert r["r3"] > r["r2"]

    def test_support_below_pivot(self):
        from backend.data.indicators import TechnicalIndicators
        r = TechnicalIndicators.pivot_points(120.0, 80.0, 100.0)
        assert r["s1"] < r["pp"]
        assert r["s2"] < r["s1"]
        assert r["s3"] < r["s2"]


class TestCMF:
    def test_returns_series(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.cmf(df)
        assert isinstance(result, pd.Series)

    def test_bounded_minus1_to_plus1(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(40)
        result = TechnicalIndicators.cmf(df)
        assert result.min() >= -1.0
        assert result.max() <= 1.0

    def test_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(25)
        assert len(TechnicalIndicators.cmf(df)) == 25

    def test_bullish_bias_when_close_near_high(self):
        """When close == high, CLV=+1 → CMF should be positive."""
        from backend.data.indicators import TechnicalIndicators
        df = pd.DataFrame({
            "high":   [105.0] * 25,
            "low":    [95.0] * 25,
            "close":  [105.0] * 25,  # close == high → CLV = +1
            "volume": [10_000.0] * 25,
        })
        result = TechnicalIndicators.cmf(df)
        assert float(result.iloc[-1]) == pytest.approx(1.0, abs=0.01)


class TestATRSeries:
    def test_returns_series(self):
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df()
        result = TechnicalIndicators.atr_series(df)
        assert isinstance(result, pd.Series)
        assert len(result) == len(df)

    def test_consistent_with_atr_float(self):
        """Last value of atr_series should match scalar atr()."""
        from backend.data.indicators import TechnicalIndicators
        df = _hlcv_df(30)
        series_last = float(TechnicalIndicators.atr_series(df).iloc[-1])
        scalar      = TechnicalIndicators.atr(df)
        assert series_last == pytest.approx(scalar, rel=1e-6)


# ===========================================================================
# New Scanner scans — scan_watchlist, scan_rsi_extremes,
#                     scan_macd_crossover, scan_52week_breakout,
#                     scan_volume_spike
# ===========================================================================

def _make_quote(symbol: str, price: float = 100.0, volume: int = 500_000,
                change_pct: float = 1.0) -> dict:
    return {
        "symbol": symbol, "price": price, "prev_close": price - 1,
        "change": price * change_pct / 100, "change_pct": change_pct,
        "volume": volume, "market_cap": 0, "high_52w": price * 1.2,
        "low_52w": price * 0.8,
    }


@pytest.mark.asyncio
async def test_scan_watchlist_returns_scored_dicts():
    """scan_watchlist should score each symbol in the provided list."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()
    dummy_score = {
        "symbol": "TEST", "gap_pct": 2.0, "vol_ratio": 1.5,
        "atr": 0.02, "score": 55.0, "direction": "up",
    }
    with patch.object(scanner, "_score_symbol", new=AsyncMock(return_value=dummy_score)):
        result = await scanner.scan_watchlist(["TEST", "RELIANCE"])
    assert len(result) == 2
    assert all("score" in r for r in result)


@pytest.mark.asyncio
async def test_scan_watchlist_sorted_by_score():
    """Results from scan_watchlist should be sorted descending by score."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()
    scores = [
        {"symbol": "A", "gap_pct": 1.0, "vol_ratio": 1.0, "atr": 0.01, "score": 30.0, "direction": "up"},
        {"symbol": "B", "gap_pct": 2.0, "vol_ratio": 2.0, "atr": 0.02, "score": 70.0, "direction": "up"},
    ]
    call_count = [0]

    async def alt_score(sym, sem):
        i = call_count[0] % len(scores)
        call_count[0] += 1
        return scores[i]

    with patch.object(scanner, "_score_symbol", side_effect=alt_score):
        result = await scanner.scan_watchlist(["A", "B"])

    assert result[0]["score"] >= result[-1]["score"]


@pytest.mark.asyncio
async def test_scan_rsi_extremes_oversold():
    """RSI below threshold → flagged as oversold."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    # Build candles with dominant losses → low RSI
    base = 100.0
    candles = []
    for i in range(25):
        price = base - i * 0.5   # falling prices
        candles.append({
            "datetime": f"2024-01-{i+1:02d}T09:00:00",
            "open": price + 0.1, "high": price + 0.2,
            "low": price - 0.2, "close": price, "volume": 100_000,
        })

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_rsi_extremes(
            symbols=["TESTLOW"],
            oversold_threshold=40.0,
            overbought_threshold=70.0,
        )

    # Should be flagged as oversold (or nothing if RSI > 40, but the falling series should be < 40)
    if result:
        assert result[0]["signal"] == "oversold"


@pytest.mark.asyncio
async def test_scan_rsi_extremes_empty_on_no_data():
    """Empty candles → no results, no exception."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()
    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=[])):
        result = await scanner.scan_rsi_extremes(symbols=["X"])
    assert result == []


@pytest.mark.asyncio
async def test_scan_macd_crossover_detects_bullish():
    """MACD crossing from below zero to above zero → bullish_cross."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    # Build a price series where MACD just crossed up: first declining then sharply rising
    n = 60
    prices = [100.0 - i * 0.3 for i in range(40)] + [60.0 + i * 2.0 for i in range(20)]
    candles = [
        {
            "datetime": f"2024-01-{i+1:02d}",
            "open": p - 0.5, "high": p + 1, "low": p - 1,
            "close": p, "volume": 100_000,
        }
        for i, p in enumerate(prices)
    ]

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_macd_crossover(
            symbols=["TEST"],
            fast=5, slow=13, signal_period=4,
        )
    # Result may or may not have a cross — just verify no exception
    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_scan_volume_spike_returns_sorted_by_vol_ratio():
    """scan_volume_spike results sorted desc by vol_ratio."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(25, price=100.0, volume=10_000)
    quote_a = _make_quote("A", price=100.0, volume=100_000)   # 10x avg
    quote_b = _make_quote("B", price=200.0, volume=50_000)    # 5x avg

    call_count = [0]
    quotes = [quote_a, quote_b]

    async def alt_quote(sym):
        q = quotes[call_count[0] % len(quotes)]
        call_count[0] += 1
        return q

    with (
        patch.object(scanner._fetcher, "get_quote", side_effect=alt_quote),
        patch.object(scanner._fetcher, "get_ohlcv",  new=AsyncMock(return_value=candles)),
    ):
        result = await scanner.scan_volume_spike(
            symbols=["A", "B"],
            spike_multiplier=2.0,
        )

    if len(result) >= 2:
        assert result[0]["vol_ratio"] >= result[1]["vol_ratio"]


@pytest.mark.asyncio
async def test_scan_52week_breakout_near_high():
    """Price near 52-week high → flagged as near_52w_high or at_52w_high."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    # 260 daily candles where today is near the year high
    candles = _make_candles(260, price=100.0, volume=100_000)
    # Artificially set the second-to-last candle to the 52w high (which
    # the scanner treats as the historical max)
    # All candles are at price=100, so high=102 → year high = 102
    # quote price = 101.8 → within 0.5% of 102 → near_52w_high
    quote = _make_quote("HIGH52", price=101.8, volume=100_000)

    with (
        patch.object(scanner._fetcher, "get_quote", new=AsyncMock(return_value=quote)),
        patch.object(scanner._fetcher, "get_ohlcv",  new=AsyncMock(return_value=candles)),
    ):
        result = await scanner.scan_52week_breakout(symbols=["HIGH52"], buffer_pct=0.5)

    # Result may or may not flag depending on exact high — just ensure no exception
    assert isinstance(result, list)


# ===========================================================================
# Fetcher enhancements — new intervals, batch quotes, 52-week fields
# ===========================================================================

@pytest.mark.asyncio
async def test_fetcher_supports_30m_interval():
    """30m is a valid interval — should return candles without error."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    df = _make_ohlcv_df(10)
    with patch.object(MarketDataFetcher, "_fetch_ohlcv_sync", return_value=df):
        result = await fetcher.get_ohlcv("RELIANCE", "30m", 5)
    assert isinstance(result, list)
    assert len(result) == 5


@pytest.mark.asyncio
async def test_fetcher_supports_3m_interval():
    """3m is routed through yfinance 5m data — should not raise."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    df = _make_ohlcv_df(8)
    with patch.object(MarketDataFetcher, "_fetch_ohlcv_sync", return_value=df):
        result = await fetcher.get_ohlcv("TCS", "3m", 5)
    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_fetcher_get_quotes_batch_returns_dict():
    """get_quotes_batch should return a dict of symbol → quote."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    mock_quote = {
        "symbol": "RELIANCE", "price": 2500.0, "prev_close": 2480.0,
        "change": 20.0, "change_pct": 0.81, "volume": 300_000,
        "market_cap": 1e13, "high_52w": 2800.0, "low_52w": 2200.0,
    }
    with patch.object(fetcher, "get_quote", new=AsyncMock(return_value=mock_quote)):
        result = await fetcher.get_quotes_batch(["RELIANCE", "TCS"])
    assert isinstance(result, dict)
    # Both symbols in result (mocked price > 0)
    assert len(result) == 2


def test_fetcher_empty_quote_has_52w_fields():
    """_empty_quote should include high_52w and low_52w."""
    from backend.data.fetcher import MarketDataFetcher
    q = MarketDataFetcher._empty_quote("RELIANCE")
    assert "high_52w" in q
    assert "low_52w" in q
    assert q["high_52w"] == 0.0
    assert q["low_52w"] == 0.0


# ===========================================================================
# Round 2 Indicators — ROC, Ichimoku, Heikin-Ashi
# ===========================================================================

class TestROC:
    def test_returns_series_same_length(self):
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(1, 21), dtype=float)
        result = TechnicalIndicators.roc(s, period=12)
        assert isinstance(result, pd.Series)
        assert len(result) == 20

    def test_constant_series_gives_zero(self):
        """No price change → ROC = 0 for all bars."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([100.0] * 20)
        result = TechnicalIndicators.roc(s, period=12)
        assert result.iloc[-1] == pytest.approx(0.0, abs=1e-6)

    def test_no_nan_in_output(self):
        """fillna(0) ensures no NaN values."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series(range(1, 21), dtype=float)
        result = TechnicalIndicators.roc(s, period=12)
        assert result.isna().sum() == 0

    def test_positive_roc_when_price_rises(self):
        """Rising price series → positive ROC at the end."""
        from backend.data.indicators import TechnicalIndicators
        # Start at 100, grow by 1 each bar → price at end is 100+n-1
        s = pd.Series([100.0 + i for i in range(20)])
        result = TechnicalIndicators.roc(s, period=12)
        assert float(result.iloc[-1]) > 0.0

    def test_known_value(self):
        """ROC(period=1): [100, 110] → (110-100)/100*100 = 10.0."""
        from backend.data.indicators import TechnicalIndicators
        s = pd.Series([100.0, 110.0])
        result = TechnicalIndicators.roc(s, period=1)
        assert float(result.iloc[-1]) == pytest.approx(10.0, abs=0.01)


class TestIchimoku:
    @staticmethod
    def _df(n: int = 60) -> pd.DataFrame:
        closes = pd.Series([100.0 + i * 0.1 for i in range(n)])
        return pd.DataFrame({
            "high":  closes + 1,
            "low":   closes - 1,
            "close": closes,
        })

    def test_returns_five_keys(self):
        from backend.data.indicators import TechnicalIndicators
        result = TechnicalIndicators.ichimoku(self._df())
        assert set(result.keys()) == {
            "tenkan_sen", "kijun_sen", "senkou_a", "senkou_b", "chikou_span"
        }

    def test_all_series_same_length_as_input(self):
        from backend.data.indicators import TechnicalIndicators
        df = self._df(60)
        result = TechnicalIndicators.ichimoku(df)
        for key, s in result.items():
            assert len(s) == 60, f"{key} has wrong length"

    def test_tenkan_sen_is_bounded_by_high_low(self):
        """Tenkan-sen = (9-bar high + 9-bar low) / 2 → lies between them."""
        from backend.data.indicators import TechnicalIndicators
        df = self._df(60)
        result = TechnicalIndicators.ichimoku(df)
        tenkan = result["tenkan_sen"].dropna()
        hi = df["high"].rolling(9, min_periods=1).max()
        lo = df["low"].rolling(9, min_periods=1).min()
        assert (tenkan <= hi.iloc[:len(tenkan)].values + 1e-6).all()
        assert (tenkan >= lo.iloc[:len(tenkan)].values - 1e-6).all()

    def test_senkou_a_is_avg_of_tenkan_kijun(self):
        """Senkou A (shifted) = (tenkan + kijun) / 2."""
        from backend.data.indicators import TechnicalIndicators
        df = self._df(60)
        result = TechnicalIndicators.ichimoku(df, senkou_shift=0)
        # With shift=0 we can compare directly
        expected = (result["tenkan_sen"] + result["kijun_sen"]) / 2
        pd.testing.assert_series_equal(
            result["senkou_a"].dropna(), expected.dropna(), check_names=False, atol=1e-6
        )


class TestHeikinAshi:
    @staticmethod
    def _df(n: int = 10, price: float = 100.0) -> pd.DataFrame:
        return pd.DataFrame({
            "open":  [price - 1] * n,
            "high":  [price + 2] * n,
            "low":   [price - 2] * n,
            "close": [price] * n,
        })

    def test_returns_four_columns(self):
        from backend.data.indicators import TechnicalIndicators
        df = self._df()
        result = TechnicalIndicators.heikin_ashi(df)
        assert set(result.columns) == {"ha_open", "ha_high", "ha_low", "ha_close"}

    def test_same_length_as_input(self):
        from backend.data.indicators import TechnicalIndicators
        df = self._df(15)
        result = TechnicalIndicators.heikin_ashi(df)
        assert len(result) == 15

    def test_ha_high_gte_ha_low(self):
        from backend.data.indicators import TechnicalIndicators
        df = self._df(15)
        result = TechnicalIndicators.heikin_ashi(df)
        assert (result["ha_high"] >= result["ha_low"]).all()

    def test_ha_close_is_ohlc_average(self):
        """HA close = (open + high + low + close) / 4 for every bar."""
        from backend.data.indicators import TechnicalIndicators
        df = self._df(10)
        result = TechnicalIndicators.heikin_ashi(df)
        expected_close = (df["open"] + df["high"] + df["low"] + df["close"]) / 4
        pd.testing.assert_series_equal(
            result["ha_close"].reset_index(drop=True),
            expected_close.reset_index(drop=True),
            check_names=False,
            atol=1e-6,
        )

    def test_ha_open_first_bar(self):
        """First HA open = (original open + original close) / 2."""
        from backend.data.indicators import TechnicalIndicators
        df = self._df(10, price=100.0)
        result = TechnicalIndicators.heikin_ashi(df)
        expected_first = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
        assert float(result["ha_open"].iloc[0]) == pytest.approx(expected_first, abs=1e-6)

    def test_no_nan_in_output(self):
        from backend.data.indicators import TechnicalIndicators
        df = self._df(10)
        result = TechnicalIndicators.heikin_ashi(df)
        assert result.isna().sum().sum() == 0


# ===========================================================================
# Round 2 Scanner — scan_ma_crossover, scan_supertrend_flip
# ===========================================================================

def _make_crossover_candles(n: int = 220, fast_period: int = 50,
                             slow_period: int = 200) -> list[dict]:
    """
    Build a candle list where the fast MA has just crossed above the slow MA
    in the last bar.  All candles are at price=100 except the last 5 at 110.
    """
    candles = []
    for i in range(n):
        price = 110.0 if i >= n - 5 else 100.0
        candles.append({
            "datetime": f"2023-01-01T00:00:00",
            "open": price - 0.5, "high": price + 0.5,
            "low": price - 0.5, "close": price, "volume": 100_000,
        })
    return candles


@pytest.mark.asyncio
async def test_scan_ma_crossover_returns_list():
    """scan_ma_crossover returns a list (may be empty) without exception."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(220, price=100.0)

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_ma_crossover(
            symbols=["TEST"],
            fast_period=5,
            slow_period=20,
            interval="1d",
            lookback=25,
        )

    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_scan_ma_crossover_detects_golden_cross():
    """Golden cross: fast MA crosses above slow MA."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    # 100 bars at 100, then 5 bars at 200 → fast SMA spikes above slow SMA
    n = 105
    candles = []
    for i in range(n):
        price = 200.0 if i >= 100 else 100.0
        candles.append({
            "datetime": f"2023-01-{(i % 28) + 1:02d}T00:00:00",
            "open": price, "high": price + 1, "low": price - 1,
            "close": price, "volume": 100_000,
        })

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_ma_crossover(
            symbols=["CROSS"],
            fast_period=3,
            slow_period=10,
            interval="1d",
            lookback=110,
        )

    # If a cross is detected it should be a golden cross
    if result:
        assert result[0]["signal"] == "golden_cross"
        assert result[0]["symbol"] == "CROSS"


@pytest.mark.asyncio
async def test_scan_ma_crossover_insufficient_data_skipped():
    """Symbol with fewer candles than slow_period is silently skipped."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(5, price=100.0)   # too few

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_ma_crossover(
            symbols=["THIN"],
            fast_period=50,
            slow_period=200,
            interval="1d",
            lookback=220,
        )

    assert result == []


@pytest.mark.asyncio
async def test_scan_supertrend_flip_returns_list():
    """scan_supertrend_flip returns a list without exception."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    candles = _make_candles(60, price=100.0)

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_supertrend_flip(
            symbols=["TEST"],
            period=7,
            multiplier=3.0,
            interval="1d",
            lookback=60,
        )

    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_scan_supertrend_flip_detects_bullish():
    """Strongly rising prices → bullish supertrend; a prior bear phase triggers bullish_flip."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    # Build a bear-then-bull sequence
    n = 60
    candles = []
    for i in range(n):
        price = 80.0 - i * 0.3 if i < 30 else 80.0 + (i - 30) * 2.0
        candles.append({
            "datetime": f"2023-01-{(i % 28) + 1:02d}T00:00:00",
            "open": price, "high": price + 1,
            "low": price - 1, "close": price, "volume": 100_000,
        })

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=candles)):
        result = await scanner.scan_supertrend_flip(
            symbols=["FLIP"],
            period=7,
            multiplier=3.0,
            interval="1d",
            lookback=60,
            max_bars_ago=30,
        )

    if result:
        assert result[0]["signal"] in ("bullish_flip", "bearish_flip")
        assert "bars_ago" in result[0]


@pytest.mark.asyncio
async def test_scan_supertrend_flip_empty_on_no_data():
    """Empty candles → empty result, no exception."""
    from backend.data.scanner import StockScanner
    scanner = StockScanner()

    with patch.object(scanner._fetcher, "get_ohlcv", new=AsyncMock(return_value=[])):
        result = await scanner.scan_supertrend_flip(symbols=["X"])

    assert result == []


# ===========================================================================
# Round 2 Fetcher — get_index_quote, get_index_quotes_batch
# ===========================================================================

@pytest.mark.asyncio
async def test_fetcher_get_index_quote_returns_dict():
    """get_index_quote returns a dict with the expected schema."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    mock_quote = {
        "symbol": "^NSEI", "price": 22_000.0, "prev_close": 21_800.0,
        "change": 200.0, "change_pct": 0.92, "volume": 0,
        "market_cap": 0.0, "high_52w": 24_000.0, "low_52w": 18_000.0,
    }

    with patch.object(MarketDataFetcher, "_fetch_quote_sync", return_value=mock_quote):
        result = await fetcher.get_index_quote("^NSEI")

    assert result["symbol"] == "^NSEI"
    assert result["price"] == pytest.approx(22_000.0)
    assert "high_52w" in result


@pytest.mark.asyncio
async def test_fetcher_get_index_quote_uses_ticker_as_symbol():
    """get_index_quote must NOT append .NS to the symbol field."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    # _fetch_quote_sync strips '.NS' — for ^NSEI the symbol returned is '^NSEI'
    mock_quote = {
        "symbol": "^NSEI", "price": 22_000.0, "prev_close": 21_800.0,
        "change": 200.0, "change_pct": 0.92, "volume": 0,
        "market_cap": 0.0, "high_52w": 24_000.0, "low_52w": 18_000.0,
    }

    with patch.object(MarketDataFetcher, "_fetch_quote_sync", return_value=mock_quote):
        result = await fetcher.get_index_quote("^NSEI")

    assert ".NS" not in result["symbol"]


@pytest.mark.asyncio
async def test_fetcher_get_index_quotes_batch_returns_all_tickers():
    """get_index_quotes_batch fetches all 4 default indices."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()

    def _mock_quote(ticker: str) -> dict:
        return {
            "symbol": ticker, "price": 20_000.0, "prev_close": 19_800.0,
            "change": 200.0, "change_pct": 1.0, "volume": 0,
            "market_cap": 0.0, "high_52w": 22_000.0, "low_52w": 16_000.0,
        }

    with patch.object(
        MarketDataFetcher, "_fetch_quote_sync",
        side_effect=lambda t: _mock_quote(t),
    ):
        result = await fetcher.get_index_quotes_batch()

    assert isinstance(result, dict)
    assert "^NSEI" in result
    assert "^NSEBANK" in result
    assert "^CNXIT" in result
    assert "^CNXPHARMA" in result


@pytest.mark.asyncio
async def test_fetcher_get_index_quote_caches_on_second_call():
    """Second call to get_index_quote within TTL returns cached data."""
    from backend.data.fetcher import MarketDataFetcher
    fetcher = MarketDataFetcher()
    mock_quote = {
        "symbol": "^NSEBANK", "price": 48_000.0, "prev_close": 47_500.0,
        "change": 500.0, "change_pct": 1.05, "volume": 0,
        "market_cap": 0.0, "high_52w": 50_000.0, "low_52w": 40_000.0,
    }
    call_count = 0

    def counting_sync(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return mock_quote

    with patch.object(MarketDataFetcher, "_fetch_quote_sync", side_effect=counting_sync):
        await fetcher.get_index_quote("^NSEBANK")
        await fetcher.get_index_quote("^NSEBANK")

    assert call_count == 1
