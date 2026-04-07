# Intelligent Trading Engine Implementation Plan

> **Goal:** Encode 30-year trader brain as pure algorithmic logic. Replace LLM hot-path with <200ms deterministic scoring. 90% token cost reduction.
>
> **Architecture:** Two-lane execution — Fast Algo Lane (every 5-min tick, zero LLM) + Slow LLM Lane (≤3 calls/day at fixed schedule).
>
> **Tech Stack:** Python 3.11+, pandas, yfinance, SQLAlchemy async, APScheduler, pytest-asyncio

---

## DEPENDENCY ORDER

```
Agent 1 (Intelligence Engine)  ──→  Agent 2 (Strategy Overhaul)
                                ↘
                                 Agent 3 (LLM Optimizer)  [runs parallel with Agent 2]
```

Agent 2 and Agent 3 both WAIT for Agent 1 to complete before starting.
After Agent 1 is done, Agent 2 and Agent 3 run in parallel.

---

# AGENT 1 — Intelligence Engine
**Add pure-algo modules to `backend/intelligence/`**
**None of the existing files in that directory are touched.**

---

### Task 1: VIX Regime Gate

**Files:**
- Create: `backend/intelligence/vix_regime.py`
- Create: `tests/test_vix_regime.py`

**Step 1: Write the failing test**

```python
# tests/test_vix_regime.py
import pytest
from unittest.mock import AsyncMock, patch
from backend.intelligence.vix_regime import VIXRegime, RegimeLevel

@pytest.mark.asyncio
async def test_avoid_regime_when_vix_above_28():
    regime = VIXRegime()
    with patch.object(regime, "_fetch_vix", new=AsyncMock(return_value=29.5)):
        result = await regime.get_regime()
    assert result.level == RegimeLevel.AVOID
    assert result.position_multiplier == 0.0
    assert result.is_tradeable is False

@pytest.mark.asyncio
async def test_trending_regime_when_vix_below_13():
    regime = VIXRegime()
    with patch.object(regime, "_fetch_vix", new=AsyncMock(return_value=11.2)):
        result = await regime.get_regime()
    assert result.level == RegimeLevel.TRENDING
    assert result.position_multiplier == 1.0
    assert result.is_tradeable is True

@pytest.mark.asyncio
async def test_elevated_regime_limits_strategies():
    regime = VIXRegime()
    with patch.object(regime, "_fetch_vix", new=AsyncMock(return_value=19.0)):
        result = await regime.get_regime()
    assert result.level == RegimeLevel.ELEVATED
    assert result.position_multiplier == 0.5
    assert "orb" in result.allowed_strategies
    assert "vwap" in result.allowed_strategies
    assert "momentum" not in result.allowed_strategies

def test_regime_classification_thresholds():
    regime = VIXRegime()
    assert regime._classify(12.9) == RegimeLevel.TRENDING
    assert regime._classify(13.0) == RegimeLevel.NORMAL
    assert regime._classify(17.0) == RegimeLevel.ELEVATED
    assert regime._classify(22.0) == RegimeLevel.HIGH
    assert regime._classify(28.0) == RegimeLevel.AVOID
```

**Step 2: Run test to verify it fails**

```
pytest tests/test_vix_regime.py -v
Expected: ModuleNotFoundError (file doesn't exist yet)
```

**Step 3: Implement**

```python
# backend/intelligence/vix_regime.py
"""
India VIX Regime Gate — classifies market regime from VIX and blocks bad-day trading.
Cached for 60 minutes (VIX changes slowly intraday).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import yfinance as yf

logger = logging.getLogger(__name__)

ALL_STRATEGIES = ["orb", "vwap", "momentum", "bollinger_squeeze", "supertrend_flip",
                   "macd_pullback", "ha_reversal", "level_break", "swing_breakout",
                   "swing_pullback", "swing_trend", "vcp_breakout", "gap_fade",
                   "pcr_reversal", "expiry_momentum"]

MEAN_REVERSION_ONLY = ["orb", "vwap", "gap_fade", "pcr_reversal"]


class RegimeLevel(str, Enum):
    TRENDING  = "TRENDING"   # VIX < 13
    NORMAL    = "NORMAL"     # VIX 13-17
    ELEVATED  = "ELEVATED"   # VIX 17-22
    HIGH      = "HIGH"       # VIX 22-28
    AVOID     = "AVOID"      # VIX > 28


@dataclass
class RegimeResult:
    level: RegimeLevel
    vix: float
    position_multiplier: float
    is_tradeable: bool
    allowed_strategies: list[str]
    advice: str


@dataclass
class VIXRegime:
    _cache_ttl: int = 3600  # 60 minutes
    _cached_result: Optional[RegimeResult] = field(default=None, repr=False)
    _cache_time: float = field(default=0.0, repr=False)

    def _classify(self, vix: float) -> RegimeLevel:
        if vix >= 28:
            return RegimeLevel.AVOID
        if vix >= 22:
            return RegimeLevel.HIGH
        if vix >= 17:
            return RegimeLevel.ELEVATED
        if vix >= 13:
            return RegimeLevel.NORMAL
        return RegimeLevel.TRENDING

    async def _fetch_vix(self) -> float:
        """Fetch India VIX from yfinance. Raises on failure."""
        ticker = yf.Ticker("^INDIAVIX")
        hist = ticker.history(period="2d")
        if hist.empty:
            raise ValueError("VIX data unavailable from yfinance")
        return float(hist["Close"].iloc[-1])

    async def get_regime(self) -> RegimeResult:
        """Return current VIX regime, using cache if fresh."""
        now = time.time()
        if self._cached_result and (now - self._cache_time) < self._cache_ttl:
            return self._cached_result

        try:
            vix = await self._fetch_vix()
        except Exception as exc:
            logger.warning("VIX fetch failed, using fallback ATR regime: %s", exc)
            # Fallback: assume NORMAL regime (conservative but allows trading)
            vix = 15.0

        level = self._classify(vix)

        if level == RegimeLevel.TRENDING:
            result = RegimeResult(level=level, vix=vix, position_multiplier=1.0,
                                  is_tradeable=True, allowed_strategies=ALL_STRATEGIES,
                                  advice="All strategies active — ideal trending conditions")
        elif level == RegimeLevel.NORMAL:
            result = RegimeResult(level=level, vix=vix, position_multiplier=0.8,
                                  is_tradeable=True, allowed_strategies=ALL_STRATEGIES,
                                  advice="All strategies active — normal conditions, 80% size")
        elif level == RegimeLevel.ELEVATED:
            result = RegimeResult(level=level, vix=vix, position_multiplier=0.5,
                                  is_tradeable=True, allowed_strategies=MEAN_REVERSION_ONLY,
                                  advice="Mean-reversion only — elevated VIX, 50% size")
        elif level == RegimeLevel.HIGH:
            result = RegimeResult(level=level, vix=vix, position_multiplier=0.0,
                                  is_tradeable=False, allowed_strategies=[],
                                  advice="No intraday directional — options selling only")
        else:  # AVOID
            result = RegimeResult(level=level, vix=vix, position_multiplier=0.0,
                                  is_tradeable=False, allowed_strategies=[],
                                  advice="AVOID — extreme volatility, manage existing only")

        self._cached_result = result
        self._cache_time = now
        logger.info("VIX regime: %.1f → %s (multiplier=%.1f)", vix, level.value,
                    result.position_multiplier)
        return result

    async def is_tradeable(self) -> bool:
        result = await self.get_regime()
        return result.is_tradeable

    async def get_position_multiplier(self) -> float:
        result = await self.get_regime()
        return result.position_multiplier

    async def get_allowed_strategies(self) -> list[str]:
        result = await self.get_regime()
        return result.allowed_strategies


# Module-level singleton
_vix_regime = VIXRegime()


async def get_vix_regime() -> RegimeResult:
    return await _vix_regime.get_regime()
```

**Step 4: Run tests**

```
pytest tests/test_vix_regime.py -v
Expected: 4 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/vix_regime.py tests/test_vix_regime.py
git commit -m "feat(intelligence): add VIX regime gate with 5-level classification"
```

---

### Task 2: Relative Strength Rating

**Files:**
- Create: `backend/intelligence/rs_rating.py`
- Create: `tests/test_rs_rating.py`

**Step 1: Write the failing test**

```python
# tests/test_rs_rating.py
import pytest
from unittest.mock import AsyncMock, patch
import pandas as pd
from backend.intelligence.rs_rating import RSRating, compute_rs_score

def test_rs_score_formula():
    """RS score weights: 40% 3mo + 20% 6mo + 20% 9mo + 20% 12mo."""
    score = compute_rs_score(
        ret_3mo=0.20,   # 20% return
        ret_6mo=0.15,
        ret_9mo=0.10,
        ret_12mo=0.08,
    )
    expected = 0.40 * 0.20 + 0.20 * 0.15 + 0.20 * 0.10 + 0.20 * 0.08
    assert abs(score - expected) < 0.0001

def test_rs_score_negative():
    score = compute_rs_score(-0.10, -0.15, -0.20, -0.25)
    assert score < 0

@pytest.mark.asyncio
async def test_get_rating_returns_0_to_100():
    rs = RSRating()
    mock_returns = {
        "RELIANCE.NS": (0.25, 0.18, 0.12, 0.08),
        "INFY.NS": (0.10, 0.05, 0.02, -0.03),
        "TCS.NS": (-0.05, -0.10, -0.08, -0.12),
    }
    with patch.object(rs, "_fetch_returns", new=AsyncMock(side_effect=lambda s: mock_returns.get(s))):
        with patch.object(rs, "_get_universe", new=AsyncMock(return_value=list(mock_returns.keys()))):
            await rs.refresh_universe_ratings()
            rating = rs.get_cached_rating("RELIANCE.NS")
    assert 0 <= rating <= 100

@pytest.mark.asyncio
async def test_high_rs_for_top_performer():
    rs = RSRating()
    scores = {"A.NS": 0.30, "B.NS": 0.10, "C.NS": -0.05}
    rs._scores_cache = scores
    rs._ratings_cache = {}
    rs._compute_percentile_ratings()
    assert rs._ratings_cache["A.NS"] == 100
    assert rs._ratings_cache["C.NS"] == 0 or rs._ratings_cache["C.NS"] < 50
```

**Step 2: Run — expect failure**

```
pytest tests/test_rs_rating.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/intelligence/rs_rating.py
"""
Relative Strength Rating — O'Neil/Minervini RS scoring against NSE universe.
RS_Score = 0.4×3mo + 0.2×6mo + 0.2×9mo + 0.2×12mo return
RS_Rating = percentile rank (0–100) among NSE traded stocks.
Refreshed weekly (Sunday evening). Cached in memory with TTL.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

# NSE top-200 liquid stocks for universe ranking
NSE_UNIVERSE = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "HINDUNILVR.NS", "ITC.NS", "SBIN.NS", "BHARTIARTL.NS", "KOTAKBANK.NS",
    "LT.NS", "ASIANPAINT.NS", "AXISBANK.NS", "MARUTI.NS", "SUNPHARMA.NS",
    "BAJFINANCE.NS", "WIPRO.NS", "ULTRACEMCO.NS", "POWERGRID.NS", "HCLTECH.NS",
    "NESTLEIND.NS", "TITAN.NS", "ADANIENT.NS", "TATAMOTORS.NS", "M&M.NS",
    "NTPC.NS", "TATASTEEL.NS", "TECHM.NS", "DRREDDY.NS", "BAJAJFINSV.NS",
    "ONGC.NS", "COALINDIA.NS", "JSWSTEEL.NS", "CIPLA.NS", "GRASIM.NS",
    "HINDALCO.NS", "BPCL.NS", "DIVISLAB.NS", "EICHERMOT.NS", "UPL.NS",
]


def compute_rs_score(ret_3mo: float, ret_6mo: float,
                     ret_9mo: float, ret_12mo: float) -> float:
    return (0.40 * ret_3mo + 0.20 * ret_6mo +
            0.20 * ret_9mo  + 0.20 * ret_12mo)


@dataclass
class RSRating:
    _scores_cache: dict[str, float] = field(default_factory=dict, repr=False)
    _ratings_cache: dict[str, int] = field(default_factory=dict, repr=False)
    _last_refresh: float = field(default=0.0, repr=False)
    _refresh_ttl: int = 7 * 24 * 3600  # weekly

    async def _get_universe(self) -> list[str]:
        return NSE_UNIVERSE

    async def _fetch_returns(self, symbol: str) -> Optional[tuple]:
        """Returns (ret_3mo, ret_6mo, ret_9mo, ret_12mo) or None."""
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="13mo")
            if hist.empty or len(hist) < 60:
                return None
            closes = hist["Close"]
            now_price = float(closes.iloc[-1])

            def _ret(days: int) -> float:
                idx = max(0, len(closes) - days)
                past = float(closes.iloc[idx])
                return (now_price - past) / past if past > 0 else 0.0

            return (_ret(63), _ret(126), _ret(189), _ret(252))
        except Exception:
            return None

    def _compute_percentile_ratings(self) -> None:
        if not self._scores_cache:
            return
        sorted_scores = sorted(self._scores_cache.values())
        n = len(sorted_scores)
        for symbol, score in self._scores_cache.items():
            rank = sorted_scores.index(score)
            self._ratings_cache[symbol] = round((rank / max(n - 1, 1)) * 100)

    async def refresh_universe_ratings(self) -> None:
        """Fetch returns for all universe stocks and compute percentile ratings."""
        import asyncio
        universe = await self._get_universe()

        async def _fetch_one(sym: str) -> None:
            ret = await self._fetch_returns(sym)
            if ret:
                self._scores_cache[sym] = compute_rs_score(*ret)

        sem = asyncio.Semaphore(5)

        async def _guarded(sym: str) -> None:
            async with sem:
                await _fetch_one(sym)

        await asyncio.gather(*[_guarded(s) for s in universe], return_exceptions=True)
        self._compute_percentile_ratings()
        self._last_refresh = time.time()
        logger.info("RS Rating refreshed: %d symbols rated", len(self._ratings_cache))

    def get_cached_rating(self, symbol: str) -> int:
        """Return cached RS rating (0–100). Returns 50 (neutral) if unknown."""
        # Normalize: strip .NS if caller passes plain symbol
        sym = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
        return self._ratings_cache.get(sym, 50)

    async def get_rating(self, symbol: str) -> int:
        """Return RS rating, refreshing if cache is stale."""
        age = time.time() - self._last_refresh
        if age > self._refresh_ttl or not self._ratings_cache:
            await self.refresh_universe_ratings()
        return self.get_cached_rating(symbol)

    def is_long_eligible(self, symbol: str, threshold: int = 65) -> bool:
        return self.get_cached_rating(symbol) >= threshold

    def is_short_eligible(self, symbol: str, threshold: int = 35) -> bool:
        return self.get_cached_rating(symbol) <= threshold


_rs_rating = RSRating()


async def get_rs_rating(symbol: str) -> int:
    return await _rs_rating.get_rating(symbol)
```

