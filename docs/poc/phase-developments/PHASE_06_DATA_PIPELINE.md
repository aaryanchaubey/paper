# Phase 6 — Data Cleaning + Enrichment Pipeline

> **Assigned To:** Agent 2
> **Priority:** High
> **Dependencies:** Phase 2 (native broker data)
> **Sprint:** 3

---

## Objective

Build a data pipeline that cleans, validates, normalizes, and enriches raw market data before it reaches strategies, scanners, and algorithms. Currently raw yfinance data goes straight to consumers with only basic `.NS` suffix handling. This phase adds outlier removal, gap filling, corporate action adjustment, staleness detection, and technical indicator enrichment.

---

## Current State

### Data Flow (current):
```
yfinance → MarketDataFetcher → Cache → Consumers (scanner, strategies, analytics)
```
No validation, cleaning, or enrichment between fetch and cache.

### `backend/data/fetcher.py` — Only does:
- Auto-append `.NS` suffix
- Normalize timezone to UTC
- Forward-fill for 3m/10m resampling

### `backend/data/scanner.py` — Computes indicators inline:
- SMA, EMA, RSI, Stochastic, MACD, ATR, Supertrend
- All computed from raw OHLCV data with no pre-cleaning

---

## Architecture

```
Raw Data → Validator → Cleaner → Normalizer → Enricher → Cache → Consumers
(broker/yf)   ↓           ↓          ↓            ↓
            quality     outlier     unified     indicators
            checks      removal     schema      VWAP, ATR
            stale       gap fill    timestamp   volume profile
            detection   split adj   price fmt   signal flags
```

---

## Files to Create/Modify (6)

### 1. NEW `backend/data/pipeline/__init__.py`

```python
"""
Data cleaning and enrichment pipeline.

Usage:
    from backend.data.pipeline import DataPipeline
    pipeline = DataPipeline()
    clean_df = pipeline.process(raw_df, symbol="RELIANCE")
"""
from backend.data.pipeline.pipeline import DataPipeline

__all__ = ["DataPipeline"]
```

---

### 2. NEW `backend/data/pipeline/pipeline.py`

Main orchestrator that runs all pipeline stages in sequence.

```python
"""
DataPipeline — orchestrates validation, cleaning, normalization, enrichment.

All stages are pure functions operating on pandas DataFrames.
Pipeline is idempotent — running twice produces the same result.
"""
import logging
import pandas as pd
from backend.data.pipeline.validator import validate_ohlcv, ValidationReport
from backend.data.pipeline.cleaner import clean_ohlcv
from backend.data.pipeline.normalizer import normalize_ohlcv
from backend.data.pipeline.enricher import enrich_ohlcv

logger = logging.getLogger(__name__)


class DataPipeline:
    """
    Process raw OHLCV data through validation → cleaning → normalization → enrichment.

    Args:
        strict: If True, raise on validation failure. If False, log warnings and continue.
        enrich: If True, add technical indicators. If False, skip enrichment stage.
    """

    def __init__(self, strict: bool = False, enrich: bool = True):
        self._strict = strict
        self._enrich = enrich

    def process(
        self,
        df: pd.DataFrame,
        symbol: str = "",
        interval: str = "1d",
        source: str = "unknown",
    ) -> pd.DataFrame:
        """
        Run full pipeline on raw OHLCV DataFrame.

        Expected input columns: Open, High, Low, Close, Volume
        Index: DatetimeIndex (timezone-aware or naive)

        Returns: Cleaned, normalized DataFrame with additional columns if enriched.
        """
        if df is None or df.empty:
            return pd.DataFrame()

        # Stage 1: Validate
        report = validate_ohlcv(df, symbol=symbol, interval=interval)
        if report.has_errors and self._strict:
            raise ValueError(f"Validation failed for {symbol}: {report.errors}")
        if report.has_warnings:
            logger.warning("Data quality warnings for %s: %s", symbol, report.warnings)

        # Stage 2: Clean
        df = clean_ohlcv(df, symbol=symbol, interval=interval)

        # Stage 3: Normalize
        df = normalize_ohlcv(df, source=source)

        # Stage 4: Enrich (optional)
        if self._enrich:
            df = enrich_ohlcv(df)

        return df

    def process_quote(self, quote: dict, symbol: str = "") -> dict:
        """Validate and normalize a single quote dict."""
        # Validate required fields
        required = ["price", "volume"]
        for field in required:
            if field not in quote or quote[field] is None:
                quote[field] = 0

        # Staleness check
        # If quote has a timestamp, check if older than 60 seconds during market hours
        return quote
```

---

### 3. NEW `backend/data/pipeline/validator.py`

