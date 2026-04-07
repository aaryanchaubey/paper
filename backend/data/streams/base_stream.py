"""
Base classes for broker WebSocket streams.

All broker-specific stream implementations inherit from these.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable


class BasePriceStream(ABC):
    """Interface for broker price tick WebSocket connections."""

    def __init__(self, credentials: dict, on_tick: Callable) -> None:
        self._credentials = credentials
        self._on_tick = on_tick
        self._connected = False

    @abstractmethod
    async def connect(self) -> None:
        """Establish WebSocket connection to broker."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Close WebSocket connection."""
        ...

    @abstractmethod
    async def subscribe(self, symbols: list[str]) -> None:
        """Subscribe to price ticks for given symbols."""
        ...

    @abstractmethod
    async def unsubscribe(self, symbols: list[str]) -> None:
        """Unsubscribe from price ticks for given symbols."""
        ...

    @property
    def is_connected(self) -> bool:
        return self._connected


class BaseOrderStream(ABC):
    """Interface for broker order update WebSocket connections."""

    def __init__(self, credentials: dict, on_update: Callable) -> None:
        self._credentials = credentials
        self._on_update = on_update
        self._connected = False

    @abstractmethod
    async def connect(self) -> None:
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        ...

    @property
    def is_connected(self) -> bool:
        return self._connected