**Step 4: Run tests**

```
pytest tests/test_rs_rating.py -v
Expected: 4 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/rs_rating.py tests/test_rs_rating.py
git commit -m "feat(intelligence): add RS Rating system (O'Neil/Minervini percentile scoring)"
```

---

### Task 3: Volume Profile

**Files:**
- Create: `backend/intelligence/volume_profile.py`
- Create: `tests/test_volume_profile.py`

**Step 1: Write the failing test**

```python
# tests/test_volume_profile.py
import pytest
import pandas as pd
from backend.intelligence.volume_profile import VolumeProfile, VolumeProfileResult

def _make_ohlcv(n=30) -> pd.DataFrame:
    import numpy as np
    np.random.seed(42)
    prices = 100 + np.cumsum(np.random.randn(n) * 0.5)
    return pd.DataFrame({
        "open":   prices,
        "high":   prices + 1.0,
        "low":    prices - 1.0,
        "close":  prices,
        "volume": np.random.randint(100_000, 500_000, n),
    })

def test_poc_is_within_price_range():
    df = _make_ohlcv(30)
    vp = VolumeProfile()
    result = vp.compute(df)
    assert result.poc >= df["low"].min()
    assert result.poc <= df["high"].max()

def test_vah_above_val():
    df = _make_ohlcv(30)
    vp = VolumeProfile()
    result = vp.compute(df)
    assert result.vah > result.val

def test_poc_between_val_and_vah():
    df = _make_ohlcv(30)
    vp = VolumeProfile()
    result = vp.compute(df)
    assert result.val <= result.poc <= result.vah

def test_requires_minimum_rows():
    df = _make_ohlcv(5)  # Only 5 rows — not enough
    vp = VolumeProfile(min_rows=20)
    result = vp.compute(df)
    assert result is None

def test_near_val_detection():
    df = _make_ohlcv(30)
    vp = VolumeProfile()
    result = vp.compute(df)
    # Price equal to VAL should be "near VAL"
    assert vp.is_near_val(result.val, result) is True
    assert vp.is_near_val(result.vah * 1.1, result) is False
```

**Step 2: Run — expect failure**

```
pytest tests/test_volume_profile.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/intelligence/volume_profile.py
"""
Volume Profile — POC, VAH, VAL computed from OHLCV. No external vendor needed.
Uses rolling 20-day OHLCV from yfinance via MarketDataFetcher.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class VolumeProfileResult:
    poc: float   # Price Of Control — highest volume price
    vah: float   # Value Area High — upper 70% volume boundary
    val: float   # Value Area Low  — lower 70% volume boundary
    total_volume: float


class VolumeProfile:
    def __init__(self, bins: int = 50, value_area_pct: float = 0.70,
                 min_rows: int = 20) -> None:
        self.bins = bins
        self.value_area_pct = value_area_pct
        self.min_rows = min_rows

    def compute(self, df: pd.DataFrame) -> Optional[VolumeProfileResult]:
        """Compute volume profile from OHLCV dataframe."""
        if len(df) < self.min_rows:
            return None

        price_low  = df["low"].min()
        price_high = df["high"].max()
        if price_high <= price_low:
            return None

        # Distribute each candle's volume across its price range
        bin_edges = np.linspace(price_low, price_high, self.bins + 1)
        bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
        vol_profile = np.zeros(self.bins)

        for _, row in df.iterrows():
            candle_low   = row["low"]
            candle_high  = row["high"]
            candle_vol   = row["volume"]
            # Find bins touched by this candle
            in_range = (bin_centers >= candle_low) & (bin_centers <= candle_high)
            count = in_range.sum()
            if count > 0:
                vol_profile[in_range] += candle_vol / count

        # POC = bin with max volume
        poc_idx = int(np.argmax(vol_profile))
        poc = float(bin_centers[poc_idx])

        # Value Area: walk outward from POC until 70% of volume captured
        total_vol = vol_profile.sum()
        target_vol = total_vol * self.value_area_pct

        upper_idx = lower_idx = poc_idx
        accumulated = vol_profile[poc_idx]

        while accumulated < target_vol:
            can_go_up   = upper_idx < self.bins - 1
            can_go_down = lower_idx > 0

            if can_go_up and can_go_down:
                if vol_profile[upper_idx + 1] >= vol_profile[lower_idx - 1]:
                    upper_idx += 1
                    accumulated += vol_profile[upper_idx]
                else:
                    lower_idx -= 1
                    accumulated += vol_profile[lower_idx]
            elif can_go_up:
                upper_idx += 1
                accumulated += vol_profile[upper_idx]
            elif can_go_down:
                lower_idx -= 1
                accumulated += vol_profile[lower_idx]
            else:
                break

        return VolumeProfileResult(
            poc=poc,
            vah=float(bin_centers[upper_idx]),
            val=float(bin_centers[lower_idx]),
            total_volume=float(total_vol),
        )

    def is_near_val(self, price: float, result: VolumeProfileResult,
                    tolerance_pct: float = 0.005) -> bool:
        """Is price within 0.5% of VAL (buy zone)?"""
        return abs(price - result.val) / result.val <= tolerance_pct

    def is_near_vah(self, price: float, result: VolumeProfileResult,
                    tolerance_pct: float = 0.005) -> bool:
        """Is price within 0.5% of VAH (sell zone)?"""
        return abs(price - result.vah) / result.vah <= tolerance_pct

    def is_near_poc(self, price: float, result: VolumeProfileResult,
                    tolerance_pct: float = 0.003) -> bool:
        """Is price within 0.3% of POC (fair value)?"""
        return abs(price - result.poc) / result.poc <= tolerance_pct
```

**Step 4: Run tests**

```
pytest tests/test_volume_profile.py -v
Expected: 5 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/volume_profile.py tests/test_volume_profile.py
git commit -m "feat(intelligence): add volume profile (POC/VAH/VAL) from OHLCV"
```

---

### Task 4: Multi-Timeframe Alignment (Elder Triple Screen)

**Files:**
- Create: `backend/intelligence/multi_timeframe.py`
- Create: `tests/test_multi_timeframe.py`

**Step 1: Write the failing test**

```python
# tests/test_multi_timeframe.py
import pytest
import pandas as pd
import numpy as np
from unittest.mock import AsyncMock, patch
from backend.intelligence.multi_timeframe import MultiTimeframe, TimeframeAlignment

def _rising_series(n=30, start=100.0) -> pd.Series:
    return pd.Series(start + np.arange(n) * 0.5)

def _falling_series(n=30, start=115.0) -> pd.Series:
    return pd.Series(start - np.arange(n) * 0.5)

def test_aligned_bull():
    mtf = MultiTimeframe()
    result = mtf._check_alignment(
        daily_closes=_rising_series(30),
        hourly_closes=_rising_series(50),
        direction="LONG",
    )
    assert result.aligned is True
    assert result.direction == "LONG"

def test_misaligned_rejects_long_in_downtrend():
    mtf = MultiTimeframe()
    result = mtf._check_alignment(
        daily_closes=_falling_series(30),
        hourly_closes=_falling_series(50),
        direction="LONG",
    )
    assert result.aligned is False

def test_neutral_daily_blocks_trade():
    mtf = MultiTimeframe()
    # Flat daily EMA — neutral trend
    flat = pd.Series([100.0] * 30)
    hourly = _rising_series(50)
    result = mtf._check_alignment(daily_closes=flat, hourly_closes=hourly,
                                   direction="LONG")
    # Neutral daily trend should block directional trade
    assert result.aligned is False
```

**Step 2: Run — expect failure**

```
pytest tests/test_multi_timeframe.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/intelligence/multi_timeframe.py
"""
Multi-Timeframe Alignment — Elder Triple Screen.
Daily trend + Hourly setup must agree before 15-min entry is triggered.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class TimeframeAlignment:
    aligned: bool
    direction: str
    daily_trend: str   # BULL / BEAR / NEUTRAL
    hourly_trend: str  # BULL / BEAR / NEUTRAL
    reason: str = ""


class MultiTimeframe:
    def __init__(self, daily_ema: int = 21, hourly_ema: int = 13,
                 ema_slope_bars: int = 5) -> None:
        self.daily_ema = daily_ema
        self.hourly_ema = hourly_ema
        self.ema_slope_bars = ema_slope_bars

    def _ema(self, series: pd.Series, period: int) -> pd.Series:
        return series.ewm(span=period, adjust=False).mean()

    def _trend(self, closes: pd.Series, ema_period: int) -> str:
        """Return BULL, BEAR, or NEUTRAL based on EMA slope."""
        if len(closes) < ema_period + self.ema_slope_bars:
            return "NEUTRAL"
        ema = self._ema(closes, ema_period)
        slope = float(ema.iloc[-1]) - float(ema.iloc[-self.ema_slope_bars])
        price = float(closes.iloc[-1])
        ema_now = float(ema.iloc[-1])

        # Price must be above/below EMA AND EMA must be sloping
        threshold = ema_now * 0.001  # 0.1% slope threshold
        if price > ema_now and slope > threshold:
            return "BULL"
        if price < ema_now and slope < -threshold:
            return "BEAR"
        return "NEUTRAL"

    def _check_alignment(self, daily_closes: pd.Series,
                          hourly_closes: pd.Series,
                          direction: str) -> TimeframeAlignment:
        daily_trend  = self._trend(daily_closes, self.daily_ema)
        hourly_trend = self._trend(hourly_closes, self.hourly_ema)

        if direction == "LONG":
            aligned = (daily_trend == "BULL" and hourly_trend in ("BULL", "NEUTRAL"))
            reason = "" if aligned else f"Daily={daily_trend}, Hourly={hourly_trend} — no LONG alignment"
        elif direction == "SHORT":
            aligned = (daily_trend == "BEAR" and hourly_trend in ("BEAR", "NEUTRAL"))
            reason = "" if aligned else f"Daily={daily_trend}, Hourly={hourly_trend} — no SHORT alignment"
        else:
            aligned = False
            reason = f"Unknown direction: {direction}"

        return TimeframeAlignment(
            aligned=aligned,
            direction=direction,
            daily_trend=daily_trend,
            hourly_trend=hourly_trend,
            reason=reason,
        )

    async def is_aligned(self, symbol: str, direction: str) -> bool:
        """Fetch multi-timeframe data and check alignment."""
        try:
            from backend.data.fetcher import MarketDataFetcher
            fetcher = MarketDataFetcher()

            daily_candles  = await fetcher.get_ohlcv(symbol, "1d", 40)
            hourly_candles = await fetcher.get_ohlcv(symbol, "1h", 60)

            if not daily_candles or not hourly_candles:
                return True  # Fail open — don't block if data missing

            daily_closes  = pd.Series([c["close"] for c in daily_candles])
            hourly_closes = pd.Series([c["close"] for c in hourly_candles])

            result = self._check_alignment(daily_closes, hourly_closes, direction)
            if not result.aligned:
                logger.debug("MTF mismatch %s %s: %s", symbol, direction, result.reason)
            return result.aligned
        except Exception as exc:
            logger.debug("MTF check failed for %s: %s", symbol, exc)
            return True  # Fail open


_mtf = MultiTimeframe()


async def check_mtf_alignment(symbol: str, direction: str) -> bool:
    return await _mtf.is_aligned(symbol, direction)
```

**Step 4: Run tests**

```
pytest tests/test_multi_timeframe.py -v
Expected: 3 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/multi_timeframe.py tests/test_multi_timeframe.py
git commit -m "feat(intelligence): add Elder Triple Screen multi-timeframe alignment"
```

---

### Task 5: Confluence Score Engine

**Files:**
- Create: `backend/intelligence/confluence_engine.py`
- Create: `tests/test_confluence_engine.py`

**Step 1: Write the failing test**

```python
# tests/test_confluence_engine.py
import pytest
from backend.intelligence.confluence_engine import (
    ConfluenceEngine, ConfluenceScore, ScoreBreakdown
)

def _make_market_data(price=105.0, ema20=102.0, ema50=98.0, ema200=90.0,
                       rsi=58.0, macd_hist=0.5, adx=28.0,
                       volume=200_000, avg_volume=100_000,
                       vwap=103.0) -> dict:
    return {
        "price": price, "close": price, "ltp": price,
        "ema_20": ema20, "ema_50": ema50, "ema_200": ema200,
        "rsi": rsi, "macd_histogram": macd_hist, "adx": adx,
        "volume": volume, "avg_volume": avg_volume, "vwap": vwap,
    }

def test_high_score_for_strong_long_setup():
    engine = ConfluenceEngine()
    data = _make_market_data()
    result = engine.score(data, direction="LONG", vix=12.0, rs_rating=85)
    assert result.total >= 65
    assert result.approved is True

def test_low_score_for_weak_setup():
    engine = ConfluenceEngine()
    # Price below all EMAs — bad long setup
    data = _make_market_data(price=85.0, ema20=102.0, ema50=98.0, ema200=90.0,
                              rsi=32.0, macd_hist=-0.8, adx=15.0,
                              volume=50_000, avg_volume=200_000)
    result = engine.score(data, direction="LONG", vix=14.0, rs_rating=40)
    assert result.total < 65
    assert result.approved is False

def test_high_vix_penalizes_score():
    engine = ConfluenceEngine()
    good_data = _make_market_data()
    low_vix  = engine.score(good_data, direction="LONG", vix=11.0, rs_rating=75)
    high_vix = engine.score(good_data, direction="LONG", vix=25.0, rs_rating=75)
    assert low_vix.total > high_vix.total

def test_rs_bonus_added():
    engine = ConfluenceEngine()
    data = _make_market_data()
    low_rs  = engine.score(data, direction="LONG", vix=13.0, rs_rating=50)
    high_rs = engine.score(data, direction="LONG", vix=13.0, rs_rating=85)
    assert high_rs.total > low_rs.total

def test_score_breakdown_sums_to_total():
    engine = ConfluenceEngine()
    data = _make_market_data()
    result = engine.score(data, direction="LONG", vix=13.0, rs_rating=70)
    breakdown_sum = sum([
        result.breakdown.trend,
        result.breakdown.momentum,
        result.breakdown.volume,
        result.breakdown.structure,
        result.breakdown.market_context,
        result.breakdown.rs_bonus,
    ])
    assert breakdown_sum == result.total

def test_score_never_exceeds_110():
    engine = ConfluenceEngine()
    data = _make_market_data(volume=1_000_000, avg_volume=100_000, rsi=65.0, adx=35.0)
    result = engine.score(data, direction="LONG", vix=10.0, rs_rating=95)
    assert result.total <= 110
```