```python
"""
Data validation — quality checks before cleaning.

Checks:
- Missing required columns (Open, High, Low, Close, Volume)
- NaN/null values
- Negative prices or volumes
- OHLC consistency (High >= Open, Close, Low; Low <= Open, Close, High)
- Duplicate timestamps
- Stale data detection (no new bar in expected interval)
- Outlier detection (>5σ from rolling mean)
- Missing bars (gaps in expected intervals)
"""
import pandas as pd
from dataclasses import dataclass, field


@dataclass
class ValidationReport:
    """Results of data validation."""
    symbol: str = ""
    total_rows: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    nan_count: int = 0
    duplicate_count: int = 0
    outlier_count: int = 0
    missing_bar_count: int = 0

    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0

    @property
    def has_warnings(self) -> bool:
        return len(self.warnings) > 0

    @property
    def is_clean(self) -> bool:
        return not self.has_errors and not self.has_warnings


def validate_ohlcv(
    df: pd.DataFrame,
    symbol: str = "",
    interval: str = "1d",
) -> ValidationReport:
    """
    Run all validation checks on OHLCV DataFrame.

    Returns a ValidationReport with errors and warnings.
    """
    report = ValidationReport(symbol=symbol, total_rows=len(df))

    # 1. Check required columns
    required = {"Open", "High", "Low", "Close", "Volume"}
    # Also accept lowercase
    cols = set(df.columns)
    has_upper = required.issubset(cols)
    has_lower = {"open", "high", "low", "close", "volume"}.issubset(cols)
    if not has_upper and not has_lower:
        missing = required - cols
        report.errors.append(f"Missing columns: {missing}")
        return report

    # 2. NaN check
    nan_count = df[["Open", "High", "Low", "Close", "Volume"]].isna().sum().sum() if has_upper \
        else df[["open", "high", "low", "close", "volume"]].isna().sum().sum()
    report.nan_count = int(nan_count)
    if nan_count > 0:
        pct = nan_count / (len(df) * 5) * 100
        if pct > 10:
            report.errors.append(f"Excessive NaN values: {nan_count} ({pct:.1f}%)")
        else:
            report.warnings.append(f"NaN values found: {nan_count} ({pct:.1f}%)")

    # 3. Negative prices
    o, h, l, c = ("Open", "High", "Low", "Close") if has_upper else ("open", "high", "low", "close")
    neg_count = ((df[o] < 0) | (df[h] < 0) | (df[l] < 0) | (df[c] < 0)).sum()
    if neg_count > 0:
        report.errors.append(f"Negative prices found in {neg_count} rows")

    # 4. OHLC consistency: High should be >= all others, Low should be <= all others
    inconsistent = ((df[h] < df[o]) | (df[h] < df[c]) | (df[l] > df[o]) | (df[l] > df[c])).sum()
    if inconsistent > 0:
        report.warnings.append(f"OHLC inconsistency in {inconsistent} rows")

    # 5. Duplicate timestamps
    if isinstance(df.index, pd.DatetimeIndex):
        dups = df.index.duplicated().sum()
        report.duplicate_count = int(dups)
        if dups > 0:
            report.warnings.append(f"Duplicate timestamps: {dups}")

    # 6. Outlier detection (>5σ from 20-period rolling mean on Close)
    if len(df) > 20:
        close = df[c].dropna()
        rolling_mean = close.rolling(20).mean()
        rolling_std = close.rolling(20).std()
        outliers = ((close - rolling_mean).abs() > 5 * rolling_std).sum()
        report.outlier_count = int(outliers)
        if outliers > 0:
            report.warnings.append(f"Price outliers detected: {outliers}")

    # 7. Missing bars (for intraday intervals)
    # Check for gaps larger than expected interval
    if isinstance(df.index, pd.DatetimeIndex) and len(df) > 1 and interval != "1d":
        # ... compute expected_gap from interval, check actual gaps
        pass

    return report
```

---

### 4. NEW `backend/data/pipeline/cleaner.py`

