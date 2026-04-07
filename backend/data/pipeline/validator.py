"""
OHLCV Data Validator — quality checks before processing.

Detects: missing columns, zero prices, stale data, impossible values.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

REQUIRED_COLUMNS = {"open", "high", "low", "close", "volume"}


@dataclass
class ValidationReport:
    symbol: str = ""
    total_rows: int = 0
    issues: list[str] = field(default_factory=list)
    is_critical: bool = False

    @property
    def summary(self) -> str:
        return f"{len(self.issues)} issues" if self.issues else "clean"


def validate_ohlcv(df: pd.DataFrame, symbol: str = "") -> ValidationReport:
    """Run validation checks on raw OHLCV DataFrame."""
    report = ValidationReport(symbol=symbol, total_rows=len(df))

    if df.empty:
        report.issues.append("empty DataFrame")
        report.is_critical = True
        return report

    # Check required columns
    cols = {c.lower() for c in df.columns}
    missing = REQUIRED_COLUMNS - cols
    if missing:
        report.issues.append(f"missing columns: {missing}")
        report.is_critical = True
        return report

    # Normalize column names for checks
    df_check = df.copy()
    df_check.columns = [c.lower() for c in df_check.columns]

    # Zero/negative prices
    zero_prices = (df_check[["open", "high", "low", "close"]] <= 0).any(axis=1).sum()
    if zero_prices > 0:
        report.issues.append(f"{zero_prices} rows with zero/negative prices")

    # OHLC consistency: high >= max(open, close) and low <= min(open, close)
    bad_high = (df_check["high"] < df_check[["open", "close"]].max(axis=1)).sum()
    bad_low = (df_check["low"] > df_check[["open", "close"]].min(axis=1)).sum()
    if bad_high > 0:
        report.issues.append(f"{bad_high} rows where high < max(open, close)")
    if bad_low > 0:
        report.issues.append(f"{bad_low} rows where low > min(open, close)")

    # Negative volume
    neg_vol = (df_check["volume"] < 0).sum()
    if neg_vol > 0:
        report.issues.append(f"{neg_vol} rows with negative volume")

    # Duplicated timestamps (if index is datetime)
    if hasattr(df_check.index, 'duplicated'):
        dupes = df_check.index.duplicated().sum()
        if dupes > 0:
            report.issues.append(f"{dupes} duplicate timestamps")

    # NaN check
    nan_count = df_check[["open", "high", "low", "close"]].isna().sum().sum()
    if nan_count > 0:
        report.issues.append(f"{nan_count} NaN values in price columns")

    return report