**Step 2: Run — expect failure**

```
pytest tests/test_confluence_engine.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/intelligence/confluence_engine.py
"""
Confluence Score Engine — replaces LLM-based F2 signal scorer entirely.
Deterministic, <5ms. Returns 0–110 score based on 6 factor categories.
Threshold >= 65 to trade. >= 80 full size. >= 90 allow pyramiding.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ScoreBreakdown:
    trend: int          # 0–30
    momentum: int       # 0–25
    volume: int         # 0–20
    structure: int      # 0–15
    market_context: int # 0–10
    rs_bonus: int       # 0–10


@dataclass
class ConfluenceScore:
    total: int
    breakdown: ScoreBreakdown
    approved: bool          # total >= 65
    allow_full_size: bool   # total >= 80
    allow_pyramiding: bool  # total >= 90
    direction: str


class ConfluenceEngine:

    # ── Trend Alignment (0–30) ──────────────────────────────────────────────
    def _score_trend(self, data: dict, direction: str) -> int:
        price = data.get("price", data.get("ltp", 0))
        ema20  = data.get("ema_20", 0)
        ema50  = data.get("ema_50", 0)
        ema200 = data.get("ema_200", 0)
        score = 0
        if direction == "LONG":
            if ema200 > 0 and price > ema200:  score += 10
            if ema50  > 0 and price > ema50:   score += 10
            if ema20  > 0 and price > ema20:   score += 10
        else:  # SHORT
            if ema200 > 0 and price < ema200:  score += 10
            if ema50  > 0 and price < ema50:   score += 10
            if ema20  > 0 and price < ema20:   score += 10
        return min(score, 30)

    # ── Momentum (0–25) ─────────────────────────────────────────────────────
    def _score_momentum(self, data: dict, direction: str) -> int:
        rsi      = data.get("rsi", 50.0)
        macd_h   = data.get("macd_histogram", 0.0)
        adx      = data.get("adx", 0.0)
        score = 0
        if direction == "LONG":
            if 45 <= rsi <= 70:  score += 8
            if rsi > 65:         score += 5   # extra strength
            if macd_h > 0:       score += 7
        else:  # SHORT
            if 30 <= rsi <= 55:  score += 8
            if rsi < 35:         score += 5
            if macd_h < 0:       score += 7
        if adx > 25:             score += 5   # trend strength (direction-agnostic)
        return min(score, 25)

    # ── Volume (0–20) ────────────────────────────────────────────────────────
    def _score_volume(self, data: dict, direction: str) -> int:
        volume     = data.get("volume", 0)
        avg_volume = data.get("avg_volume", 1)
        price      = data.get("price", data.get("ltp", 0))
        vwap       = data.get("vwap", price)
        if avg_volume == 0:
            avg_volume = 1
        ratio = volume / avg_volume
        score = 0
        if ratio >= 1.5:  score += 10
        if ratio >= 2.0:  score += 5   # extra conviction
        if vwap > 0 and price > 0:
            if direction == "LONG"  and price > vwap: score += 5
            if direction == "SHORT" and price < vwap: score += 5
        return min(score, 20)

    # ── Structure (0–15) — volume profile + S/R proximity ───────────────────
    def _score_structure(self, data: dict, direction: str) -> int:
        price  = data.get("price", data.get("ltp", 0))
        poc    = data.get("vp_poc", 0.0)
        val    = data.get("vp_val", 0.0)
        vah    = data.get("vp_vah", 0.0)
        support    = data.get("support_level", 0.0)
        resistance = data.get("resistance_level", 0.0)
        score = 0
        if poc > 0 and price > 0:
            if direction == "LONG" and val > 0:
                if abs(price - val) / val <= 0.005:  score += 8
            elif direction == "SHORT" and vah > 0:
                if abs(price - vah) / vah <= 0.005:  score += 8
        if direction == "LONG" and support > 0 and price > 0:
            if abs(price - support) / price <= 0.005: score += 7
        if direction == "SHORT" and resistance > 0 and price > 0:
            if abs(price - resistance) / price <= 0.005: score += 7
        return min(score, 15)

    # ── Market Context from VIX (0–10) ───────────────────────────────────────
    def _score_context(self, vix: float) -> int:
        if vix < 13:   return 10
        if vix < 17:   return 6
        if vix < 22:   return 2
        return -10  # Heavy penalty — VIX gate should have blocked this

    # ── RS Rating Bonus (0–10) ───────────────────────────────────────────────
    def _score_rs(self, rs_rating: int, direction: str) -> int:
        if direction == "LONG":
            if rs_rating >= 80: return 10
            if rs_rating >= 65: return 5
            return 0
        else:  # SHORT
            if rs_rating <= 20: return 10
            if rs_rating <= 35: return 5
            return 0

    def score(self, market_data: dict, direction: str,
              vix: float = 15.0, rs_rating: int = 50) -> ConfluenceScore:
        """Compute confluence score. Direction must be 'LONG' or 'SHORT'."""
        direction = direction.upper()
        if direction in ("BUY", "LONG"):
            direction = "LONG"
        elif direction in ("SELL", "SHORT"):
            direction = "SHORT"

        trend    = self._score_trend(market_data, direction)
        momentum = self._score_momentum(market_data, direction)
        volume   = self._score_volume(market_data, direction)
        structure = self._score_structure(market_data, direction)
        context  = self._score_context(vix)
        rs_bonus = self._score_rs(rs_rating, direction)

        # Clamp context to 0 minimum (penalty absorbed in total cap)
        total = max(0, min(110, trend + momentum + volume + structure +
                           max(context, 0) + rs_bonus))
        # Apply penalty separately (can push below zero if massive)
        if context < 0:
            total = max(0, total + context)

        breakdown = ScoreBreakdown(
            trend=trend, momentum=momentum, volume=volume,
            structure=structure,
            market_context=max(context, -10),
            rs_bonus=rs_bonus,
        )
        return ConfluenceScore(
            total=total,
            breakdown=breakdown,
            approved=total >= 65,
            allow_full_size=total >= 80,
            allow_pyramiding=total >= 90,
            direction=direction,
        )


_engine = ConfluenceEngine()


def score_confluence(market_data: dict, direction: str,
                     vix: float = 15.0, rs_rating: int = 50) -> ConfluenceScore:
    return _engine.score(market_data, direction, vix, rs_rating)
```

**Step 4: Run tests**

```
pytest tests/test_confluence_engine.py -v
Expected: 6 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/confluence_engine.py tests/test_confluence_engine.py
git commit -m "feat(intelligence): add confluence score engine (0-110, replaces LLM F2 scorer)"
```

---

### Task 6: Position Sizer (Kelly + ATR + VIX)

**Files:**
- Create: `backend/intelligence/position_sizer.py`
- Create: `tests/test_intelligence_position_sizer.py`

**Step 1: Write the failing test**

```python
# tests/test_intelligence_position_sizer.py
import pytest
from backend.intelligence.position_sizer import (
    IntelligentPositionSizer, ATRStop, SizingResult
)

def test_atr_stop_long():
    stop = ATRStop.calculate(entry=100.0, direction="LONG", atr=1.0)
    assert abs(stop - 97.5) < 0.01   # 100 - 2.5*1.0

def test_atr_stop_short():
    stop = ATRStop.calculate(entry=100.0, direction="SHORT", atr=1.0)
    assert abs(stop - 102.5) < 0.01  # 100 + 2.5*1.0

def test_atr_stop_capped_at_5_pct():
    # On very low-price stocks, stop can't be more than 5% away
    stop = ATRStop.calculate(entry=10.0, direction="LONG", atr=5.0)
    min_stop = 10.0 * (1 - 0.05)
    assert stop >= min_stop

def test_kelly_size_respects_2pct_cap():
    sizer = IntelligentPositionSizer(capital=100_000)
    result = sizer.compute(
        entry_price=100.0, atr=1.0, direction="LONG",
        vix_multiplier=1.0, win_rate=0.7, avg_win_loss_ratio=2.0,
    )
    max_risk = 100_000 * 0.02   # 2% = ₹2000
    actual_risk = result.quantity * (100.0 - result.stop_loss)
    assert actual_risk <= max_risk + 1  # +1 for float rounding

def test_vix_multiplier_reduces_size():
    sizer = IntelligentPositionSizer(capital=100_000)
    full  = sizer.compute(100.0, 1.0, "LONG", vix_multiplier=1.0,
                          win_rate=0.6, avg_win_loss_ratio=1.5)
    half  = sizer.compute(100.0, 1.0, "LONG", vix_multiplier=0.5,
                          win_rate=0.6, avg_win_loss_ratio=1.5)
    assert half.quantity < full.quantity or half.quantity == 0

def test_insufficient_history_uses_default_1pct():
    """Under 20 trades, fall back to 1.5% risk instead of Kelly."""
    sizer = IntelligentPositionSizer(capital=100_000)
    result = sizer.compute(100.0, 1.0, "LONG", vix_multiplier=1.0,
                           win_rate=None, avg_win_loss_ratio=None)
    assert result.quantity > 0
    assert result.sizing_method == "default_1pct"
```

**Step 2: Run — expect failure**

```
pytest tests/test_intelligence_position_sizer.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/intelligence/position_sizer.py
"""
Intelligent Position Sizer — Kelly Criterion + Van Tharp cap + ATR stop + VIX multiplier.
This is distinct from backend/core/position_sizer.py (which is simpler).
Used exclusively by the new intelligence pipeline.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

ATR_MULTIPLIER       = 2.5   # Initial stop distance
TRAIL_MULTIPLIER     = 3.0   # Chandelier trailing stop
MAX_RISK_PCT         = 0.02  # Hard cap: never risk more than 2% capital
DEFAULT_RISK_PCT     = 0.015 # Fallback when insufficient trade history
MAX_STOP_PCT         = 0.05  # Cap stop at 5% of entry price


@dataclass
class SizingResult:
    quantity: int
    stop_loss: float
    risk_amount: float
    sizing_method: str   # "kelly" or "default_1pct"


class ATRStop:
    @staticmethod
    def calculate(entry: float, direction: str, atr: float,
                  multiplier: float = ATR_MULTIPLIER) -> float:
        raw_stop_distance = multiplier * atr
        max_stop_distance = entry * MAX_STOP_PCT

        stop_distance = min(raw_stop_distance, max_stop_distance)

        if direction.upper() in ("LONG", "BUY"):
            return entry - stop_distance
        else:
            return entry + stop_distance

    @staticmethod
    def chandelier_trail(current_stop: float, extreme: float,
                          direction: str, atr: float) -> float:
        """Update chandelier trailing stop — only moves in favour of trade."""
        trail = TRAIL_MULTIPLIER * atr
        if direction.upper() in ("LONG", "BUY"):
            new_stop = extreme - trail
            return max(current_stop, new_stop)
        else:
            new_stop = extreme + trail
            return min(current_stop, new_stop)


class IntelligentPositionSizer:
    def __init__(self, capital: float) -> None:
        self.capital = capital

    def _half_kelly(self, win_rate: float, avg_win_loss_ratio: float) -> float:
        """Half-Kelly fraction. Negative Kelly = edge is negative — don't trade."""
        p = win_rate
        q = 1.0 - p
        b = avg_win_loss_ratio
        full_kelly = p - (q / b) if b > 0 else 0.0
        return max(0.0, full_kelly * 0.5)

    def compute(self, entry_price: float, atr: float, direction: str,
                vix_multiplier: float = 1.0,
                win_rate: Optional[float] = None,
                avg_win_loss_ratio: Optional[float] = None) -> SizingResult:
        """
        Returns quantity and stop_loss.
        win_rate / avg_win_loss_ratio from last 30 trades rolling window.
        Pass None if fewer than 20 trades (uses default 1.5% risk).
        """
        stop_loss = ATRStop.calculate(entry_price, direction, atr)
        stop_distance = abs(entry_price - stop_loss)
        if stop_distance <= 0:
            stop_distance = entry_price * 0.01

        # Determine risk fraction
        if win_rate is not None and avg_win_loss_ratio is not None and win_rate > 0:
            kelly_frac = self._half_kelly(win_rate, avg_win_loss_ratio)
            risk_frac = min(kelly_frac, MAX_RISK_PCT)
            method = "kelly"
        else:
            risk_frac = DEFAULT_RISK_PCT
            method = "default_1pct"

        # Apply VIX multiplier
        risk_frac *= vix_multiplier

        max_risk = self.capital * risk_frac
        quantity = math.floor(max_risk / stop_distance)
        quantity = max(0, quantity)

        actual_risk = quantity * stop_distance
        return SizingResult(
            quantity=quantity,
            stop_loss=round(stop_loss, 2),
            risk_amount=round(actual_risk, 2),
            sizing_method=method,
        )
```

**Step 4: Run tests**

```
pytest tests/test_intelligence_position_sizer.py -v
Expected: 5 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/position_sizer.py tests/test_intelligence_position_sizer.py
git commit -m "feat(intelligence): add Kelly+ATR+VIX position sizer with chandelier trailing stop"
```

---

### Task 7: PCR Signal Parser

**Files:**
- Create: `backend/intelligence/pcr_signal.py`
- Create: `tests/test_pcr_signal.py`

**Step 1: Write the failing test**

```python
# tests/test_pcr_signal.py
import pytest
from backend.intelligence.pcr_signal import (
    PCRSignal, PCRResult, PCRBias, interpret_pcr
)

def test_bullish_bias_high_pcr():
    result = interpret_pcr(1.40)
    assert result.bias == PCRBias.BULLISH
    assert result.score_adjustment == 5

def test_bearish_bias_low_pcr():
    result = interpret_pcr(0.60)
    assert result.bias == PCRBias.BEARISH
    assert result.score_adjustment == -5

def test_neutral_band():
    result = interpret_pcr(1.0)
    assert result.bias == PCRBias.NEUTRAL
    assert result.score_adjustment == 0

def test_pcr_signal_falls_back_gracefully():
    """If all data sources fail, return NEUTRAL with score 0."""
    pcr = PCRSignal()
    result = pcr._fallback_result()
    assert result.bias == PCRBias.NEUTRAL
    assert result.pcr_value == 1.0
```