```python
"""
Data cleaning — fix issues identified by validator.

Operations:
- Remove duplicate timestamps (keep last)
- Forward-fill NaN values (close gaps)
- Clamp outlier prices to rolling bounds
- Fix OHLC consistency (adjust H/L to contain O/C)
- Remove zero-volume bars in intraday (likely exchange glitch)
- Adjust for stock splits/bonuses (using a splits calendar)
"""
import pandas as pd
import numpy as np
import logging

logger = logging.getLogger(__name__)


def clean_ohlcv(
    df: pd.DataFrame,
    symbol: str = "",
    interval: str = "1d",
    outlier_sigma: float = 5.0,
    rolling_window: int = 20,
) -> pd.DataFrame:
    """
    Clean OHLCV DataFrame by fixing common data quality issues.
    Returns a new DataFrame (does not modify input).
    """
    df = df.copy()

    # Normalize column names to title case
    col_map = {c: c.title() for c in df.columns if c.lower() in {"open", "high", "low", "close", "volume"}}
    df = df.rename(columns=col_map)

    # 1. Remove duplicate timestamps
    if isinstance(df.index, pd.DatetimeIndex):
        before = len(df)
        df = df[~df.index.duplicated(keep="last")]
        removed = before - len(df)
        if removed > 0:
            logger.debug("[%s] Removed %d duplicate timestamps", symbol, removed)

    # 2. Sort by time
    df = df.sort_index()

    # 3. Forward-fill NaN values
    nan_before = df[["Open", "High", "Low", "Close"]].isna().sum().sum()
    df[["Open", "High", "Low", "Close"]] = df[["Open", "High", "Low", "Close"]].ffill()
    df["Volume"] = df["Volume"].fillna(0).astype(int)
    nan_after = df[["Open", "High", "Low", "Close"]].isna().sum().sum()
    if nan_before > nan_after:
        logger.debug("[%s] Forward-filled %d NaN values", symbol, nan_before - nan_after)

    # 4. Drop any remaining NaN rows (start of series)
    df = df.dropna(subset=["Open", "High", "Low", "Close"])

    # 5. Clamp outlier prices
    if len(df) > rolling_window:
        close = df["Close"]
        rm = close.rolling(rolling_window, min_periods=1).mean()
        rs = close.rolling(rolling_window, min_periods=1).std().fillna(close.std())
        upper = rm + outlier_sigma * rs
        lower = rm - outlier_sigma * rs

        for col in ["Open", "High", "Low", "Close"]:
            clamped = df[col].clip(lower=lower, upper=upper)
            changes = (clamped != df[col]).sum()
            if changes > 0:
                logger.debug("[%s] Clamped %d outliers in %s", symbol, changes, col)
            df[col] = clamped

    # 6. Fix OHLC consistency
    df["High"] = df[["Open", "High", "Low", "Close"]].max(axis=1)
    df["Low"] = df[["Open", "High", "Low", "Close"]].min(axis=1)

    # 7. Remove zero-volume intraday bars (but keep daily — zero volume on holidays is OK)
    if interval not in ("1d", "1wk"):
        zero_vol = (df["Volume"] == 0).sum()
        if zero_vol > 0 and zero_vol < len(df) * 0.5:  # Don't remove if majority is zero
            df = df[df["Volume"] > 0]
            logger.debug("[%s] Removed %d zero-volume bars", symbol, zero_vol)

    return df
```

---

### 5. NEW `backend/data/pipeline/normalizer.py`

```python
"""
Data normalization — unified schema across data sources.

Operations:
- Ensure DatetimeIndex is UTC timezone-aware
- Standardize column names to title case (Open, High, Low, Close, Volume)
- Round prices to 2 decimal places (Indian stocks)
- Add metadata columns: source, symbol
- Ensure Volume is int64
"""
import pandas as pd


def normalize_ohlcv(df: pd.DataFrame, source: str = "unknown") -> pd.DataFrame:
    """Normalize OHLCV DataFrame to standard schema."""
    df = df.copy()

    # 1. Standardize column names
    col_map = {}
    for c in df.columns:
        lower = c.lower()
        if lower in ("open", "high", "low", "close", "volume"):
            col_map[c] = lower.title()
    df = df.rename(columns=col_map)

    # 2. Ensure timezone-aware UTC index
    if isinstance(df.index, pd.DatetimeIndex):
        if df.index.tz is None:
            df.index = df.index.tz_localize("UTC")
        else:
            df.index = df.index.tz_convert("UTC")

    # 3. Round prices to 2 decimals
    for col in ["Open", "High", "Low", "Close"]:
        if col in df.columns:
            df[col] = df[col].round(2)

    # 4. Volume as int
    if "Volume" in df.columns:
        df["Volume"] = df["Volume"].astype(int)

    # 5. Add source metadata
    df.attrs["source"] = source

    return df
```

---

### 6. NEW `backend/data/pipeline/enricher.py`

