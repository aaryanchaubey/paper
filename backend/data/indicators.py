"""
Technical Indicators — pure pandas/numpy implementations.

All methods are static so callers can use TechnicalIndicators directly
without instantiation. No external TA library required.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


class TechnicalIndicators:
    """Collection of common technical analysis indicators."""

    # ------------------------------------------------------------------
    # Moving averages
    # ------------------------------------------------------------------

    @staticmethod
    def sma(series: pd.Series, period: int) -> pd.Series:
        """Simple Moving Average."""
        return series.rolling(window=period, min_periods=1).mean()

    @staticmethod
    def ema(series: pd.Series, period: int) -> pd.Series:
        """Exponential Moving Average (Wilder smoothing: adjust=False)."""
        return series.ewm(span=period, adjust=False).mean()

    # ------------------------------------------------------------------
    # Momentum
    # ------------------------------------------------------------------

    @staticmethod
    def rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """
        Relative Strength Index using Wilder's smoothed moving average.

        Values range from 0–100:
          > 70  → overbought
          < 30  → oversold
        """
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        # Wilder's EMA (equivalent to alpha = 1/period)
        avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()

        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)  # neutral fill on initial NaN

    @staticmethod
    def stochastic(
        df: pd.DataFrame,
        k_period: int = 14,
        d_period: int = 3,
    ) -> dict[str, pd.Series]:
        """
        Stochastic Oscillator (%K and %D).

        df must have columns: high, low, close (case-insensitive).

        Returns:
            {
                "k": raw %K series (0–100),
                "d": smoothed %D series (SMA of %K),
            }

        Interpretation:
          > 80 → overbought
          < 20 → oversold
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        lowest_low   = df["low"].rolling(window=k_period, min_periods=1).min()
        highest_high = df["high"].rolling(window=k_period, min_periods=1).max()

        denom = (highest_high - lowest_low).replace(0, np.nan)
        k = ((df["close"] - lowest_low) / denom * 100).fillna(50)
        d = k.rolling(window=d_period, min_periods=1).mean()
        return {"k": k, "d": d}

    @staticmethod
    def cci(df: pd.DataFrame, period: int = 20) -> pd.Series:
        """
        Commodity Channel Index.

        df must have columns: high, low, close (case-insensitive).

        Interpretation:
          > +100 → overbought / strong uptrend
          < -100 → oversold  / strong downtrend
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        typical = (df["high"] + df["low"] + df["close"]) / 3
        sma_tp  = typical.rolling(window=period, min_periods=1).mean()
        mad     = typical.rolling(window=period, min_periods=1).apply(
            lambda x: np.mean(np.abs(x - np.mean(x))), raw=True
        )
        return ((typical - sma_tp) / (0.015 * mad.replace(0, np.nan))).fillna(0)

    @staticmethod
    def williams_r(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Williams %R momentum oscillator.

        df must have columns: high, low, close (case-insensitive).
        Values range from -100 to 0:
          > -20 → overbought
          < -80 → oversold
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        highest_high = df["high"].rolling(window=period, min_periods=1).max()
        lowest_low   = df["low"].rolling(window=period, min_periods=1).min()

        denom = (highest_high - lowest_low).replace(0, np.nan)
        wr = ((highest_high - df["close"]) / denom * -100).fillna(-50)
        return wr

    @staticmethod
    def mfi(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Money Flow Index — volume-weighted RSI.

        df must have columns: high, low, close, volume (case-insensitive).
        Values range 0–100:
          > 80 → overbought
          < 20 → oversold
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        typical = (df["high"] + df["low"] + df["close"]) / 3
        raw_mf  = typical * df["volume"]

        pos_mf = raw_mf.where(typical > typical.shift(1), 0.0)
        neg_mf = raw_mf.where(typical < typical.shift(1), 0.0)

        pos_sum = pos_mf.rolling(window=period, min_periods=1).sum()
        neg_sum = neg_mf.rolling(window=period, min_periods=1).sum()

        mfr = pos_sum / neg_sum.replace(0, np.nan)
        mfi = 100 - (100 / (1 + mfr))
        return mfi.fillna(50)

    # ------------------------------------------------------------------
    # Volatility
    # ------------------------------------------------------------------

    @staticmethod
    def atr(df: pd.DataFrame, period: int = 14) -> float:
        """
        Average True Range (most recent value).

        df must have columns: High, Low, Close (or high, low, close).
        Returns the last ATR value as a float.
        """
        # Normalise column names to lower-case for flexibility
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        high  = df["high"]
        low   = df["low"]
        close = df["close"]

        prev_close = close.shift(1)
        tr = pd.concat(
            [
                high - low,
                (high - prev_close).abs(),
                (low  - prev_close).abs(),
            ],
            axis=1,
        ).max(axis=1)

        atr_series = tr.ewm(alpha=1 / period, adjust=False).mean()
        last = atr_series.iloc[-1]
        return float(last) if not np.isnan(last) else 0.0

    @staticmethod
    def atr_series(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Average True Range as a full Series (for Supertrend / Keltner).

        df must have columns: high, low, close (case-insensitive).
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        prev_close = df["close"].shift(1)
        tr = pd.concat(
            [
                df["high"] - df["low"],
                (df["high"] - prev_close).abs(),
                (df["low"]  - prev_close).abs(),
            ],
            axis=1,
        ).max(axis=1)
        return tr.ewm(alpha=1 / period, adjust=False).mean()

    @staticmethod
    def bollinger_bands(
        series: pd.Series,
        period: int = 20,
        std_dev: float = 2.0,
    ) -> dict[str, pd.Series]:
        """
        Bollinger Bands.

        Returns:
            {
                "upper":  upper band series,
                "middle": SMA series,
                "lower":  lower band series,
            }
        """
        middle = series.rolling(window=period, min_periods=1).mean()
        std    = series.rolling(window=period, min_periods=1).std(ddof=0)
        upper  = middle + std_dev * std
        lower  = middle - std_dev * std
        return {"upper": upper, "middle": middle, "lower": lower}

    @staticmethod
    def keltner_channels(
        df: pd.DataFrame,
        ema_period: int = 20,
        atr_period: int = 10,
        multiplier: float = 2.0,
    ) -> dict[str, pd.Series]:
        """
        Keltner Channels — ATR-based volatility envelope around EMA.

        df must have columns: high, low, close (case-insensitive).

        Returns:
            {
                "upper":  upper channel,
                "middle": EMA of close,
                "lower":  lower channel,
            }

        Squeeze signal: Bollinger Bands inside Keltner → low volatility breakout pending.
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        middle = df["close"].ewm(span=ema_period, adjust=False).mean()
        atr    = TechnicalIndicators.atr_series(df, period=atr_period)
        upper  = middle + multiplier * atr
        lower  = middle - multiplier * atr
        return {"upper": upper, "middle": middle, "lower": lower}

    @staticmethod
    def donchian_channels(
        df: pd.DataFrame,
        period: int = 20,
    ) -> dict[str, pd.Series]:
        """
        Donchian Channels — highest-high / lowest-low over a rolling window.

        df must have columns: high, low (case-insensitive).

        Returns:
            {
                "upper":  highest high over `period` bars,
                "lower":  lowest low over `period` bars,
                "middle": midpoint of upper and lower,
            }

        Used for breakout detection (ORB strategy extension).
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        upper  = df["high"].rolling(window=period, min_periods=1).max()
        lower  = df["low"].rolling(window=period, min_periods=1).min()
        middle = (upper + lower) / 2
        return {"upper": upper, "middle": middle, "lower": lower}

    # ------------------------------------------------------------------
    # Trend
    # ------------------------------------------------------------------

    @staticmethod
    def macd(
        series: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
    ) -> dict[str, pd.Series]:
        """
        MACD — Moving Average Convergence Divergence.

        Returns:
            {
                "macd":      MACD line (fast EMA - slow EMA),
                "signal":    signal line (EMA of MACD),
                "histogram": MACD - signal,
            }
        """
        ema_fast  = series.ewm(span=fast,   adjust=False).mean()
        ema_slow  = series.ewm(span=slow,   adjust=False).mean()
        macd_line = ema_fast - ema_slow
        sig_line  = macd_line.ewm(span=signal, adjust=False).mean()
        histogram = macd_line - sig_line
        return {"macd": macd_line, "signal": sig_line, "histogram": histogram}

    @staticmethod
    def adx(
        df: pd.DataFrame,
        period: int = 14,
    ) -> dict[str, pd.Series]:
        """
        Average Directional Index with +DI and -DI.

        df must have columns: high, low, close (case-insensitive).

        Returns:
            {
                "adx":  ADX line  (trend strength, 0–100),
                "di_plus":  +DI (upward directional movement),
                "di_minus": -DI (downward directional movement),
            }

        Interpretation:
          ADX > 25 → trending market
          ADX < 20 → ranging market
          +DI > -DI and ADX rising → uptrend confirmed
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        high  = df["high"]
        low   = df["low"]
        close = df["close"]

        # True Range
        prev_close = close.shift(1)
        tr = pd.concat(
            [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
            axis=1,
        ).max(axis=1)

        # Directional Movement
        up_move   = high - high.shift(1)
        down_move = low.shift(1) - low

        pos_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
        neg_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

        # Wilder smoothing
        atr14    = tr.ewm(alpha=1 / period, adjust=False).mean()
        pos_di14 = pos_dm.ewm(alpha=1 / period, adjust=False).mean()
        neg_di14 = neg_dm.ewm(alpha=1 / period, adjust=False).mean()

        di_plus  = (pos_di14 / atr14.replace(0, np.nan) * 100).fillna(0)
        di_minus = (neg_di14 / atr14.replace(0, np.nan) * 100).fillna(0)

        dx_denom = (di_plus + di_minus).replace(0, np.nan)
        dx  = ((di_plus - di_minus).abs() / dx_denom * 100).fillna(0)
        adx = dx.ewm(alpha=1 / period, adjust=False).mean()

        return {"adx": adx, "di_plus": di_plus, "di_minus": di_minus}

    @staticmethod
    def supertrend(
        df: pd.DataFrame,
        period: int = 7,
        multiplier: float = 3.0,
    ) -> dict[str, pd.Series]:
        """
        Supertrend indicator — ATR-based trailing stop that flips on trend change.

        df must have columns: high, low, close (case-insensitive).

        Returns:
            {
                "supertrend": the Supertrend line values,
                "direction":  +1 for uptrend (bullish), -1 for downtrend (bearish),
            }

        Signal: price crosses above supertrend → BUY; below → SELL.
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        hl2  = (df["high"] + df["low"]) / 2
        atr  = TechnicalIndicators.atr_series(df, period=period)
        close = df["close"]

        upper_basic = hl2 + multiplier * atr
        lower_basic = hl2 - multiplier * atr

        n = len(df)
        upper_band = upper_basic.copy()
        lower_band = lower_basic.copy()
        supertrend = pd.Series(np.nan, index=df.index)
        direction  = pd.Series(1, index=df.index)

        for i in range(1, n):
            # Upper band
            if upper_basic.iloc[i] < upper_band.iloc[i - 1] or close.iloc[i - 1] > upper_band.iloc[i - 1]:
                upper_band.iloc[i] = upper_basic.iloc[i]
            else:
                upper_band.iloc[i] = upper_band.iloc[i - 1]

            # Lower band
            if lower_basic.iloc[i] > lower_band.iloc[i - 1] or close.iloc[i - 1] < lower_band.iloc[i - 1]:
                lower_band.iloc[i] = lower_basic.iloc[i]
            else:
                lower_band.iloc[i] = lower_band.iloc[i - 1]

            # Direction
            prev_dir = direction.iloc[i - 1]
            if prev_dir == -1 and close.iloc[i] > upper_band.iloc[i]:
                direction.iloc[i] = 1
            elif prev_dir == 1 and close.iloc[i] < lower_band.iloc[i]:
                direction.iloc[i] = -1
            else:
                direction.iloc[i] = prev_dir

            supertrend.iloc[i] = lower_band.iloc[i] if direction.iloc[i] == 1 else upper_band.iloc[i]

        # Fill first row
        supertrend.iloc[0] = lower_band.iloc[0]

        return {"supertrend": supertrend, "direction": direction}

    @staticmethod
    def parabolic_sar(
        df: pd.DataFrame,
        af_start: float = 0.02,
        af_step: float = 0.02,
        af_max: float = 0.20,
    ) -> dict[str, pd.Series]:
        """
        Parabolic SAR (Stop and Reverse).

        df must have columns: high, low (case-insensitive).

        Returns:
            {
                "sar":       SAR values,
                "direction": +1 for uptrend, -1 for downtrend,
            }

        Signal: price crosses below SAR → sell / reverse short;
                price crosses above SAR → buy / reverse long.
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        high  = df["high"].values
        low   = df["low"].values
        n     = len(df)

        sar   = np.zeros(n)
        ep    = np.zeros(n)       # extreme point
        af    = np.zeros(n)       # acceleration factor
        bull  = np.ones(n, dtype=int)  # 1 = uptrend, -1 = downtrend

        # Initialise
        sar[0]  = low[0]
        ep[0]   = high[0]
        af[0]   = af_start
        bull[0] = 1

        for i in range(1, n):
            prev_sar  = sar[i - 1]
            prev_ep   = ep[i - 1]
            prev_af   = af[i - 1]
            prev_bull = bull[i - 1]

            # Compute new SAR
            new_sar = prev_sar + prev_af * (prev_ep - prev_sar)

            if prev_bull == 1:
                # In uptrend: SAR must be below last two lows
                new_sar = min(new_sar, low[i - 1])
                if i >= 2:
                    new_sar = min(new_sar, low[i - 2])
                if low[i] < new_sar:
                    # Flip to downtrend
                    bull[i] = -1
                    sar[i]  = prev_ep
                    ep[i]   = low[i]
                    af[i]   = af_start
                else:
                    bull[i] = 1
                    sar[i]  = new_sar
                    if high[i] > prev_ep:
                        ep[i] = high[i]
                        af[i] = min(prev_af + af_step, af_max)
                    else:
                        ep[i] = prev_ep
                        af[i] = prev_af
            else:
                # In downtrend: SAR must be above last two highs
                new_sar = max(new_sar, high[i - 1])
                if i >= 2:
                    new_sar = max(new_sar, high[i - 2])
                if high[i] > new_sar:
                    # Flip to uptrend
                    bull[i] = 1
                    sar[i]  = prev_ep
                    ep[i]   = high[i]
                    af[i]   = af_start
                else:
                    bull[i] = -1
                    sar[i]  = new_sar
                    if low[i] < prev_ep:
                        ep[i] = low[i]
                        af[i] = min(prev_af + af_step, af_max)
                    else:
                        ep[i] = prev_ep
                        af[i] = prev_af

        return {
            "sar":       pd.Series(sar, index=df.index),
            "direction": pd.Series(bull, index=df.index),
        }

    @staticmethod
    def pivot_points(
        prev_high: float,
        prev_low: float,
        prev_close: float,
    ) -> dict[str, float]:
        """
        Classic Pivot Points with Fibonacci extension levels.

        Args:
            prev_high:  previous session's high
            prev_low:   previous session's low
            prev_close: previous session's close

        Returns dict with keys:
            pp            – pivot point
            r1, r2, r3    – resistance levels
            s1, s2, s3    – support levels
            fib_r1, fib_r2, fib_r3  – Fibonacci resistance
            fib_s1, fib_s2, fib_s3  – Fibonacci support
        """
        pp = (prev_high + prev_low + prev_close) / 3
        rng = prev_high - prev_low

        # Classic levels
        r1 = 2 * pp - prev_low
        s1 = 2 * pp - prev_high
        r2 = pp + rng
        s2 = pp - rng
        r3 = r1 + rng
        s3 = s1 - rng

        # Fibonacci levels
        fib_r1 = pp + 0.382 * rng
        fib_r2 = pp + 0.618 * rng
        fib_r3 = pp + 1.000 * rng
        fib_s1 = pp - 0.382 * rng
        fib_s2 = pp - 0.618 * rng
        fib_s3 = pp - 1.000 * rng

        return {
            "pp": round(pp, 2),
            "r1": round(r1, 2), "r2": round(r2, 2), "r3": round(r3, 2),
            "s1": round(s1, 2), "s2": round(s2, 2), "s3": round(s3, 2),
            "fib_r1": round(fib_r1, 2), "fib_r2": round(fib_r2, 2), "fib_r3": round(fib_r3, 2),
            "fib_s1": round(fib_s1, 2), "fib_s2": round(fib_s2, 2), "fib_s3": round(fib_s3, 2),
        }

    # ------------------------------------------------------------------
    # Volume-price
    # ------------------------------------------------------------------

    @staticmethod
    def vwap(df: pd.DataFrame) -> pd.Series:
        """
        Volume Weighted Average Price.

        df must have columns: High, Low, Close, Volume (or lower-case).
        Computes cumulative VWAP from the start of the provided DataFrame
        (intended for intraday data starting at market open each day).
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        typical_price = (df["high"] + df["low"] + df["close"]) / 3
        cum_tp_vol = (typical_price * df["volume"]).cumsum()
        cum_vol    = df["volume"].cumsum()
        return cum_tp_vol / cum_vol.replace(0, np.nan)

    @staticmethod
    def obv(df: pd.DataFrame) -> pd.Series:
        """
        On Balance Volume — cumulative volume flow indicator.

        df must have columns: close, volume (case-insensitive).

        OBV rises when price closes up (accumulation) and falls when price
        closes down (distribution).  Divergence between OBV and price is a
        leading reversal signal.
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        direction = np.sign(df["close"].diff()).fillna(0)
        return (direction * df["volume"]).cumsum()

    @staticmethod
    def roc(series: pd.Series, period: int = 12) -> pd.Series:
        """
        Rate of Change — percentage change over `period` bars.

        ROC = (close - close[period]) / close[period] * 100

        Interpretation:
          > 0 → momentum is positive (price rising)
          < 0 → momentum is negative (price falling)
          Divergence from price → potential reversal signal
        """
        shifted = series.shift(period)
        return ((series - shifted) / shifted.replace(0, np.nan) * 100).fillna(0)

    @staticmethod
    def ichimoku(
        df: pd.DataFrame,
        tenkan_period: int = 9,
        kijun_period: int = 26,
        senkou_b_period: int = 52,
        chikou_shift: int = 26,
        senkou_shift: int = 26,
    ) -> dict[str, pd.Series]:
        """
        Ichimoku Cloud (Ichimoku Kinko Hyo).

        df must have columns: high, low, close (case-insensitive).

        Returns:
            tenkan_sen   – Conversion Line  (9-period midpoint)
            kijun_sen    – Base Line        (26-period midpoint)
            senkou_a     – Leading Span A   (avg of tenkan+kijun, shifted forward 26)
            senkou_b     – Leading Span B   (52-period midpoint, shifted forward 26)
            chikou_span  – Lagging Span     (close shifted back 26)

        Trading signals:
          Price above cloud (senkou_a & senkou_b) → bullish
          Price below cloud → bearish
          TK cross (tenkan crossing kijun) → entry signal
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        def _mid(h: pd.Series, l: pd.Series, p: int) -> pd.Series:
            return (h.rolling(p, min_periods=1).max() + l.rolling(p, min_periods=1).min()) / 2

        tenkan = _mid(df["high"], df["low"], tenkan_period)
        kijun  = _mid(df["high"], df["low"], kijun_period)

        senkou_a = ((tenkan + kijun) / 2).shift(senkou_shift)
        senkou_b = _mid(df["high"], df["low"], senkou_b_period).shift(senkou_shift)
        chikou   = df["close"].shift(-chikou_shift)

        return {
            "tenkan_sen":  tenkan,
            "kijun_sen":   kijun,
            "senkou_a":    senkou_a,
            "senkou_b":    senkou_b,
            "chikou_span": chikou,
        }

    @staticmethod
    def heikin_ashi(df: pd.DataFrame) -> pd.DataFrame:
        """
        Heikin-Ashi candle transformation.

        df must have columns: open, high, low, close (case-insensitive).

        Heikin-Ashi smooths noise by averaging raw candle data:
          HA_close = (open + high + low + close) / 4
          HA_open  = (prev_HA_open + prev_HA_close) / 2   (recursive)
          HA_high  = max(high, HA_open, HA_close)
          HA_low   = min(low,  HA_open, HA_close)

        Returns a DataFrame with columns: ha_open, ha_high, ha_low, ha_close.

        Interpretation:
          Consecutive green (no lower shadow) → strong uptrend
          Consecutive red  (no upper shadow) → strong downtrend
          Small body with long wicks → potential reversal
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]
        n = len(df)

        ha_close = (df["open"] + df["high"] + df["low"] + df["close"]) / 4

        ha_open = pd.Series(np.nan, index=df.index)
        ha_open.iloc[0] = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
        for i in range(1, n):
            ha_open.iloc[i] = (ha_open.iloc[i - 1] + ha_close.iloc[i - 1]) / 2

        ha_high = pd.concat([df["high"], ha_open, ha_close], axis=1).max(axis=1)
        ha_low  = pd.concat([df["low"],  ha_open, ha_close], axis=1).min(axis=1)

        return pd.DataFrame(
            {"ha_open": ha_open, "ha_high": ha_high, "ha_low": ha_low, "ha_close": ha_close},
            index=df.index,
        )

    @staticmethod
    def cmf(df: pd.DataFrame, period: int = 20) -> pd.Series:
        """
        Chaikin Money Flow — volume-weighted accumulation/distribution.

        df must have columns: high, low, close, volume (case-insensitive).
        Values range from -1 to +1:
          > 0 → buying pressure (accumulation)
          < 0 → selling pressure (distribution)
          > 0.25 → strong bull signal
          < -0.25 → strong bear signal
        """
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        hl_range = (df["high"] - df["low"]).replace(0, np.nan)
        clv      = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / hl_range
        clv      = clv.fillna(0)

        money_flow = clv * df["volume"]
        cmf = (
            money_flow.rolling(window=period, min_periods=1).sum()
            / df["volume"].rolling(window=period, min_periods=1).sum().replace(0, np.nan)
        )
        return cmf.fillna(0)