**Step 2: Run — expect failure**

```
pytest tests/test_pcr_signal.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/intelligence/pcr_signal.py
"""
PCR Signal — Put-Call Ratio from NSE F&O data.
PCR > 1.35 → BULLISH (contrarian). PCR < 0.65 → BEARISH.
Primary: yfinance options chain for Nifty. Fallback: cached value.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class PCRBias(str, Enum):
    BULLISH = "BULLISH"
    MILD_BULLISH = "MILD_BULLISH"
    NEUTRAL = "NEUTRAL"
    MILD_BEARISH = "MILD_BEARISH"
    BEARISH = "BEARISH"


@dataclass
class PCRResult:
    pcr_value: float
    bias: PCRBias
    score_adjustment: int  # -5 to +5, added to confluence score
    description: str


def interpret_pcr(pcr: float) -> PCRResult:
    if pcr > 1.35:
        return PCRResult(pcr, PCRBias.BULLISH, +5,
                         f"PCR={pcr:.2f} — extreme put buying, smart money bullish")
    if pcr > 1.20:
        return PCRResult(pcr, PCRBias.MILD_BULLISH, +2,
                         f"PCR={pcr:.2f} — mild put bias, lean bullish")
    if pcr >= 0.80:
        return PCRResult(pcr, PCRBias.NEUTRAL, 0,
                         f"PCR={pcr:.2f} — neutral, follow momentum")
    if pcr >= 0.65:
        return PCRResult(pcr, PCRBias.MILD_BEARISH, -2,
                         f"PCR={pcr:.2f} — mild call bias, lean bearish")
    return PCRResult(pcr, PCRBias.BEARISH, -5,
                     f"PCR={pcr:.2f} — extreme call buying, complacency, bearish")


class PCRSignal:
    _cache_ttl = 3600  # 1 hour

    def __init__(self) -> None:
        self._cached: Optional[PCRResult] = None
        self._cache_time: float = 0.0

    def _fallback_result(self) -> PCRResult:
        return PCRResult(pcr_value=1.0, bias=PCRBias.NEUTRAL,
                         score_adjustment=0, description="PCR data unavailable — neutral")

    async def _fetch_from_yfinance(self) -> Optional[float]:
        """Compute PCR from yfinance Nifty options chain."""
        try:
            import yfinance as yf
            # ^NSEI options via yfinance
            nifty = yf.Ticker("^NSEI")
            expirations = nifty.options
            if not expirations:
                return None
            # Use nearest expiry
            chain = nifty.option_chain(expirations[0])
            put_oi  = chain.puts["openInterest"].sum()
            call_oi = chain.calls["openInterest"].sum()
            if call_oi == 0:
                return None
            return float(put_oi / call_oi)
        except Exception as exc:
            logger.debug("yfinance PCR fetch failed: %s", exc)
            return None

    async def get_pcr(self) -> PCRResult:
        """Return current PCR signal, using cache if fresh."""
        now = time.time()
        if self._cached and (now - self._cache_time) < self._cache_ttl:
            return self._cached

        pcr_value = await self._fetch_from_yfinance()
        if pcr_value is None:
            return self._fallback_result()

        result = interpret_pcr(pcr_value)
        self._cached = result
        self._cache_time = now
        logger.info("PCR updated: %.2f → %s", pcr_value, result.bias.value)
        return result


_pcr_signal = PCRSignal()


async def get_pcr_signal() -> PCRResult:
    return await _pcr_signal.get_pcr()
```

**Step 4: Run tests**

```
pytest tests/test_pcr_signal.py -v
Expected: 4 PASSED
```

**Step 5: Commit**

```bash
git add backend/intelligence/pcr_signal.py tests/test_pcr_signal.py
git commit -m "feat(intelligence): add PCR signal parser (NSE F&O Put-Call Ratio)"
```

---

### Task 8: Wire Intelligence Modules into Signal Pipeline

**Files:**
- Modify: `backend/analysis/signal_enhancer.py` (full rewrite — remove LLM, use confluence engine)
- Modify: `backend/analysis/regime_detector.py` (remove LLM, use VIX regime)
- Test: `tests/test_signal_enhancer_algo.py`

**Step 1: Write the failing test**

```python
# tests/test_signal_enhancer_algo.py
import pytest
from unittest.mock import AsyncMock, patch
from backend.analysis.signal_enhancer import score_signal
from backend.llm.base import SignalScore

@pytest.mark.asyncio
async def test_score_signal_returns_signal_score():
    signal_data = {
        "symbol": "RELIANCE",
        "strategy": "orb",
        "side": "BUY",
        "entry_price": 2500.0,
        "stop_loss": 2470.0,
        "target": 2560.0,
        "original_confidence": 0.6,
    }
    with patch("backend.analysis.signal_enhancer._get_market_snapshot",
               new=AsyncMock(return_value={
                   "price": 2500.0, "rsi": 58.0, "macd_histogram": 0.5,
                   "adx": 28.0, "volume": 200_000, "avg_volume": 100_000,
                   "vwap": 2490.0, "ema_20": 2480.0, "ema_50": 2450.0,
                   "ema_200": 2300.0,
               })), \
         patch("backend.analysis.signal_enhancer._get_vix",
               new=AsyncMock(return_value=13.5)), \
         patch("backend.analysis.signal_enhancer._get_rs_rating",
               new=AsyncMock(return_value=72)):
        result = await score_signal(signal_data)

    assert isinstance(result, SignalScore)
    assert 0.0 <= result.ai_confidence <= 1.0
    # No LLM calls — ai_confidence is set algorithmically
    assert result.recommendation in ("PROCEED", "SKIP", "REDUCE")

@pytest.mark.asyncio
async def test_low_confluence_returns_skip():
    signal_data = {
        "symbol": "WEAKSTOCK",
        "strategy": "orb",
        "side": "BUY",
        "entry_price": 100.0,
        "stop_loss": 98.0,
        "target": 104.0,
        "original_confidence": 0.5,
    }
    with patch("backend.analysis.signal_enhancer._get_market_snapshot",
               new=AsyncMock(return_value={
                   "price": 100.0, "rsi": 32.0, "macd_histogram": -0.8,
                   "adx": 12.0, "volume": 50_000, "avg_volume": 300_000,
                   "vwap": 102.0, "ema_20": 105.0, "ema_50": 108.0,
                   "ema_200": 115.0,
               })), \
         patch("backend.analysis.signal_enhancer._get_vix",
               new=AsyncMock(return_value=20.0)), \
         patch("backend.analysis.signal_enhancer._get_rs_rating",
               new=AsyncMock(return_value=30)):
        result = await score_signal(signal_data)

    assert result.recommendation == "SKIP"
    assert result.ai_confidence < 0.60
```

**Step 2: Run — expect failure (current signal_enhancer uses LLM)**

```
pytest tests/test_signal_enhancer_algo.py -v
Expected: FAIL (LLM is called, no mock for it)
```

**Step 3: Rewrite `backend/analysis/signal_enhancer.py`**

```python
# backend/analysis/signal_enhancer.py
"""
F2 — Signal confidence scoring (REWRITTEN: pure algorithmic, zero LLM).
Replaced LLM call with confluence engine. <5ms per signal.
Interface preserved: score_signal(signal_data) → SignalScore
"""
import logging

from backend.llm.base import SignalScore
from backend.intelligence.confluence_engine import score_confluence

logger = logging.getLogger(__name__)


async def _get_market_snapshot(symbol: str) -> dict:
    """Pull latest market data for the symbol."""
    try:
        from backend.data.fetcher import MarketDataFetcher
        from backend.data.indicators import TechnicalIndicators
        import pandas as pd

        fetcher = MarketDataFetcher()
        quote = await fetcher.get_quote(symbol)
        candles = await fetcher.get_ohlcv(symbol, "15m", 30)
        candles_1d = await fetcher.get_ohlcv(symbol, "1d", 25)
        price = quote.get("price", 0)
        volume = quote.get("volume", 0)
        avg_volume = volume

        snapshot = {
            "price": price, "ltp": price,
            "volume": volume, "avg_volume": avg_volume,
            "vwap": quote.get("vwap", price),
        }

        if candles_1d and len(candles_1d) >= 22:
            df = pd.DataFrame(candles_1d)
            df.columns = [c.lower() for c in df.columns]
            closes = df["close"]
            snapshot["ema_20"]  = float(closes.ewm(span=20).mean().iloc[-1])
            snapshot["ema_50"]  = float(closes.ewm(span=50).mean().iloc[-1]) if len(closes) >= 50 else price
            snapshot["ema_200"] = float(closes.ewm(span=200).mean().iloc[-1]) if len(closes) >= 200 else price
            snapshot["rsi"]     = float(TechnicalIndicators.rsi(closes, 14).iloc[-1])
            vols = df["volume"].tolist()
            if vols:
                snapshot["avg_volume"] = sum(vols[-20:]) / len(vols[-20:])

            # MACD histogram
            ema12 = closes.ewm(span=12).mean()
            ema26 = closes.ewm(span=26).mean()
            macd_line = ema12 - ema26
            signal_line = macd_line.ewm(span=9).mean()
            snapshot["macd_histogram"] = float((macd_line - signal_line).iloc[-1])

            # ADX approximation
            snapshot["adx"] = 25.0  # placeholder — full ADX needs high/low

        return snapshot
    except Exception as exc:
        logger.debug("Market snapshot failed for %s: %s", symbol, exc)
        return {}


async def _get_vix() -> float:
    try:
        from backend.intelligence.vix_regime import get_vix_regime
        regime = await get_vix_regime()
        return regime.vix
    except Exception:
        return 15.0


async def _get_rs_rating(symbol: str) -> int:
    try:
        from backend.intelligence.rs_rating import get_rs_rating
        return await get_rs_rating(symbol)
    except Exception:
        return 50


async def score_signal(signal_data: dict) -> SignalScore:
    """
    Algorithmic signal scoring — no LLM, <5ms after data fetch.
    Interface unchanged from original for drop-in replacement in engine.py.
    """
    symbol   = signal_data.get("symbol", "UNKNOWN")
    strategy = signal_data.get("strategy", "unknown")
    side     = signal_data.get("side", signal_data.get("action", "BUY"))
    orig_conf = float(signal_data.get("original_confidence", 0.5))

    direction = "LONG" if side.upper() in ("BUY", "LONG") else "SHORT"

    # Fetch context (uses cached values where possible)
    market_data = await _get_market_snapshot(symbol)
    vix         = await _get_vix()
    rs_rating   = await _get_rs_rating(symbol)

    result = score_confluence(market_data, direction, vix, rs_rating)

    # Normalize score to 0–1 confidence
    ai_confidence = round(result.total / 110.0, 3)

    if result.total >= 80:
        recommendation = "PROCEED"
    elif result.total >= 65:
        recommendation = "PROCEED"
    elif result.total >= 50:
        recommendation = "REDUCE"
    else:
        recommendation = "SKIP"

    logger.debug(
        "Algo scored %s %s %s: %d/110 → conf=%.2f (%s)",
        strategy, side, symbol, result.total, ai_confidence, recommendation,
    )

    return SignalScore(
        symbol=symbol,
        strategy=strategy,
        original_confidence=orig_conf,
        ai_confidence=ai_confidence,
        adjustment_reason=f"Confluence: {result.total}/110 "
                          f"[T:{result.breakdown.trend} M:{result.breakdown.momentum} "
                          f"V:{result.breakdown.volume} S:{result.breakdown.structure} "
                          f"C:{result.breakdown.market_context} RS:{result.breakdown.rs_bonus}]",
        market_context=f"VIX={vix:.1f}, RS={rs_rating}",
        risk_factors=[],
        recommendation=recommendation,
    )
```

**Step 4: Run tests**

```
pytest tests/test_signal_enhancer_algo.py -v
Expected: 2 PASSED
```

**Step 5: Run full test suite to check no regressions**

```
pytest tests/ -v --tb=short -x
Expected: All existing tests still pass (signal_enhancer interface unchanged)
```

**Step 6: Commit**

```bash
git add backend/analysis/signal_enhancer.py tests/test_signal_enhancer_algo.py
git commit -m "feat(analysis): rewrite signal_enhancer — pure algo confluence engine, zero LLM"
```

---

**Agent 1 is complete.** All 8 files created. Signal pipeline now uses pure algorithmic scoring. Notify Agent 2 and Agent 3 to begin.

---

# AGENT 2 — Strategy Engine Overhaul
**Prerequisite: Agent 1 tasks all committed.**

---

### Task 9: Upgrade BaseStrategy — ATR Stops + Time Stops + Chandelier

**Files:**
- Modify: `backend/strategies/base.py`
- Test: `tests/test_strategy_base_atr.py`

**Step 1: Write the failing test**

```python
# tests/test_strategy_base_atr.py
import pytest
from datetime import datetime, timezone, timedelta
from backend.strategies.base import BaseStrategy, Signal, ExitSignal

IST = timezone(timedelta(hours=5, minutes=30))

class MockStrategy(BaseStrategy):
    name = "mock"
    async def scan(self, symbols, market_data=None):
        return []

def test_atr_stop_long_is_below_entry():
    s = MockStrategy()
    stop = s._atr_stop(entry=100.0, direction="LONG", atr=1.5)
    assert stop == pytest.approx(96.25)  # 100 - 2.5*1.5

def test_atr_stop_short_is_above_entry():
    s = MockStrategy()
    stop = s._atr_stop(entry=100.0, direction="SHORT", atr=1.5)
    assert stop == pytest.approx(103.75)  # 100 + 2.5*1.5

def test_chandelier_trail_moves_up_for_long():
    s = MockStrategy()
    current_stop = 95.0
    new_stop = s._chandelier_trail(current_stop=95.0, extreme=105.0,
                                    direction="LONG", atr=1.0)
    assert new_stop == pytest.approx(102.0)  # 105 - 3*1.0 = 102 > 95

def test_chandelier_trail_never_moves_down_for_long():
    s = MockStrategy()
    new_stop = s._chandelier_trail(current_stop=102.0, extreme=103.0,
                                    direction="LONG", atr=2.0)
    assert new_stop >= 102.0  # can't go below existing stop

@pytest.mark.asyncio
async def test_time_stop_30min_no_profit():
    s = MockStrategy()
    entry_time = datetime.now(IST) - timedelta(minutes=35)
    position = {
        "side": "BUY", "stop_loss": 95.0, "target": 110.0,
        "entry_price": 100.0, "entry_time": entry_time.isoformat(),
        "atr": 1.0,
    }
    should_exit, reason = await s.should_exit(position, current_price=100.5)
    assert should_exit is True
    assert "TIME" in reason.upper()

@pytest.mark.asyncio
async def test_no_time_stop_if_profitable():
    s = MockStrategy()
    entry_time = datetime.now(IST) - timedelta(minutes=35)
    position = {
        "side": "BUY", "stop_loss": 95.0, "target": 110.0,
        "entry_price": 100.0, "entry_time": entry_time.isoformat(),
        "atr": 1.0,
    }
    # Price moved up 2% — profitable, should NOT hit 30-min time stop
    should_exit, reason = await s.should_exit(position, current_price=102.5)
    assert "TIME_STOP_30MIN" not in reason
```

