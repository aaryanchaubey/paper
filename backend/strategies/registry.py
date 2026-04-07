"""
Strategy Registry — single source of truth for strategy name → class mapping.

Used by: engine.py, backtester.py, and any future code that needs to instantiate strategies.
"""
from __future__ import annotations

from backend.strategies.base import BaseStrategy
from backend.strategies.orb import ORBStrategy
from backend.strategies.vwap import VWAPStrategy
from backend.strategies.momentum import MomentumStrategy
from backend.strategies.supertrend_flip import SupertrendFlipStrategy
from backend.strategies.macd_pullback import MACDPullbackStrategy
from backend.strategies.bollinger_squeeze import BollingerSqueezeStrategy
from backend.strategies.ha_reversal import HeikinAshiReversalStrategy
from backend.strategies.level_break import LevelBreakStrategy
from backend.strategies.swing.trend_following import TrendFollowingStrategy
from backend.strategies.swing.pullback import PullbackStrategy
from backend.strategies.swing.breakout import BreakoutContinuationStrategy

# Canonical registry: lowercase keys
STRATEGY_CLASSES: dict[str, type[BaseStrategy]] = {
    # Intraday strategies
    "orb": ORBStrategy,
    "vwap": VWAPStrategy,
    "momentum": MomentumStrategy,
    "supertrend_flip": SupertrendFlipStrategy,
    "macd_pullback": MACDPullbackStrategy,
    "bollinger_squeeze": BollingerSqueezeStrategy,
    "ha_reversal": HeikinAshiReversalStrategy,
    "level_break": LevelBreakStrategy,
    # Swing strategies (multi-day)
    "swingtrend": TrendFollowingStrategy,
    "swingpullback": PullbackStrategy,
    "swingbreakout": BreakoutContinuationStrategy,
}


def get_strategy_class(name: str) -> type[BaseStrategy]:
    """Lookup strategy class by name (case-insensitive). Raises ValueError if not found."""
    cls = STRATEGY_CLASSES.get(name.lower())
    if cls is None:
        raise ValueError(f"Unknown strategy: {name}. Available: {list(STRATEGY_CLASSES)}")
    return cls


def register_strategy(name: str, cls: type[BaseStrategy]) -> None:
    """Register a new strategy class at runtime."""
    STRATEGY_CLASSES[name.lower()] = cls
