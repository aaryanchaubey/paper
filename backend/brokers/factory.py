"""
Broker factory — returns the correct broker instance for a given mode.

Paper mode always uses PaperBroker (internal simulation).
Live mode instantiates the configured live provider from encrypted credentials.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from backend.brokers.base import BaseBroker
from backend.brokers.paper import PaperBroker

logger = logging.getLogger(__name__)

# Singleton broker instances per mode
_brokers: dict[str, BaseBroker] = {}

PAPER_PROVIDERS = {"internal", "dhan_paper", "kite_free"}
LIVE_PROVIDERS = {"shoonya", "dhan", "zerodha"}


def get_broker(mode: str = "paper", **kwargs) -> BaseBroker:
    """
    Return the broker instance for *mode* ('paper' or 'live').

    For paper mode, returns PaperBroker with initial_capital from kwargs or default.
    For live mode, requires 'provider' and 'credentials' in kwargs.
    """
    if mode in _brokers:
        return _brokers[mode]

    if mode == "paper":
        capital = kwargs.get("initial_capital", 10_000.0)
        broker = PaperBroker(initial_capital=float(capital))
        _brokers[mode] = broker
        logger.info("Paper broker initialised with capital=%.2f", capital)
        return broker

    if mode == "live":
        provider = kwargs.get("provider", "dhan")
        credentials = kwargs.get("credentials", {})
        if isinstance(credentials, str):
            credentials = json.loads(credentials)

        broker = create_live_broker(provider, credentials)
        _brokers[mode] = broker
        logger.info("Live broker initialised: provider=%s", provider)
        return broker

    raise ValueError(f"Unknown mode: {mode}. Expected 'paper' or 'live'.")


def create_live_broker(provider: str, credentials: dict) -> BaseBroker:
    """Instantiate the correct live broker from provider name and credentials."""
    if provider == "dhan":
        from backend.brokers.dhan import DhanBroker
        return DhanBroker(
            client_id=credentials.get("client_id", ""),
            access_token=credentials.get("access_token", ""),
        )
    if provider == "shoonya":
        from backend.brokers.shoonya import ShoonyaBroker
        return ShoonyaBroker(
            user_id=credentials.get("user_id", ""),
            password=credentials.get("password", ""),
            totp_secret=credentials.get("totp_secret", ""),
            vendor_code=credentials.get("vendor_code", ""),
            api_key=credentials.get("api_key", ""),
            imei=credentials.get("imei", "abc1234"),
        )
    if provider == "zerodha":
        from backend.brokers.zerodha import ZerodhaBroker
        return ZerodhaBroker(
            api_key=credentials.get("api_key", ""),
            access_token=credentials.get("access_token", ""),
        )
    raise ValueError(f"Unknown live provider: {provider}. Options: {LIVE_PROVIDERS}")


def reset_broker(mode: str) -> None:
    """Remove cached broker instance so the next get_broker() creates a fresh one."""
    removed = _brokers.pop(mode, None)
    if removed:
        logger.info("Broker reset for mode=%s", mode)


def get_active_brokers() -> dict[str, Optional[BaseBroker]]:
    """Return currently instantiated brokers."""
    return {
        "paper": _brokers.get("paper"),
        "live": _brokers.get("live"),
    }