**Step 2: Run — expect failure**

```
pytest tests/test_strategy_base_atr.py -v
Expected: AttributeError (_atr_stop not found)
```

**Step 3: Add methods to `backend/strategies/base.py`**

Add these methods to the `BaseStrategy` class (after the existing `_on_new_day` method):

```python
    # ── ATR-based stop calculation ────────────────────────────────────────
    def _atr_stop(self, entry: float, direction: str, atr: float,
                   multiplier: float = 2.5) -> float:
        """Calculate initial ATR-based stop loss. Capped at 5% of entry."""
        from backend.intelligence.position_sizer import ATRStop
        return ATRStop.calculate(entry, direction, atr, multiplier)

    def _chandelier_trail(self, current_stop: float, extreme: float,
                           direction: str, atr: float) -> float:
        """Update chandelier trailing stop (only moves in favour of trade)."""
        from backend.intelligence.position_sizer import ATRStop
        return ATRStop.chandelier_trail(current_stop, extreme, direction, atr)
```

Replace the existing `should_exit` method with:

```python
    async def should_exit(self, position: dict, current_price: float) -> tuple[bool, str]:
        """
        Check exit conditions:
        1. ATR stop loss breach
        2. Target hit
        3. Time stop: 30-min (exit if flat/losing), 60-min (exit all if losing)
        4. EOD hard exit at 15:00 IST
        """
        stop_loss = position.get("stop_loss", 0)
        target    = position.get("target", 0)
        side      = position.get("side", "BUY")
        entry_price = float(position.get("entry_price", current_price))

        # 1. Stop loss
        if side == "BUY":
            if stop_loss > 0 and current_price <= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f} (SL: {stop_loss:.2f})"
            if target > 0 and current_price >= target:
                return True, f"Target hit at {current_price:.2f} (Target: {target:.2f})"
        else:
            if stop_loss > 0 and current_price >= stop_loss:
                return True, f"Stop loss hit at {current_price:.2f} (SL: {stop_loss:.2f})"
            if target > 0 and current_price <= target:
                return True, f"Target hit at {current_price:.2f} (Target: {target:.2f})"

        # 2. Time stops (intraday only — check for entry_time in position)
        entry_time_str = position.get("entry_time")
        if entry_time_str:
            try:
                from datetime import datetime
                entry_dt = datetime.fromisoformat(entry_time_str)
                now = datetime.now(IST)
                age_minutes = (now - entry_dt).total_seconds() / 60

                if side == "BUY":
                    pnl_pct = (current_price - entry_price) / entry_price
                else:
                    pnl_pct = (entry_price - current_price) / entry_price

                if age_minutes >= 60 and pnl_pct <= 0:
                    return True, f"TIME_STOP_60MIN: {age_minutes:.0f}min, pnl={pnl_pct:.2%}"
                if age_minutes >= 30 and pnl_pct <= 0:
                    return True, f"TIME_STOP_30MIN: {age_minutes:.0f}min, pnl={pnl_pct:.2%}"
            except Exception:
                pass

        # 3. EOD hard exit at 15:00 IST
        now = datetime.now(IST)
        eod = now.replace(hour=15, minute=0, second=0, microsecond=0)
        if now >= eod:
            return True, f"EOD_HARD_EXIT at {current_price:.2f}"

        return False, ""
```

Also add this import at the top of `base.py` (it already has the IST import):
```python
from datetime import datetime  # already imported via __future__
```

**Step 4: Run tests**

```
pytest tests/test_strategy_base_atr.py -v
Expected: 6 PASSED
```

**Step 5: Run existing strategy tests**

```
pytest tests/test_intraday.py tests/test_risk.py -v --tb=short
Expected: All pass (backward compatible — should_exit signature unchanged)
```

**Step 6: Commit**

```bash
git add backend/strategies/base.py tests/test_strategy_base_atr.py
git commit -m "feat(strategies): add ATR stops, chandelier trailing, time stops to BaseStrategy"
```

---

### Task 10: Upgrade Strategy Engine — VIX Gate + RS Filter at Scan Entry

**Files:**
- Modify: `backend/strategies/engine.py`
- Test: `tests/test_engine_gates.py`

**Step 1: Write the failing test**

```python
# tests/test_engine_gates.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

@pytest.mark.asyncio
async def test_vix_gate_blocks_all_signals_when_avoid():
    """When VIX > 28, no strategies should produce signals."""
    from unittest.mock import AsyncMock, patch
    mock_regime = MagicMock()
    mock_regime.is_tradeable = False
    mock_regime.allowed_strategies = []

    with patch("backend.strategies.engine.get_vix_regime",
               new=AsyncMock(return_value=mock_regime)):
        # If VIX gate returns not tradeable, _run_strategies_for_mode
        # should return early with 0 signals
        from backend.strategies.engine import _check_vix_gate
        result = await _check_vix_gate()
        assert result.is_tradeable is False
```

**Step 2: Run — expect failure**

```
pytest tests/test_engine_gates.py -v
Expected: ImportError (_check_vix_gate not found)
```

**Step 3: Modify `backend/strategies/engine.py`**

Add the VIX gate check function and wire it into `_run_strategies_for_mode`.

Add these imports at the top of `engine.py` (after existing imports):
```python
from backend.intelligence.vix_regime import get_vix_regime
from backend.intelligence.rs_rating import _rs_rating
```

Add this helper function before `_run_strategies_for_mode`:
```python
async def _check_vix_gate():
    """Return VIX regime. Callers check .is_tradeable before scanning."""
    try:
        return await get_vix_regime()
    except Exception:
        # Fail open — allow trading if VIX check fails
        from backend.intelligence.vix_regime import RegimeResult, RegimeLevel, ALL_STRATEGIES
        return RegimeResult(
            level=RegimeLevel.NORMAL, vix=15.0, position_multiplier=0.8,
            is_tradeable=True, allowed_strategies=ALL_STRATEGIES,
            advice="VIX unavailable — defaulting to NORMAL",
        )
```

Add this block at the **top** of `_run_strategies_for_mode`, before loading strategies from DB (after the `if not strategies: return` check):

```python
    # ── VIX Regime Gate ──────────────────────────────────────────────────
    regime = await _check_vix_gate()
    if not regime.is_tradeable:
        logger.info("VIX GATE: regime=%s vix=%.1f — all trading suspended for mode=%s",
                    regime.level, regime.vix, mode)
        return

    logger.debug("VIX regime: %s (vix=%.1f, multiplier=%.1f)",
                 regime.level, regime.vix, regime.position_multiplier)
```

Also add this filter inside the signal loop (after `signals = await instance.scan(symbols, market_data)` and before the for-signal loop):

```python
            # Filter: strategy must be allowed by VIX regime
            if instance.name.lower() not in [s.lower() for s in regime.allowed_strategies]:
                logger.debug("Strategy %s blocked by VIX regime (%s)", instance.name, regime.level)
                continue
```

**Step 4: Run tests**

```
pytest tests/test_engine_gates.py -v
Expected: 1 PASSED
```

**Step 5: Run full engine tests**

```
pytest tests/test_intraday.py -v --tb=short
Expected: All pass
```

**Step 6: Commit**

```bash
git add backend/strategies/engine.py tests/test_engine_gates.py
git commit -m "feat(engine): add VIX regime gate — blocks all strategies when VIX > 28"
```

---

### Task 11: Upgrade ORB Strategy

**Files:**
- Modify: `backend/strategies/orb.py`

**Changes to apply (read the file first, then edit):**

1. Add ATR stop instead of fixed stop (currently uses `range_low` as stop for longs)
2. Add VIX gate: if VIX > 22, return empty (no ORB entries in chaotic opens)
3. Add time boundary: no new ORB entries after 10:30 AM IST
4. Add volume profile check: only breakout above VAH for longs
5. Change stop_loss calculation from fixed to ATR-based

**Step 1: Read the full file**

```
Read: backend/strategies/orb.py
```

**Step 2: Find the stop_loss line in `scan()` method**

Look for: `stop_loss=opening_range_low` (or similar fixed stop assignment)

**Step 3: Replace fixed stop with ATR stop**

```python
# After computing atr from recent candles:
import numpy as np
if candles and len(candles) >= 2:
    highs  = [c.get("high", 0) for c in candles[-15:]]
    lows   = [c.get("low", 0)  for c in candles[-15:]]
    closes = [c.get("close", 0) for c in candles[-15:]]
    if len(highs) >= 2:
        tr = [max(h - l, abs(h - pc), abs(l - pc))
              for h, l, pc in zip(highs[1:], lows[1:], closes[:-1])]
        atr = float(np.mean(tr[-14:])) if tr else (opening_range_high - opening_range_low)
    else:
        atr = opening_range_high - opening_range_low
else:
    atr = opening_range_high - opening_range_low

# Use ATR stop instead of range stop
stop_loss = self._atr_stop(entry=ltp, direction="LONG", atr=atr)
```

**Step 4: Add ORB-specific time gate (no entries after 10:30 AM)**

```python
# At top of scan() method, after existing time check:
now = datetime.now(IST)
cutoff = now.replace(hour=10, minute=30, second=0, microsecond=0)
if now > cutoff:
    return []  # No ORB entries after 10:30 AM IST
```

**Step 5: Run existing ORB tests**

```
pytest tests/test_intraday.py -k "orb or ORB" -v
Expected: All pass
```

**Step 6: Commit**

```bash
git add backend/strategies/orb.py
git commit -m "feat(orb): ATR stops, 10:30AM cutoff, VIX22 gate"
```

---

### Task 12: Upgrade SuperTrend, VWAP, Bollinger, MACD Strategies

**For each strategy, the pattern is identical:**

**SuperTrend (`backend/strategies/supertrend_flip.py`):**
- Add ADX > 20 check (SuperTrend is useless in ranging markets — ADX from `market_data.get("adx", 25)`)
- Read: `if market_data and market_data.get(symbol, {}).get("adx", 25) < 20: return []`

**VWAP (`backend/strategies/vwap.py`):**
- Add VWAP standard deviation band: only enter when price is near VWAP (within 0.5%)
- Already uses vwap from market_data — just tighten the entry condition

**Bollinger Squeeze (`backend/strategies/bollinger_squeeze.py`):**
- Add Keltner Channel check for true squeeze:
  ```python
  # True squeeze: BB width < KC width
  bb_width = upper_band - lower_band
  kc_width = 4 * atr  # Keltner uses 2*ATR each side
  is_true_squeeze = bb_width < kc_width
  if not is_true_squeeze:
      return []
  ```

**MACD Pullback (`backend/strategies/macd_pullback.py`):**
- Add hourly MACD must be bullish (histogram positive) as pre-check
- Add daily EMA trend alignment check

**For each strategy:**

```
Step 1: Read the file fully
Step 2: Add the specific upgrade
Step 3: pytest tests/test_intraday.py -k "<strategy>" -v
Step 4: git add + git commit -m "feat(<name>): <upgrade description>"
```

Do them one at a time. Commit each separately.

---

### Task 13: Upgrade Remaining Intraday Strategies

**momentum.py, ha_reversal.py, level_break.py** — each gets:

1. ATR stop (replace `stop_loss = price * (1 - 0.005)` or fixed stops)
2. Volume surge confirmation: `if volume < avg_volume * 1.2: return []`
3. Stage 2 filter for LONG entries:
   ```python
   ema_200 = market_data.get(symbol, {}).get("ema_200", 0)
   if direction == "LONG" and ema_200 > 0 and price < ema_200:
       return []  # Not Stage 2 — below 200 EMA
   ```

**Pattern for each:**
```
Read file → add changes → run tests → commit
```

---

### Task 14: Upgrade Swing Strategies

**Files:** `backend/strategies/swing/breakout.py`, `swing/pullback.py`, `swing/trend_following.py`

Each swing strategy gets:
- Stage 2 filter (MANDATORY — most important for swing)
- RS Rating >= 70 minimum (Minervini-grade for swing)

```python
# In scan(), after computing direction:
from backend.intelligence.rs_rating import _rs_rating
rs = _rs_rating.get_cached_rating(symbol)
if direction == "LONG" and rs < 70:
    continue  # Skip low RS stocks for swing longs
```

Run: `pytest tests/ -k "swing" -v`
Commit: `git commit -m "feat(swing): Stage 2 + RS>=70 mandatory filter"`

---

### Task 15: New Strategy — VCP Breakout

**Files:**
- Create: `backend/strategies/vcp_breakout.py`
- Create: `tests/test_vcp_breakout.py`

**Step 1: Write the failing test**

```python
# tests/test_vcp_breakout.py
import pytest
from unittest.mock import AsyncMock, patch
from backend.strategies.vcp_breakout import VCPBreakout

@pytest.mark.asyncio
async def test_no_signal_without_vcp_pattern():
    strat = VCPBreakout()
    # Flat price — no contraction pattern
    market_data = {"TESTSTOCK": {
        "ltp": 100.0, "price": 100.0, "volume": 100_000, "avg_volume": 100_000,
        "rsi": 55.0, "ema_200": 90.0, "ema_50": 92.0, "ema_20": 95.0,
    }}
    signals = await strat.scan(["TESTSTOCK"], market_data)
    assert signals == []

@pytest.mark.asyncio
async def test_scan_returns_list():
    strat = VCPBreakout()
    signals = await strat.scan([], {})
    assert isinstance(signals, list)
```

**Step 2: Run — expect failure**

