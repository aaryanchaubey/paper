"""
Data cleaning and enrichment pipeline.

Usage:
    from backend.data.pipeline import DataPipeline
    pipeline = DataPipeline()
    clean_df = pipeline.process(raw_df, symbol="RELIANCE")
"""
from backend.data.pipeline.pipeline import DataPipeline

__all__ = ["DataPipeline"]
