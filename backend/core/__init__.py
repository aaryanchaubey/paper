from backend.core.risk_manager import RiskManager
from backend.core.order_manager import OrderManager

# Lazy imports for modules with heavy dependencies (APScheduler, pytz)
# to avoid ImportError when these packages aren't installed (e.g., in tests).


def get_scheduler():  # type: ignore[return]
    from backend.core.scheduler import get_scheduler as _get
    return _get()


def __getattr__(name: str):
    if name == "MarketScheduler":
        from backend.core.scheduler import MarketScheduler
        return MarketScheduler
    if name == "GoalTracker":
        from backend.core.goal_tracker import GoalTracker
        return GoalTracker
    if name == "PnLTracker":
        from backend.core.pnl_tracker import PnLTracker
        return PnLTracker
    raise AttributeError(f"module 'backend.core' has no attribute {name!r}")


__all__ = [
    "RiskManager",
    "OrderManager",
    "MarketScheduler",
    "get_scheduler",
    "GoalTracker",
    "PnLTracker",
]