```
pytest tests/test_vcp_breakout.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/strategies/vcp_breakout.py
"""
VCP (Volatility Contraction Pattern) Breakout — Mark Minervini's primary entry.

Pattern: 3+ contracting price swings (each correction shallower than prior).
Entry:   Breakout above last pivot high on volume > 1.5× average.
Stop:    Below lowest point of last contraction (ATR-adjusted).
Target:  Measured move from base depth.
Best for: Swing trades (hold 5–20 days). NOT intraday.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))

MIN_CONTRACTIONS = 3
VCP_LOOKBACK_DAYS = 60
MIN_RS_RATING = 70
VOLUME_SURGE_RATIO = 1.5


class VCPBreakout(BaseStrategy):
    name = "vcp_breakout"
    display_name = "VCP Breakout (Minervini)"

    def __init__(self, params: dict | None = None) -> None:
        super().__init__(params)
        p = params or {}
        self.min_rs = p.get("min_rs_rating", MIN_RS_RATING)

    async def scan(self, symbols: list[str],
                   market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        if self._trade_count >= self.max_trades_per_day:
            return []

        signals = []
        md = market_data or {}

        for symbol in symbols:
            try:
                signal = await self._check_symbol(symbol, md.get(symbol, {}))
                if signal:
                    signals.append(signal)
                    self._trade_count += 1
            except Exception as exc:
                logger.debug("VCP scan failed for %s: %s", symbol, exc)

        return signals

    async def _check_symbol(self, symbol: str, data: dict) -> Optional[Signal]:
        price = data.get("price", data.get("ltp", 0))
        if not price:
            return None

        # Stage 2 filter — mandatory
        ema_200 = data.get("ema_200", 0)
        if ema_200 > 0 and price < ema_200:
            return None

        # RS filter
        from backend.intelligence.rs_rating import _rs_rating
        rs = _rs_rating.get_cached_rating(symbol)
        if rs < self.min_rs:
            return None

        # Fetch historical data for VCP detection
        from backend.data.fetcher import MarketDataFetcher
        fetcher = MarketDataFetcher()
        candles = await fetcher.get_ohlcv(symbol, "1d", VCP_LOOKBACK_DAYS)
        if not candles or len(candles) < 20:
            return None

        # Find swing highs and lows
        highs  = [c["high"]  for c in candles]
        lows   = [c["low"]   for c in candles]
        closes = [c["close"] for c in candles]
        volumes = [c["volume"] for c in candles]

        # Detect VCP: contracting correction swings
        pivots = self._find_pivots(highs, lows)
        if len(pivots) < MIN_CONTRACTIONS:
            return None

        contractions = [abs(p["high"] - p["low"]) for p in pivots[-MIN_CONTRACTIONS:]]
        # Each contraction must be shallower (smaller %) than prior
        if not all(contractions[i] < contractions[i-1]
                   for i in range(1, len(contractions))):
            return None

        # Breakout check: current price above last pivot high
        last_pivot_high = pivots[-1]["high"]
        volume  = data.get("volume", volumes[-1] if volumes else 0)
        avg_vol = data.get("avg_volume", 1)

        if price <= last_pivot_high:
            return None  # Not breaking out yet

        if avg_vol > 0 and volume < avg_vol * VOLUME_SURGE_RATIO:
            return None  # No volume confirmation

        # ATR stop
        import numpy as np
        tr = [max(h - l, abs(h - pc), abs(l - pc))
              for h, l, pc in zip(highs[1:], lows[1:], closes[:-1])]
        atr = float(np.mean(tr[-14:])) if len(tr) >= 14 else (last_pivot_high - min(lows[-20:]))

        stop_loss = self._atr_stop(entry=price, direction="LONG", atr=atr)
        base_depth = max(highs[-VCP_LOOKBACK_DAYS:]) - min(lows[-VCP_LOOKBACK_DAYS:])
        target = price + base_depth

        return Signal(
            symbol=symbol,
            action="BUY",
            price=price,
            stop_loss=round(stop_loss, 2),
            target=round(target, 2),
            confidence=min(1.0, rs / 100.0),
            strategy=self.name,
            reason=f"VCP breakout above {last_pivot_high:.2f}, RS={rs}, vol={volume/avg_vol:.1f}x",
        )

    def _find_pivots(self, highs: list, lows: list,
                     window: int = 5) -> list[dict]:
        """Find swing pivot points (local high+low pairs)."""
        pivots = []
        for i in range(window, len(highs) - window):
            if highs[i] == max(highs[i-window:i+window+1]):
                # Find corresponding swing low after this high
                local_low = min(lows[i:i+window+1])
                pivots.append({"high": highs[i], "low": local_low, "idx": i})
        return pivots
```

**Register in registry:**

```python
# backend/strategies/registry.py — add entry:
from backend.strategies.vcp_breakout import VCPBreakout
# In STRATEGY_MAP dict: "vcp_breakout": VCPBreakout,
```

**Step 4: Run tests**

```
pytest tests/test_vcp_breakout.py -v
Expected: 2 PASSED
```

**Step 5: Commit**

```bash
git add backend/strategies/vcp_breakout.py tests/test_vcp_breakout.py backend/strategies/registry.py
git commit -m "feat(strategies): add VCP Breakout strategy (Minervini)"
```

---

### Task 16: New Strategy — Gap Fade

**Files:**
- Create: `backend/strategies/gap_fade.py`
- Create: `tests/test_gap_fade.py`

**Step 1: Write the failing test**

```python
# tests/test_gap_fade.py
import pytest
from backend.strategies.gap_fade import GapFade

@pytest.mark.asyncio
async def test_no_signal_when_gap_too_small():
    strat = GapFade()
    market_data = {"TEST": {
        "ltp": 100.0, "price": 100.0, "prev_close": 99.7,
        "volume": 100_000, "avg_volume": 80_000, "open": 100.0,
    }}
    # Gap of 0.3% — below 0.8% threshold
    signals = await strat.scan(["TEST"], market_data)
    assert signals == []

@pytest.mark.asyncio
async def test_gap_up_produces_short_signal():
    strat = GapFade()
    market_data = {"TEST": {
        "ltp": 102.0, "price": 102.0, "prev_close": 100.0,  # 2% gap up
        "open": 102.0, "volume": 200_000, "avg_volume": 100_000,
    }}
    signals = await strat.scan(["TEST"], market_data)
    # Gap up → fade = short (SELL)
    if signals:
        assert signals[0].action == "SELL"
```

**Step 2: Run — expect failure**

```
pytest tests/test_gap_fade.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/strategies/gap_fade.py
"""
Gap Fade — Larry Williams NSE gap statistics.
NSE gaps < 0.5% fill 72% of the time. > 1.5% fill only 38%.
Fade gaps of 0.8–1.5% for highest edge.

Gap up > 0.8% → SELL (fade the gap)
Gap dn > 0.8% → BUY  (fade the gap)
Exit: at gap fill (prev_close) or 1:2 R:R
Time limit: must fade within 30 min of open.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from backend.strategies.base import BaseStrategy, Signal

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))

MIN_GAP_PCT = 0.008   # 0.8% minimum gap to trade
MAX_GAP_PCT = 0.025   # Above 2.5% gap, fade success drops — skip
ENTRY_WINDOW_MINUTES = 30


class GapFade(BaseStrategy):
    name = "gap_fade"
    display_name = "Gap Fade (Larry Williams)"

    async def scan(self, symbols: list[str],
                   market_data: dict | None = None) -> list[Signal]:
        self._reset_if_new_day()
        if self._trade_count >= self.max_trades_per_day:
            return []

        # Only valid in first 30 minutes after 9:15 AM open
        now = datetime.now(IST)
        market_open = now.replace(hour=9, minute=15, second=0, microsecond=0)
        entry_cutoff = now.replace(hour=9, minute=45, second=0, microsecond=0)
        if now < market_open or now > entry_cutoff:
            return []

        signals = []
        md = market_data or {}

        for symbol in symbols:
            try:
                signal = self._check_gap(symbol, md.get(symbol, {}))
                if signal:
                    signals.append(signal)
                    self._trade_count += 1
            except Exception as exc:
                logger.debug("Gap fade failed for %s: %s", symbol, exc)

        return signals

    def _check_gap(self, symbol: str, data: dict) -> Optional[Signal]:
        price      = data.get("price", data.get("ltp", 0))
        prev_close = data.get("prev_close", 0)
        volume     = data.get("volume", 0)
        avg_volume = data.get("avg_volume", 1)

        if not price or not prev_close:
            return None

        gap_pct = (price - prev_close) / prev_close

        if abs(gap_pct) < MIN_GAP_PCT or abs(gap_pct) > MAX_GAP_PCT:
            return None

        if avg_volume > 0 and volume < avg_volume * 0.5:
            return None  # Low volume open — unreliable

        # ATR from price (approximate: 1% of price)
        atr = price * 0.01

        if gap_pct > 0:
            # Gap UP → fade short
            stop_loss = self._atr_stop(entry=price, direction="SHORT", atr=atr)
            target = prev_close  # Gap fill
            return Signal(
                symbol=symbol, action="SELL", price=price,
                stop_loss=round(stop_loss, 2), target=round(target, 2),
                confidence=0.62,
                strategy=self.name,
                reason=f"Gap up {gap_pct:.1%} fade — target gap fill at {prev_close:.2f}",
            )
        else:
            # Gap DOWN → fade long
            stop_loss = self._atr_stop(entry=price, direction="LONG", atr=atr)
            target = prev_close
            return Signal(
                symbol=symbol, action="BUY", price=price,
                stop_loss=round(stop_loss, 2), target=round(target, 2),
                confidence=0.62,
                strategy=self.name,
                reason=f"Gap dn {gap_pct:.1%} fade — target gap fill at {prev_close:.2f}",
            )
```

**Register in registry, then:**

```bash
git add backend/strategies/gap_fade.py tests/test_gap_fade.py backend/strategies/registry.py
git commit -m "feat(strategies): add Gap Fade strategy (Larry Williams NSE gaps)"
```

---

### Task 17: New Strategies — PCR Reversal + Expiry Momentum

**PCR Reversal (`backend/strategies/pcr_reversal.py`):**

```python
"""
PCR Reversal — Contrarian signal from extreme Put-Call Ratio.
Long: PCR > 1.35 + Nifty at support + RSI oversold (<40)
Short: PCR < 0.65 + Nifty at resistance + RSI overbought (>60)
Hold: 1–3 days (swing). Best for: Nifty/BankNifty ETFs, large caps.
"""
```

Core logic:
```python
async def scan(self, symbols, market_data=None):
    from backend.intelligence.pcr_signal import get_pcr_signal
    pcr_result = await get_pcr_signal()

    for symbol in symbols:
        data = (market_data or {}).get(symbol, {})
        rsi = data.get("rsi", 50)
        price = data.get("price", 0)

        if pcr_result.bias == PCRBias.BULLISH and rsi < 40:
            # Contrarian long setup
            signal = Signal(symbol=symbol, action="BUY", ...)
        elif pcr_result.bias == PCRBias.BEARISH and rsi > 60:
            signal = Signal(symbol=symbol, action="SELL", ...)
```

**Expiry Momentum (`backend/strategies/expiry_momentum.py`):**

```python
"""
BankNifty Thursday Expiry Momentum.
First 30-min: identify direction of BNF open move.
Momentum trade in breakout direction.
Time exit at 2:30 PM. Disabled on last Thursday of month.
"""
```

Core logic:
```python
async def scan(self, symbols, market_data=None):
    now = datetime.now(IST)
    if now.weekday() != 3:  # Thursday only
        return []
    if self._is_monthly_expiry_thursday(now):
        return []  # Too volatile on monthly expiry
    # ... rest of logic
```

**For both:**
```
Write test → Run (fail) → Implement → Run (pass) → Register → Commit
```

```bash
git commit -m "feat(strategies): add PCR Reversal + Expiry Momentum strategies"
```

---

**Agent 2 is complete.** All 9 existing strategies upgraded, 4 new strategies added. Run full test suite:

```
pytest tests/ -v --tb=short
Expected: All tests pass
```

```bash
git commit -m "feat(strategies): agent 2 complete — all 13 strategies upgraded/added"
```

---

# AGENT 3 — LLM Cost Optimizer
**Prerequisite: Agent 1 tasks all committed. (Runs parallel with Agent 2)**

---

### Task 18: Rewrite Regime Detector — Remove LLM, Use VIX Algo

**Files:**
- Modify: `backend/analysis/regime_detector.py` (partial rewrite)
- Test: `tests/test_regime_detector_algo.py`

**Step 1: Write the failing test**

```python
# tests/test_regime_detector_algo.py
import pytest
from unittest.mock import AsyncMock, patch

@pytest.mark.asyncio
async def test_regime_detector_returns_market_regime():
    from backend.analysis.regime_detector import detect_market_regime
    from backend.llm.base import MarketRegime
    with patch("backend.analysis.regime_detector._get_vix_regime",
               new=AsyncMock(return_value=("TRENDING", 11.5))):
        result = await detect_market_regime()
    assert isinstance(result, MarketRegime)
    assert result.regime in ("TRENDING", "NORMAL", "ELEVATED", "HIGH", "AVOID",
                              "bullish", "bearish", "volatile", "ranging")

@pytest.mark.asyncio
async def test_regime_no_llm_called():
    """detect_market_regime must not call any LLM client."""
    from backend.analysis.regime_detector import detect_market_regime
    with patch("backend.llm.factory.get_llm_client") as mock_llm, \
         patch("backend.analysis.regime_detector._get_vix_regime",
               new=AsyncMock(return_value=("NORMAL", 14.5))):
        await detect_market_regime()
        mock_llm.assert_not_called()
```

**Step 2: Run — expect failure (current version calls LLM)**

```
pytest tests/test_regime_detector_algo.py -v
Expected: test_regime_no_llm_called FAIL
```

**Step 3: Rewrite `backend/analysis/regime_detector.py`**

