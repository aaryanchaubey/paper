"""
Event system package.

Re-exports the existing EventBus from backend.core.events and adds
event type constants for the full system.
"""
from backend.core.events import EventBus, event_bus
from backend.events import event_types

__all__ = ["EventBus", "event_bus", "event_types"]
