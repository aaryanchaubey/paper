"""
DataPipeline — orchestrates validation, cleaning, normalization, enrichment.

All stages are pure functions operating on pandas DataFrames.
Pipeline is idempotent — running twice produces the same result.
"""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from backend.data.pipeline.validator import validate_ohlcv, ValidationReport
from backend.data.pipeline.cleaner import clean_ohlcv
from backend.data.pipeline.normalizer import normalize_ohlcv
from backend.data.pipeline.enricher import enrich_ohlcv

logger = logging.getLogger(__name__)


class DataPipeline:
    """
    Clean, validate, normalize, and enrich raw OHLCV data.

    Usage:
        pipeline = DataPipeline()
        clean_df = pipeline.process(raw_df, symbol="RELIANCE")
        report = pipeline.last_report
    """

    def __init__(
        self,
        skip_validation: bool = False,
        skip_enrichment: bool = False,
    ) -> None:
        self.skip_validation = skip_validation
        self.skip_enrichment = skip_enrichment
        self.last_report: Optional[ValidationReport] = None

    def process(
        self,
        df: pd.DataFrame,
        symbol: str = "",
        interval: str = "1d",
    ) -> pd.DataFrame:
        """
        Run the full pipeline: validate → clean → normalize → enrich.

        Args:
            df: Raw OHLCV DataFrame
            symbol: Symbol name (for logging)
            interval: Timeframe (1m, 5m, 15m, 1h, 1d)

        Returns:
            Cleaned and enriched DataFrame
        """
        if df is None or df.empty:
            return pd.DataFrame()

        # 1. Validate
        if not self.skip_validation:
            self.last_report = validate_ohlcv(df, symbol)
            if self.last_report.is_critical:
                logger.warning(
                    "Pipeline [%s]: critical validation failure — %s",
                    symbol, self.last_report.summary,
                )
                return pd.DataFrame()

        # 2. Clean
        df = clean_ohlcv(df)

        # 3. Normalize
        df = normalize_ohlcv(df, interval)

        # 4. Enrich (add indicators)
        if not self.skip_enrichment and len(df) >= 5:
            df = enrich_ohlcv(df)

        return df

    def process_quote(self, raw: dict) -> dict:
        """Validate and normalize a single quote dict."""
        price = float(raw.get("price", raw.get("ltp", 0)))
        if price <= 0:
            return raw
        # Basic validation
        raw.setdefault("source", "unknown")
        raw.setdefault("volume", 0)
        raw.setdefault("change_pct", 0)
        return raw