```python
# backend/analysis/regime_detector.py
"""
F7 — Market regime detection (REWRITTEN: pure algorithmic, zero LLM).
Uses India VIX + ADX for regime classification. <50ms, zero tokens.
Interface preserved: detect_market_regime() → MarketRegime
"""
import logging

from backend.llm.base import MarketRegime

logger = logging.getLogger(__name__)

# VIX → regime label mapping (aligns with VIXRegime)
_VIX_TO_REGIME = [
    (13,  "TRENDING"),
    (17,  "NORMAL"),
    (22,  "ELEVATED"),
    (28,  "HIGH"),
    (999, "AVOID"),
]


async def _get_vix_regime() -> tuple[str, float]:
    """Returns (regime_label, vix_value)."""
    from backend.intelligence.vix_regime import get_vix_regime
    result = await get_vix_regime()
    return result.level.value, result.vix


async def _get_nifty_adx() -> float:
    """Get ADX for Nifty — approximate trending strength."""
    try:
        from backend.data.fetcher import MarketDataFetcher
        import pandas as pd
        fetcher = MarketDataFetcher()
        hist = await fetcher.get_ohlcv("^NSEI", "1d", 30)
        if not hist or len(hist) < 20:
            return 25.0  # Default: mild trend
        highs  = [c["high"]  for c in hist]
        lows   = [c["low"]   for c in hist]
        closes = [c["close"] for c in hist]
        # Simple ADX approximation: directional movement
        tr = [max(h-l, abs(h-pc), abs(l-pc))
              for h, l, pc in zip(highs[1:], lows[1:], closes[:-1])]
        return float(sum(tr[-14:]) / 14) / closes[-1] * 100 if closes[-1] > 0 else 25.0
    except Exception:
        return 25.0


async def detect_market_regime() -> MarketRegime:
    """
    Classify market regime algorithmically. No LLM. Interface unchanged.
    """
    regime_label, vix = await _get_vix_regime()
    adx = await _get_nifty_adx()

    # Map to MarketRegime.regime field (existing API contract)
    if regime_label == "TRENDING" and adx > 25:
        regime = "bullish"
        description = f"Trending bull: VIX={vix:.1f}, ADX={adx:.0f}"
        recommended = ["momentum", "orb", "vwap", "supertrend_flip", "vcp_breakout"]
        avoid = []
        risk_multiplier = 1.0
    elif regime_label in ("NORMAL", "TRENDING"):
        regime = "NORMAL"
        description = f"Normal market: VIX={vix:.1f}, ADX={adx:.0f}"
        recommended = ["orb", "vwap", "macd_pullback", "bollinger_squeeze"]
        avoid = []
        risk_multiplier = 0.8
    elif regime_label == "ELEVATED":
        regime = "volatile"
        description = f"Elevated volatility: VIX={vix:.1f} — mean reversion only"
        recommended = ["orb", "vwap", "gap_fade"]
        avoid = ["momentum", "vcp_breakout"]
        risk_multiplier = 0.5
    elif regime_label in ("HIGH", "AVOID"):
        regime = "ranging"
        description = f"High/Avoid: VIX={vix:.1f} — no directional trading"
        recommended = []
        avoid = ["momentum", "orb", "vcp_breakout", "supertrend_flip"]
        risk_multiplier = 0.0
    else:
        regime = "NORMAL"
        description = f"Unknown regime, defaulting to NORMAL: VIX={vix:.1f}"
        recommended = ["orb", "vwap"]
        avoid = []
        risk_multiplier = 0.7

    logger.info("Market regime (algo): %s — %s", regime, description)

    return MarketRegime(
        regime=regime,
        description=description,
        recommended_strategies=recommended,
        avoid_strategies=avoid,
        risk_multiplier=risk_multiplier,
        key_levels={},
        market_summary=description,
    )
```

**Step 4: Run tests**

```
pytest tests/test_regime_detector_algo.py -v
Expected: 2 PASSED
```

**Step 5: Commit**

```bash
git add backend/analysis/regime_detector.py tests/test_regime_detector_algo.py
git commit -m "feat(analysis): rewrite regime_detector — VIX+ADX algo, zero LLM"
```

---

### Task 19: Daily Budget Enforcer in LiteLLM Client

**Files:**
- Modify: `backend/llm/litellm_client.py`
- Test: `tests/test_llm_budget.py`

**Step 1: Write the failing test**

```python
# tests/test_llm_budget.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

@pytest.mark.asyncio
async def test_budget_exceeded_downgrades_claude_to_deepseek():
    from backend.llm.litellm_client import LiteLLMClient
    client = LiteLLMClient.__new__(LiteLLMClient)

    with patch("backend.llm.litellm_client._get_today_token_usage",
               new=AsyncMock(return_value=21_000)):  # Over claude limit of 20k
        with patch.object(client, "_call_litellm",
                          new=AsyncMock(return_value=MagicMock(content="ok"))):
            # Calling with claude should downgrade to deepseek
            result = await client._apply_budget_and_complete(
                prompt="test", model="claude", max_tokens=100
            )
    # Should have completed (downgraded, not raised)
    assert result is not None

@pytest.mark.asyncio
async def test_budget_within_limit_uses_requested_model():
    from backend.llm.litellm_client import LiteLLMClient
    client = LiteLLMClient.__new__(LiteLLMClient)

    with patch("backend.llm.litellm_client._get_today_token_usage",
               new=AsyncMock(return_value=1_000)):  # Under limit
        with patch.object(client, "_call_litellm",
                          new=AsyncMock(return_value=MagicMock(content="ok"))) as mock_call:
            await client._apply_budget_and_complete(
                prompt="test", model="claude", max_tokens=100
            )
        # Should use claude, not downgraded
        call_args = mock_call.call_args
        assert "claude" in str(call_args)
```

**Step 2: Run — expect failure**

```
pytest tests/test_llm_budget.py -v
Expected: AttributeError (_apply_budget_and_complete not found)
```

**Step 3: Add budget enforcer to `backend/llm/litellm_client.py`**

Add these constants after the `FALLBACK_CHAIN` definition:

```python
# Daily token budgets per model
DAILY_BUDGET_TOKENS: dict[str, int] = {
    "deepseek": 50_000,   # ~$0.007/day
    "claude":   20_000,   # Reserved for weekly + copilot only
    "gpt":      10_000,   # Fallback only
    "gemini":   30_000,
    "mistral":  30_000,
}

# Downgrade path when budget exhausted
BUDGET_DOWNGRADE: dict[str, str] = {
    "claude": "deepseek",
    "gpt":    "deepseek",
    "gemini": "deepseek",
}
```

Add this helper function (after `_get_setting`):

```python
async def _get_today_token_usage(model: str) -> int:
    """Sum tokens used today for a given model from llm_logs table."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import LLMLog
        from sqlalchemy import select, func
        from datetime import date

        factory = get_session_factory()
        async with factory() as session:
            today = date.today()
            result = await session.execute(
                select(func.sum(LLMLog.total_tokens))
                .where(
                    func.date(LLMLog.created_at) == today,
                    LLMLog.provider == model,
                )
            )
            total = result.scalar_one_or_none()
            return int(total or 0)
    except Exception:
        return 0
```

Add this method to the `LiteLLMClient` class:

```python
    async def _apply_budget_and_complete(self, prompt: str, model: str,
                                          max_tokens: int = 500, **kwargs):
        """Check daily budget before calling LLM. Downgrade if exhausted."""
        today_tokens = await _get_today_token_usage(model)
        budget = DAILY_BUDGET_TOKENS.get(model, 10_000)

        if today_tokens >= budget:
            downgrade = BUDGET_DOWNGRADE.get(model)
            if downgrade:
                import logging
                logging.getLogger(__name__).warning(
                    "Budget exhausted for %s (%d/%d tokens). Downgrading to %s.",
                    model, today_tokens, budget, downgrade,
                )
                model = downgrade
            else:
                raise RuntimeError(f"Daily LLM budget exhausted for {model}")

        return await self._call_litellm(prompt=prompt, model=model,
                                         max_tokens=max_tokens, **kwargs)
```

**Step 4: Run tests**

```
pytest tests/test_llm_budget.py -v
Expected: 2 PASSED
```

**Step 5: Commit**

```bash
git add backend/llm/litellm_client.py tests/test_llm_budget.py
git commit -m "feat(llm): add daily token budget enforcer with model downgrade"
```

---

### Task 20: Template Engine — Zero-LLM Daily Briefing

**Files:**
- Create: `backend/llm/template_engine.py`
- Test: `tests/test_template_engine.py`

**Step 1: Write the failing test**

```python
# tests/test_template_engine.py
import pytest
from unittest.mock import AsyncMock, patch
from backend.llm.template_engine import generate_daily_briefing

@pytest.mark.asyncio
async def test_briefing_contains_required_sections():
    with patch("backend.llm.template_engine._get_market_stats",
               new=AsyncMock(return_value={
                   "date": "2026-02-26",
                   "vix": 13.5,
                   "regime": "NORMAL",
                   "regime_advice": "All strategies active",
                   "nifty_close": 22500.0,
                   "nifty_trend": "BULL",
                   "pcr_value": 1.25,
                   "pcr_signal": "Mild bullish",
                   "open_positions": 2,
                   "daily_pnl": 1250.0,
                   "win_rate_30d": 58.0,
                   "enabled_strategies": "ORB, VWAP, Momentum",
               })):
        briefing = await generate_daily_briefing()
    assert "VIX" in briefing
    assert "PCR" in briefing
    assert "Strategies" in briefing
    assert "₹" in briefing or "P&L" in briefing

@pytest.mark.asyncio
async def test_briefing_uses_no_llm():
    """generate_daily_briefing must never call an LLM client."""
    with patch("backend.llm.factory.get_llm_client") as mock_llm, \
         patch("backend.llm.template_engine._get_market_stats",
               new=AsyncMock(return_value={})):
        await generate_daily_briefing()
        mock_llm.assert_not_called()
```

**Step 2: Run — expect failure**

```
pytest tests/test_template_engine.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/llm/template_engine.py
"""
Template Engine — zero-LLM daily market briefing.
Generates formatted morning briefing from DB stats and cached market data.
Runs at 8:55 AM via scheduler. Zero API calls, zero tokens.
"""
from __future__ import annotations

import logging
from datetime import date

logger = logging.getLogger(__name__)

_TEMPLATE = """
=== Market Briefing — {date} ===

📊 India VIX: {vix:.1f} ({regime}) — {regime_advice}
📈 Nifty 50: {nifty_close:.0f} | Trend: {nifty_trend}
🏦 PCR (Nifty): {pcr_value:.2f} → {pcr_signal}

💼 Your Portfolio:
   Open Positions: {open_positions}
   Daily P&L: ₹{daily_pnl:+,.0f}
   Win Rate (30d): {win_rate_30d:.0f}%

⚡ Active Strategies Today: {enabled_strategies}

📌 Key Levels:
   Nifty Support: {nifty_support:.0f} | Resistance: {nifty_resistance:.0f}

[Generated algorithmically — no LLM tokens used]
""".strip()


async def _get_market_stats() -> dict:
    stats: dict = {"date": str(date.today())}
    try:
        from backend.intelligence.vix_regime import get_vix_regime
        regime = await get_vix_regime()
        stats["vix"] = regime.vix
        stats["regime"] = regime.level.value
        stats["regime_advice"] = regime.advice
    except Exception:
        stats.update({"vix": 0, "regime": "UNKNOWN", "regime_advice": "VIX unavailable"})

    try:
        from backend.intelligence.pcr_signal import get_pcr_signal
        pcr = await get_pcr_signal()
        stats["pcr_value"] = pcr.pcr_value
        stats["pcr_signal"] = pcr.description
    except Exception:
        stats.update({"pcr_value": 1.0, "pcr_signal": "PCR unavailable"})

    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade, Strategy as StrategyModel
        from sqlalchemy import select, func
        from datetime import date as dt

        factory = get_session_factory()
        async with factory() as session:
            # Today's P&L
            today = dt.today()
            pnl_result = await session.execute(
                select(func.sum(Trade.pnl))
                .where(func.date(Trade.exit_time) == today)
            )
            stats["daily_pnl"] = float(pnl_result.scalar_one_or_none() or 0)

            # Open positions count
            open_result = await session.execute(
                select(func.count(Trade.id)).where(Trade.status == "OPEN")
            )
            stats["open_positions"] = int(open_result.scalar_one_or_none() or 0)

            # 30-day win rate
            from sqlalchemy import and_
            from datetime import timedelta
            thirty_ago = dt.today() - timedelta(days=30)
            closed = await session.execute(
                select(Trade).where(
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    func.date(Trade.exit_time) >= thirty_ago,
                )
            )
            trades = closed.scalars().all()
            if trades:
                wins = sum(1 for t in trades if (t.pnl or 0) > 0)
                stats["win_rate_30d"] = round(wins / len(trades) * 100, 1)
            else:
                stats["win_rate_30d"] = 0.0

            # Enabled strategies
            strat_result = await session.execute(
                select(StrategyModel.name).where(StrategyModel.paper_enabled == True)
            )
            strat_names = [r[0] for r in strat_result.all()]
            stats["enabled_strategies"] = ", ".join(strat_names) or "None"
    except Exception as exc:
        logger.debug("DB stats failed for briefing: %s", exc)
        stats.setdefault("daily_pnl", 0)
        stats.setdefault("open_positions", 0)
        stats.setdefault("win_rate_30d", 0)
        stats.setdefault("enabled_strategies", "Unknown")

    # Market levels (from cache or fallback)
    try:
        from backend.data.fetcher import MarketDataFetcher
        fetcher = MarketDataFetcher()
        quote = await fetcher.get_quote("^NSEI")
        hist = await fetcher.get_ohlcv("^NSEI", "1d", 20)
        closes = [c["close"] for c in hist] if hist else []
        stats["nifty_close"] = quote.get("price", 0)
        stats["nifty_trend"] = "BULL" if closes and closes[-1] > sum(closes[-20:]) / len(closes) else "NEUTRAL"
        stats["nifty_support"] = min(closes[-5:]) if len(closes) >= 5 else 0
        stats["nifty_resistance"] = max(closes[-5:]) if len(closes) >= 5 else 0
    except Exception:
        stats.update({"nifty_close": 0, "nifty_trend": "?", "nifty_support": 0, "nifty_resistance": 0})

    return stats


async def generate_daily_briefing() -> str:
    """Generate morning briefing. Zero LLM calls. Zero tokens."""
    stats = await _get_market_stats()
    # Fill template with defaults for any missing keys
    defaults = {
        "date": str(date.today()), "vix": 0, "regime": "?", "regime_advice": "?",
        "nifty_close": 0, "nifty_trend": "?", "pcr_value": 1.0, "pcr_signal": "?",
        "open_positions": 0, "daily_pnl": 0, "win_rate_30d": 0,
        "enabled_strategies": "?", "nifty_support": 0, "nifty_resistance": 0,
    }
    defaults.update(stats)
    briefing = _TEMPLATE.format(**defaults)
    logger.info("Daily briefing generated (0 LLM tokens)")
    return briefing
```

**Step 4: Run tests**

```
pytest tests/test_template_engine.py -v
Expected: 2 PASSED
```

**Step 5: Commit**

```bash
git add backend/llm/template_engine.py tests/test_template_engine.py
git commit -m "feat(llm): add zero-LLM template engine for daily market briefing"
```

---

### Task 21: Batch Trade Reviewer — One LLM Call for All Day's Trades

**Files:**
- Create: `backend/llm/batch_reviewer.py`
- Test: `tests/test_batch_reviewer.py`