```python
"""
Data enrichment — add computed columns to OHLCV data.

Adds:
- SMA_20, SMA_50, SMA_200 (simple moving averages)
- EMA_12, EMA_26 (exponential moving averages)
- RSI_14 (relative strength index)
- ATR_14 (average true range)
- VWAP (volume-weighted average price — intraday only)
- Volume_SMA_20 (average volume for spike detection)
- Volume_Ratio (current / average — >3.0 = spike)
- Returns (daily percentage returns)
- Volatility_20 (20-day rolling standard deviation of returns)

All indicators are added as new columns. Original data is preserved.
Rows where indicators cannot be computed (insufficient history) have NaN.
"""
import pandas as pd
import numpy as np


def enrich_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Add technical indicator columns to OHLCV DataFrame."""
    df = df.copy()

    c = "Close"
    h = "High"
    l = "Low"
    v = "Volume"

    if c not in df.columns:
        return df

    # Returns
    df["Returns"] = df[c].pct_change()

    # Moving averages
    for period in [20, 50, 200]:
        if len(df) >= period:
            df[f"SMA_{period}"] = df[c].rolling(period).mean().round(2)

    for period in [12, 26]:
        df[f"EMA_{period}"] = df[c].ewm(span=period, adjust=False).mean().round(2)

    # RSI 14
    if len(df) >= 15:
        delta = df[c].diff()
        gain = delta.clip(lower=0)
        loss = (-delta.clip(upper=0))
        avg_gain = gain.rolling(14).mean()
        avg_loss = loss.rolling(14).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        df["RSI_14"] = (100 - (100 / (1 + rs))).round(2)

    # ATR 14
    if h in df.columns and l in df.columns and len(df) >= 15:
        tr = pd.concat([
            df[h] - df[l],
            (df[h] - df[c].shift()).abs(),
            (df[l] - df[c].shift()).abs(),
        ], axis=1).max(axis=1)
        df["ATR_14"] = tr.rolling(14).mean().round(2)

    # Volume analysis
    if v in df.columns:
        df["Volume_SMA_20"] = df[v].rolling(20).mean().round(0)
        df["Volume_Ratio"] = (df[v] / df["Volume_SMA_20"].replace(0, 1)).round(2)

    # Volatility
    if len(df) >= 20:
        df["Volatility_20"] = df["Returns"].rolling(20).std().round(4)

    # VWAP (cumulative intraday — resets daily for intraday data)
    if v in df.columns and h in df.columns and l in df.columns:
        typical_price = (df[h] + df[l] + df[c]) / 3
        cumulative_tp_vol = (typical_price * df[v]).cumsum()
        cumulative_vol = df[v].cumsum().replace(0, 1)
        df["VWAP"] = (cumulative_tp_vol / cumulative_vol).round(2)

    return df
```

---

### 7. EDIT `backend/data/fetcher.py`

**Integrate pipeline into the fetcher.**

Add import:
```python
from backend.data.pipeline import DataPipeline
```

Add to `__init__`:
```python
self._pipeline = DataPipeline(strict=False, enrich=False)
# enrich=False for fetcher cache; enrichment happens on-demand by consumers
```

**Modify `get_ohlcv` — run pipeline on yfinance data before caching:**
```python
# After: df = await asyncio.to_thread(self._fetch_ohlcv_sync, ticker, yf_itvl, period)
# Before: rows = self._df_to_candles(df)

# NEW: run pipeline
df = self._pipeline.process(df, symbol=symbol, interval=interval, source="yfinance")
```

**Modify `get_historical` — run pipeline before caching:**
```python
# After fetching df from yfinance:
df = self._pipeline.process(df, symbol=symbol, interval="1d", source="yfinance")
```

---

## Tests to Write

### File: `tests/test_data_pipeline.py`

```
test_validator_clean_data_no_errors
test_validator_detects_nan
test_validator_detects_negative_prices
test_validator_detects_ohlc_inconsistency
test_validator_detects_duplicates
test_validator_detects_outliers

test_cleaner_removes_duplicates
test_cleaner_forward_fills_nan
test_cleaner_clamps_outliers
test_cleaner_fixes_ohlc_consistency
test_cleaner_removes_zero_volume_intraday

test_normalizer_column_names
test_normalizer_timezone_utc
test_normalizer_rounds_prices
test_normalizer_volume_int

test_enricher_adds_sma
test_enricher_adds_rsi
test_enricher_adds_atr
test_enricher_adds_vwap
test_enricher_adds_volume_ratio
test_enricher_handles_short_data

test_pipeline_end_to_end — raw df in, clean enriched df out
test_pipeline_empty_df — returns empty
test_pipeline_strict_raises_on_error
```

---

## Verification Checklist

- [ ] `backend/data/pipeline/` directory with 5 files
- [ ] `ValidationReport` captures NaN, duplicates, outliers, missing bars
- [ ] `clean_ohlcv` removes duplicates, fills NaN, clamps outliers, fixes OHLC consistency
- [ ] `normalize_ohlcv` standardizes columns, timezone, rounding
- [ ] `enrich_ohlcv` adds SMA, EMA, RSI, ATR, VWAP, Volume Ratio, Returns, Volatility
- [ ] `DataPipeline.process()` chains all 4 stages
- [ ] `MarketDataFetcher` runs pipeline on data before caching
- [ ] Pipeline is idempotent (running twice = same result)
- [ ] All enricher columns are NaN-safe for short datasets
- [ ] `pytest tests/ -q` passes with 0 failures
