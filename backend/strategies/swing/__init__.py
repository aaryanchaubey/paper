"""Swing trading strategies — multi-day positions on daily timeframe."""
from backend.strategies.swing.base import BaseSwingStrategy
from backend.strategies.swing.trend_following import TrendFollowingStrategy
from backend.strategies.swing.pullback import PullbackStrategy
from backend.strategies.swing.breakout import BreakoutContinuationStrategy

__all__ = [
    "BaseSwingStrategy",
    "TrendFollowingStrategy",
    "PullbackStrategy",
    "BreakoutContinuationStrategy",
]