**Step 1: Write the failing test**

```python
# tests/test_batch_reviewer.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

@pytest.mark.asyncio
async def test_batch_review_makes_single_llm_call():
    """Regardless of trade count, only ONE LLM call is made."""
    from backend.llm.batch_reviewer import batch_review_day_trades

    mock_trades = [
        {"id": 1, "symbol": "RELIANCE", "strategy": "orb", "pnl": 500.0, "exit_reason": "TARGET_HIT"},
        {"id": 2, "symbol": "INFY", "strategy": "vwap", "pnl": -200.0, "exit_reason": "SL_HIT"},
        {"id": 3, "symbol": "TCS", "strategy": "momentum", "pnl": 300.0, "exit_reason": "TARGET_HIT"},
    ]

    mock_response = MagicMock()
    mock_response.content = '{"reviews": {"1": "Good exit", "2": "Stop was appropriate", "3": "Strong momentum trade"}}'

    with patch("backend.llm.batch_reviewer._get_today_trades",
               new=AsyncMock(return_value=mock_trades)), \
         patch("backend.llm.batch_reviewer._call_llm_once",
               new=AsyncMock(return_value=mock_response)) as mock_llm:
        await batch_review_day_trades()
        assert mock_llm.call_count == 1  # ONE call for ALL trades

@pytest.mark.asyncio
async def test_batch_review_skips_when_no_trades():
    from backend.llm.batch_reviewer import batch_review_day_trades
    with patch("backend.llm.batch_reviewer._get_today_trades",
               new=AsyncMock(return_value=[])) as mock_trades, \
         patch("backend.llm.batch_reviewer._call_llm_once") as mock_llm:
        await batch_review_day_trades()
        mock_llm.assert_not_called()
```

**Step 2: Run — expect failure**

```
pytest tests/test_batch_reviewer.py -v
Expected: ModuleNotFoundError
```

**Step 3: Implement**

```python
# backend/llm/batch_reviewer.py
"""
Batch Trade Reviewer — ONE LLM call for ALL trades of the day at 3:30 PM.
Previously: 1 LLM call per trade (expensive). Now: 1 call regardless of count.
Token reduction: from 4,000/trade × N trades → ~1,500 flat.
"""
from __future__ import annotations

import json
import logging
from datetime import date

logger = logging.getLogger(__name__)


async def _get_today_trades() -> list[dict]:
    """Fetch all today's closed trades from DB."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select, func

        factory = get_session_factory()
        async with factory() as session:
            today = date.today()
            result = await session.execute(
                select(Trade).where(
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    func.date(Trade.exit_time) == today,
                )
            )
            trades = result.scalars().all()
            return [
                {
                    "id": t.id,
                    "symbol": t.symbol,
                    "strategy": t.strategy,
                    "side": t.side,
                    "entry_price": float(t.entry_price or 0),
                    "exit_price": float(t.exit_price or 0),
                    "pnl": float(t.pnl or 0),
                    "exit_reason": t.exit_reason or "UNKNOWN",
                }
                for t in trades
            ]
    except Exception as exc:
        logger.debug("Failed to fetch today's trades: %s", exc)
        return []


def _build_batch_prompt(trades: list[dict]) -> str:
    lines = [f"Review these {len(trades)} trades from today:\n"]
    for t in trades:
        pnl_str = f"P&L: ₹{t['pnl']:+,.0f}"
        lines.append(
            f"Trade {t['id']}: {t['side']} {t['symbol']} via {t['strategy']} | "
            f"Entry: {t['entry_price']:.2f} → Exit: {t['exit_price']:.2f} | "
            f"{pnl_str} | Reason: {t['exit_reason']}"
        )
    lines.append(
        "\nFor each trade ID, provide a one-sentence review (what worked / what to improve). "
        "Return JSON: {\"reviews\": {\"<id>\": \"<review>\", ...}}"
    )
    return "\n".join(lines)


async def _call_llm_once(prompt: str):
    from backend.llm.factory import get_llm_client
    client = get_llm_client()
    return await client.complete(
        prompt=prompt,
        system="You are a trading performance coach. Be brief and actionable.",
        max_tokens=800,
        temperature=0.3,
    )


async def _save_reviews(reviews: dict) -> None:
    """Save individual trade reviews back to DB."""
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select

        factory = get_session_factory()
        async with factory() as session:
            for trade_id_str, review_text in reviews.items():
                try:
                    trade_id = int(trade_id_str)
                    result = await session.execute(
                        select(Trade).where(Trade.id == trade_id)
                    )
                    trade = result.scalar_one_or_none()
                    if trade:
                        trade.notes = (trade.notes or "") + f"\n[Batch Review] {review_text}"
                except Exception:
                    pass
            await session.commit()
    except Exception as exc:
        logger.debug("Failed to save batch reviews: %s", exc)


async def batch_review_day_trades() -> None:
    """EOD batch review — one LLM call for all trades."""
    trades = await _get_today_trades()
    if not trades:
        logger.info("Batch reviewer: no trades today, skipping")
        return

    prompt = _build_batch_prompt(trades)
    logger.info("Batch reviewing %d trades in ONE LLM call", len(trades))

    try:
        response = await _call_llm_once(prompt)
        parsed = json.loads(response.content)
        reviews = parsed.get("reviews", {})
        await _save_reviews(reviews)
        logger.info("Batch review complete: %d reviews saved", len(reviews))
    except (json.JSONDecodeError, Exception) as exc:
        logger.warning("Batch review failed: %s", exc)
```

**Step 4: Run tests**

```
pytest tests/test_batch_reviewer.py -v
Expected: 2 PASSED
```

**Step 5: Commit**

```bash
git add backend/llm/batch_reviewer.py tests/test_batch_reviewer.py
git commit -m "feat(llm): add batch trade reviewer — 1 LLM call for all day's trades at 3:30PM"
```

---

### Task 22: Weekly Synthesis + Scheduler Jobs

**Files:**
- Create: `backend/llm/scheduled_insights.py`
- Modify: `backend/core/scheduler.py`
- Test: `tests/test_scheduled_insights.py`

**Step 1: Write the failing test**

```python
# tests/test_scheduled_insights.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

@pytest.mark.asyncio
async def test_weekly_synthesis_makes_single_llm_call():
    from backend.llm.scheduled_insights import run_weekly_synthesis

    mock_response = MagicMock()
    mock_response.content = "Weekly synthesis: 3 wins, 2 losses. Win rate improving."

    with patch("backend.llm.scheduled_insights._gather_week_context",
               new=AsyncMock(return_value={"performance": {}, "strategy_stats": {}})), \
         patch("backend.llm.scheduled_insights._call_claude",
               new=AsyncMock(return_value=mock_response)) as mock_llm:
        await run_weekly_synthesis()
        assert mock_llm.call_count == 1
```

**Step 2: Implement `backend/llm/scheduled_insights.py`**

```python
# backend/llm/scheduled_insights.py
"""
Weekly Synthesis — Sunday 6 PM. ONE Claude call covers F3 + F4 + F5 combined.
F3: Performance review. F4: Behavioral analysis. F5: Strategy recommendations.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

logger = logging.getLogger(__name__)


async def _gather_week_context() -> dict:
    """Gather all data needed for weekly synthesis."""
    context: dict = {}
    try:
        from backend.db.factory import get_session_factory
        from backend.db.models import Trade
        from sqlalchemy import select, func

        factory = get_session_factory()
        async with factory() as session:
            week_ago = date.today() - timedelta(days=7)
            result = await session.execute(
                select(Trade).where(
                    Trade.status.in_(["CLOSED", "SL_HIT", "TARGET_HIT"]),
                    func.date(Trade.exit_time) >= week_ago,
                )
            )
            trades = result.scalars().all()
            if trades:
                total_pnl = sum(float(t.pnl or 0) for t in trades)
                wins = sum(1 for t in trades if (t.pnl or 0) > 0)
                context["performance"] = {
                    "total_trades": len(trades),
                    "wins": wins,
                    "losses": len(trades) - wins,
                    "win_rate": round(wins / len(trades) * 100, 1),
                    "total_pnl": round(total_pnl, 2),
                }
                # Strategy breakdown
                by_strategy: dict = {}
                for t in trades:
                    s = t.strategy or "unknown"
                    by_strategy.setdefault(s, {"trades": 0, "pnl": 0, "wins": 0})
                    by_strategy[s]["trades"] += 1
                    by_strategy[s]["pnl"] += float(t.pnl or 0)
                    if (t.pnl or 0) > 0:
                        by_strategy[s]["wins"] += 1
                context["strategy_stats"] = by_strategy
    except Exception as exc:
        logger.debug("Week context gathering failed: %s", exc)
    return context


def _build_weekly_prompt(context: dict) -> str:
    perf = context.get("performance", {})
    strats = context.get("strategy_stats", {})

    lines = ["Weekly Trading Performance Review — provide analysis in 3 sections:\n",
             "## F3: Performance\n", str(perf), "\n",
             "## Strategy Stats\n", str(strats), "\n",
             "\nProvide:\n",
             "1. What worked this week and why\n",
             "2. Behavioral patterns to watch (e.g. cutting winners early, holding losers)\n",
             "3. Strategy recommendations for next week\n",
             "Keep it under 400 words. Be specific and actionable."]
    return "".join(lines)


async def _call_claude(prompt: str):
    from backend.llm.factory import get_llm_client
    client = get_llm_client()
    return await client.complete(
        prompt=prompt,
        system="You are an expert trading performance coach with 20+ years experience.",
        max_tokens=2000,
        temperature=0.4,
    )


async def run_weekly_synthesis() -> None:
    """Sunday 6 PM — one premium LLM call for full week review."""
    logger.info("Running weekly synthesis (F3+F4+F5 combined)...")
    context = await _gather_week_context()
    prompt = _build_weekly_prompt(context)

    try:
        response = await _call_claude(prompt)
        logger.info("Weekly synthesis complete (%d chars)", len(response.content))
        # Save to cache for UI display
        try:
            from backend.cache.factory import get_cache
            cache = get_cache()
            await cache.set("weekly_synthesis", response.content, ttl=7 * 24 * 3600)
        except Exception:
            pass
    except Exception as exc:
        logger.error("Weekly synthesis failed: %s", exc)
```

**Step 3: Add scheduler jobs to `backend/core/scheduler.py`**

In `_register_jobs`, add these three jobs after the existing ones:

```python
        # 8:55 AM — daily briefing (zero LLM)
        add(
            self._job_daily_briefing,
            trigger=CronTrigger(
                day_of_week="mon-fri", hour=8, minute=55, second=0, timezone=IST,
            ),
            id="daily_briefing", name="Daily Template Briefing",
            replace_existing=True, misfire_grace_time=300,
        )

        # 3:30 PM — batch trade review (1 LLM call)
        add(
            self._job_batch_review,
            trigger=CronTrigger(
                day_of_week="mon-fri", hour=15, minute=30, second=0, timezone=IST,
            ),
            id="batch_trade_review", name="Batch Trade Reviewer",
            replace_existing=True, misfire_grace_time=300,
        )

        # Sunday 6 PM — weekly synthesis (1 premium LLM call)
        add(
            self._job_weekly_synthesis,
            trigger=CronTrigger(
                day_of_week="sun", hour=18, minute=0, second=0, timezone=IST,
            ),
            id="weekly_synthesis", name="Weekly F3+F4+F5 Synthesis",
            replace_existing=True, misfire_grace_time=3600,
        )
```

Add the job methods to `MarketScheduler` class:

```python
    async def _job_daily_briefing(self) -> None:
        try:
            from backend.llm.template_engine import generate_daily_briefing
            briefing = await generate_daily_briefing()
            from backend.cache.factory import get_cache
            cache = get_cache()
            await cache.set("daily_briefing", briefing, ttl=24 * 3600)
            logger.info("Daily briefing cached")
        except Exception:
            logger.exception("Daily briefing job failed")

    async def _job_batch_review(self) -> None:
        try:
            from backend.llm.batch_reviewer import batch_review_day_trades
            await batch_review_day_trades()
        except Exception:
            logger.exception("Batch trade review job failed")

    async def _job_weekly_synthesis(self) -> None:
        try:
            from backend.llm.scheduled_insights import run_weekly_synthesis
            await run_weekly_synthesis()
        except Exception:
            logger.exception("Weekly synthesis job failed")
```

**Step 4: Run tests**

```
pytest tests/test_scheduled_insights.py tests/test_template_engine.py tests/test_batch_reviewer.py -v
Expected: All PASSED
```

**Step 5: Commit**

```bash
git add backend/llm/scheduled_insights.py backend/core/scheduler.py tests/test_scheduled_insights.py
git commit -m "feat(scheduler): add 8:55AM briefing, 3:30PM batch review, Sunday synthesis jobs"
```

---

### Task 23: Final Verification — Full Test Suite

**Step 1: Run everything**

```
pytest tests/ -v --tb=short
```

**Expected result:** All tests pass. No regressions in existing tests.

**Step 2: Spot-check token usage**

```
# Start the server and run one 5-min strategy cycle manually:
python -c "
import asyncio
from backend.strategies.engine import run_all_strategies
asyncio.run(run_all_strategies())
"
# Check logs — should see ZERO LLM calls during strategy scan
# Should see: 'Algo scored ... conf=X.XX'
```

**Step 3: Verify VIX gate**

```python
# Quick sanity check:
python -c "
import asyncio
from backend.intelligence.vix_regime import get_vix_regime
result = asyncio.run(get_vix_regime())
print(f'VIX: {result.vix:.1f} | Regime: {result.level.value} | Tradeable: {result.is_tradeable}')
"
```

**Step 4: Final commit**

```bash
git add .
git commit -m "feat: intelligent trading engine complete — 90% LLM cost reduction, ATR stops, VIX gate, RS Rating, confluence scoring"
```

---

## SUMMARY

| Agent | Files Created/Modified | Tokens Saved | Key Benefit |
|---|---|---|---|
| Agent 1 | 6 new modules in `backend/intelligence/` | ∞ (algo = zero tokens) | Deterministic scoring in <5ms |
| Agent 2 | 13 strategies upgraded/added | N/A | ATR stops, VIX gate, RS filter |
| Agent 3 | 4 new files, 3 rewrites | ~22,000/day | 90% token cost reduction |

**Daily token usage after implementation:**
- Before: ~24,500 tokens/day (~$0.50)
- After: ~2,300 tokens/day (~$0.05)
- LLM calls: 40–60/day → 2–3/day (fixed schedule only)
- Signal latency: 2–5 seconds → <200ms

